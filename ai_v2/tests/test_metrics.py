"""Evaluation metrics (eval/metrics.py)."""

from ai_v2.eval.gold_v1 import GoldEntry, GoldIssue, GoldComment
from ai_v2.eval.metrics import evaluate


def _entry(key, block, *categories):
    issues = [GoldIssue(category=c, elements=[], detail="") for c in categories]
    fields = {"key": key, "split": "positive" if block else "negative", "expected_block": block}
    return GoldEntry.model_construct(
        **fields, article="ART_15", structured=GoldComment.model_construct(issues=issues)
    )


def _result(decision, *findings):
    return {
        "decision": {"decision": decision, "risk_score": 0.5, "reason_codes": []},
        "findings": [{"code": c, "severity": s, "verified": v} for c, s, v in findings],
    }


def test_confusion_matrix_excludes_errors():
    gold = [_entry("a", True), _entry("b", True), _entry("c", False), _entry("d", False), _entry("e", True)]
    res = {"a": _result("BLOCK"), "b": _result("PASS"), "c": _result("BLOCK"), "d": _result("PASS")}
    res["e"] = _result("ERROR")
    m = evaluate(gold, res)
    assert [m["end_to_end"][k] for k in ("tp", "fp", "fn", "tn")] == [1, 1, 1, 1]
    assert m["errors"] == ["e"]
    # after adjudication the block of "c" was right
    m = evaluate(gold, res, adjudications={"c": {"expected_block": True}})
    assert m["end_to_end"]["precision"] == 1


def test_only_serious_findings_count_as_detections():
    gold = [_entry(k, True, "missing_mention", "other_label") for k in "abc"]
    res = {
        "a": _result("BLOCK", ("R-MEN-lot", "MAJOR", "confirmed")),
        "b": _result("PASS", ("R-MEN-lot", "MINOR", None)),
        "c": _result("PASS", ("R-MEN-lot", "MAJOR", "refuted")),
    }
    per_cat = evaluate(gold, res)["per_category"]
    assert per_cat["missing_mention"]["detected"] == 1
    assert "other_label" not in per_cat  # any finding would match
