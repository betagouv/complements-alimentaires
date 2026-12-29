"""Orchestration (pipeline.Pipeline.analyze) with fake files, models and database."""

import asyncio
from types import SimpleNamespace

import pytest

from ai_v2 import pipeline as pipeline_module
from ai_v2.config import Settings
from ai_v2.declarations import AttachmentDTO
from ai_v2.documents import DocumentError
from ai_v2.label_index import LabelIndex
from ai_v2.llm import LLMError
from ai_v2.pipeline import Pipeline
from ai_v2.rules import CORE_MENTIONS

from .factories import declaration, ingredient, item, label, mention, mentions, refdata, resolution

UIDS = {"curcuma": "plant:1", "Ephedra sinica": "plant:2"}


@pytest.fixture
def analyze(tmp_path, monkeypatch):
    """analyze({url: file extraction or exception}, agent) -> pipeline output."""

    def run(files, verify=None):
        async def load(url):
            return SimpleNamespace(url=url, pages=[])

        async def extract(client, settings, doc):
            if isinstance(files[doc.url], Exception):
                raise files[doc.url]
            return files[doc.url]

        async def rotated(client, doc):
            return ""

        async def resolve_many(queries):
            return [resolution(q.raw, UIDS[q.raw]) for q in queries]

        async def no_verdict(decl, docs, lab, findings):
            return {"ran": True, "completed": False}

        monkeypatch.setattr(pipeline_module, "extract_document", extract)
        monkeypatch.setattr(pipeline_module, "ocr_rotated", rotated)
        monkeypatch.setattr(pipeline_module, "triage", lambda *a: {"signals": [], "prior": 0.0})
        p = object.__new__(Pipeline)
        p.settings, p.ref, p.client = Settings(data_dir=tmp_path), refdata(), None
        p.usage = SimpleNamespace(cost_for=lambda key: 0.0)
        p.docs = SimpleNamespace(load=load)
        p.label_index = LabelIndex(tmp_path / "index.json")
        p.resolver = SimpleNamespace(resolve_many=resolve_many)
        p.agent = SimpleNamespace(verify=verify or no_verdict)
        decl = declaration([item("plant", "plant:1", "Curcuma longa L.")])
        decl.attachments = [AttachmentDTO(type="LABEL", url=u) for u in files]
        return asyncio.run(p.analyze(decl))

    return run


def _front():
    """A readable label file without any mandatory statement (they are on the back)."""
    absent = mentions(**{k: mention("absent") for k in CORE_MENTIONS})
    return label([ingredient("curcuma")], ments=absent, text="curcuma Produit Test Marque").files[0]


def test_compliant_label_passes(analyze):
    out = analyze({"a": label([ingredient("curcuma")]).files[0]})
    assert out["decision"]["decision"] == "PASS"


def test_undeclared_unauthorised_plant_blocks(analyze):
    out = analyze({"a": label([ingredient("curcuma"), ingredient("Ephedra sinica")]).files[0]})
    assert out["decision"]["decision"] == "BLOCK"
    assert "R-ART-BYPASS" in out["decision"]["reason_codes"]


@pytest.mark.parametrize("failure", [RuntimeError("download failed: HTTP 503"), LLMError("OCR timeout")])
def test_one_unread_file_gives_an_error_not_a_decision(analyze, failure):
    # the statements printed on the unread back used to be reported as absent
    out = analyze({"front": _front(), "back": failure})
    assert out["decision"]["decision"] == "ERROR"


def test_invalid_file_is_still_a_finding(analyze):
    out = analyze({"a": DocumentError("unrecognised file format")})
    assert out["decision"]["reason_codes"] == ["R-DOC-UNREADABLE"]


def test_absences_nobody_verified_do_not_block(analyze):
    assert analyze({"front": _front()})["decision"]["decision"] == "PASS"


def test_agent_failure_gives_an_error_not_a_decision(analyze):
    async def down(*a):
        raise LLMError("HTTP 503")

    out = analyze({"a": label([ingredient("curcuma"), ingredient("Ephedra sinica")]).files[0]}, verify=down)
    assert out["decision"]["decision"] == "ERROR"
