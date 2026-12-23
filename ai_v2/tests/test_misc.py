"""Units, quote grounding, cache."""

from ai_v2.cache import Cache
from ai_v2.text import e_numbers, quote_in_text
from ai_v2.units import convert


def test_units():
    assert convert(1, "mg", "µg") == 1000
    assert convert(500, "µg", "mg") == 0.5
    assert convert(1000, "UI", "µg", "vitamine D3") == 25
    assert convert(10, "milliards UFC", "UFC") == 1e10
    assert convert(5, "ml", "g") is None


def test_quote_grounding_tolerates_ocr_noise():
    text = "INGREDIENTS : Extrait sec de racine de Rhodiola rosea (3% rosavines), gelule vegetale (HPMC)."
    assert quote_in_text("Extrait sec de racine de Rhodiola rosea", text) == 100
    assert quote_in_text("Extrait sec de racine de Rhodiola rossea", text) >= 85
    assert quote_in_text("Ginkgo biloba", text) < 70
    assert e_numbers("acide citrique (E 330), E160a") == ["E330", "E160a"]


def test_cache_roundtrip(tmp_path):
    c = Cache(tmp_path / "c.sqlite")
    k = c.key("extract", file="abc", prompt="p1")
    assert k == c.key("extract", prompt="p1", file="abc")  # key order does not matter
    assert c.get(k) is None
    c.set(k, {"a": 1})
    assert c.get(k) == {"a": 1}
    assert c.key("extract", file="abc", prompt="p2") != k  # changing the prompt invalidates the cache
