"""Download of label files (documents.py), with a fake HTTP transport."""

import asyncio

import httpx
import pytest

from ai_v2.config import Settings
from ai_v2.documents import DocumentError, DocumentStore


def _load(tmp_path, response, **settings):
    async def go():
        store = DocumentStore(Settings(data_dir=tmp_path, **settings))
        await store.aclose()
        store._http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: response))
        try:
            return await store.load("https://media.test/label.pdf")
        finally:
            await store.aclose()

    return asyncio.run(go())


@pytest.mark.parametrize("status", [403, 404, 500, 503])
def test_storage_failure_is_not_the_files_fault(tmp_path, status):
    # a DocumentError can block the declaration: an unavailable storage must not raise one
    with pytest.raises(RuntimeError) as e:
        _load(tmp_path, httpx.Response(status))
    assert not isinstance(e.value, DocumentError)


def test_invalid_file_is_a_document_error(tmp_path):
    with pytest.raises(DocumentError):
        _load(tmp_path, httpx.Response(200, content=b"PK not a label"))


def test_oversized_file_is_a_document_error(tmp_path):
    with pytest.raises(DocumentError):
        _load(tmp_path, httpx.Response(200, content=b"%PDF-" + b"0" * 100), max_file_bytes=50)
