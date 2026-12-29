"""Verification agent: the loop (`verify`) with a scripted model, and the checks on its quotes."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from ai_v2 import agent as agent_module
from ai_v2.agent import Doctrine, VerificationAgent, _numbers, _quantities
from ai_v2.config import Settings
from ai_v2.extract import MergedLabel
from ai_v2.llm import LLMError
from ai_v2.schemas import Evidence, Finding, FraudType, Severity

from .factories import declaration, refdata


def _finding(code, severity=Severity.MAJOR, quote=None, confidence=0.9):
    return Finding(
        id="F1",
        code=code,
        severity=severity,
        fraud_type=FraudType.label_noncompliance,
        confidence=confidence,
        title="t",
        detail="d",
        evidence=[Evidence(quote=quote, page=0)] if quote else [],
        grounded=bool(quote),
    )


class ScriptedModel:
    """Plays one list of (tool, arguments) per turn."""

    def __init__(self, *turns):
        self.turns, self.seen = list(turns), []

    async def chat_tools(self, stage, model, messages, tools, **kw):
        self.seen.append(json.dumps(messages, ensure_ascii=False))
        calls = self.turns.pop(0)
        return {
            "tool_calls": [
                {"id": str(i), "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)
            ]
        }


def _verify(model, finding, label_text=""):
    ag = VerificationAgent(Settings(), refdata(), model, None, None)
    doc = SimpleNamespace(pages=[object()], page_data_url=lambda *a: "data:image/jpeg;base64,x")
    label = MergedLabel(files=[], extra_text=label_text)
    return asyncio.run(ag.verify(declaration(), [doc], label, [finding]))


def _verdict(verdict, **kw):
    return ("rendre_verdict", {"verdicts": [{"finding_id": "F1", "verdict": verdict, "confidence": 0.95, **kw}]})


LOOK = ("voir_page", {"fichier": 0, "page": 0})


def test_confirmation_is_applied_after_looking_at_the_label():
    f = _finding("R-MEN-lot")
    info = _verify(ScriptedModel([LOOK], [_verdict("confirmed", explanation="absent")]), f)
    assert info["completed"] and f.verified == "confirmed" and f.confidence == 0.95


def test_refutation_is_applied():
    f = _finding("R-MEN-lot")
    _verify(ScriptedModel([_verdict("refuted", explanation="présent")]), f)
    assert f.verified == "refuted"


def test_unsupported_confirmation_becomes_uncertain():
    f = _finding("R-MEN-lot")
    _verify(ScriptedModel([_verdict("confirmed", explanation="absent")]), f)  # never looked at the label
    assert f.verified == "uncertain" and f.confidence < 0.9


@pytest.mark.parametrize("bad", [{"fichier": None, "page": 0}, {"fichier": "a", "page": 0}, ["x"]])
def test_invalid_tool_arguments_do_not_lose_the_verification(bad):
    f = _finding("R-MEN-lot")
    model = ScriptedModel([("convertir", {"valeur": "abc", "de": "mg", "vers": "g"}), ("voir_page", bad)], [LOOK])
    model.turns.append([_verdict("confirmed", explanation="absent")])
    info = _verify(model, f)
    assert info["completed"] and f.verified == "confirmed"
    assert "Paramètres invalides" in model.seen[1]  # the agent is told, so it can correct its call


def test_failed_page_view_does_not_count_as_looking():
    f = _finding("R-MEN-lot")
    bad = ("voir_page", {"fichier": None, "page": 0, "zone": "haut"})
    _verify(ScriptedModel([bad], [_verdict("confirmed", explanation="absent")]), f)
    assert f.verified == "uncertain"


def test_api_failure_is_not_swallowed():
    class Down:
        async def chat_tools(self, *a, **k):
            raise LLMError("HTTP 503")

    with pytest.raises(LLMError):
        _verify(Down(), _finding("R-MEN-lot"))


def test_simultaneous_first_searches_wait_for_the_doctrine(monkeypatch):
    # both searches start before the comments are embedded: the second one used to crash
    calls = []

    def rows(*a):
        calls.append(1)
        return [{"declaration_id": 1, "c": "a"}, {"declaration_id": 2, "c": "b"}]

    class Slow:
        async def embed(self, texts, stage=""):
            await asyncio.sleep(0.05 if stage == "embed_doctrine" else 0)
            return [[1.0, 0.0]] * len(texts)

    monkeypatch.setattr(agent_module, "fetchall", rows)

    async def go():
        d = Doctrine(Settings(), Slow(), exclude_declarations={2})
        return await asyncio.gather(d.search("x"), d.search("y"))

    assert asyncio.run(go()) == [["a"], ["a"]]  # and declaration 2, under evaluation, is excluded
    assert len(calls) == 1


def test_numbers_ignore_names_and_percentages():
    assert _numbers("Vitamine B6 : 1,4 mg (100 % VNR)") == {1.4}
    assert _numbers("Coenzyme Q10 1 000 mg, E330") == {1000}
    assert _quantities("0,1 g").keys() == _quantities("100 mg").keys()
    assert _quantities("5 µg").keys() == _quantities("5 μg").keys() != _quantities("5 mg").keys()
    assert _quantities("10 milliards UFC") == {("ufc", 1e10): 10}


@pytest.mark.parametrize(
    "claimed, quote, text, supported",
    [
        # the 6 of "B6" used to be enough to match the two quotes
        ("Vitamine B6 14 mg", "Vitamine B6 1,4 mg", "Vitamine B6 1,4 mg", False),
        ("Vitamine B6 14 mg (100 %)", "Vitamine B6 1,4 mg (100 %)", "Vitamine B6 1,4 mg (100 %)", False),
        ("Vitamine B6 1,4 mg", "Vitamine B6 1,4 mg", "Vitamine B6 1,4 mg", True),
        # a value that is nowhere on the label, one digit away from the real one
        ("Zinc 25 mg", "Zinc 25 mg", "Zinc 10 mg", False),
        ("Zinc 10 mg", "Zinc 10 mg", "| Zinc | 10 | mg |", True),
        ("Zinc 10", "Zinc 10 mg (100 % VNR)", "Zinc 10 mg (100 % VNR)", True),
        ("Zinc 0,01 g", "Zinc 10 mg", "Zinc 10 mg", True),
    ],
)
def test_quantity_confirmation_checks_the_value(claimed, quote, text, supported):
    ag = VerificationAgent(Settings(), refdata(), None, None, None)
    label = MergedLabel(files=[], extra_text=text)
    ok, _ = ag._confirmation_supported(_finding("R-DOSE-HIGHER", quote=claimed), quote, label, True, True)
    assert ok is supported
