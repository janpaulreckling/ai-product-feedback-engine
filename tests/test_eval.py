import pytest

from src import evaluate_llm as ev
from src.triage_agent import read_jsonl


def test_accuracy_and_zero_division():
    assert ev.accuracy(["a", "b", "a", "a"], ["a", "b", "b", "a"]) == 0.75
    assert ev.accuracy([], []) == 0.0
    assert ev.safe_div(1, 0) == 0.0


def test_precision_recall_math():
    gold = ["high", "high", "high", "low", "low", "medium"]
    pred = ["high", "high", "low", "high", "low", "low"]
    r = ev.precision_recall_f1(gold, pred)
    assert (r["tp"], r["fp"], r["fn"]) == (2, 1, 1)
    assert r["precision"] == pytest.approx(2 / 3) and r["recall"] == pytest.approx(2 / 3)
    assert r["f1"] == pytest.approx(2 / 3)


def test_no_positive_predictions_does_not_divide_by_zero():
    r = ev.precision_recall_f1(["low", "low"], ["low", "low"])
    assert r["precision"] == r["recall"] == r["f1"] == 0.0


def test_percentile_and_cost():
    assert ev.percentile([], 0.95) == 0.0
    assert ev.percentile([1, 2, 3, 4, 100], 0.95) == 100
    assert ev.estimate_cost(1_000_000, 1_000_000) == pytest.approx(ev.PRICE_IN_PER_MTOK + ev.PRICE_OUT_PER_MTOK)


def test_gold_set_shape(pipeline):
    gold = read_jsonl(pipeline["data"] / "gold_standard_eval.jsonl")
    assert len(gold) == 40 and len({g["feedback_id"] for g in gold}) == 40


def test_eval_run_is_deterministic_and_writes_scorecard(pipeline):
    rep = pipeline["root"] / "reports"
    m1 = ev.run(pipeline["data"], rep, mock=True)
    m2 = ev.run(pipeline["data"], rep, mock=True)
    assert m1 == m2
    text = (rep / "eval_scorecard.md").read_text()
    assert "Category accuracy" in text and "High churn-risk recall" in text
    assert 0.0 <= m1["category_accuracy"] <= 1.0


def test_length_mismatch_is_rejected(pipeline):
    gold = read_jsonl(pipeline["data"] / "gold_standard_eval.jsonl")
    with pytest.raises(AssertionError):
        ev.compute_metrics(gold, [])


def test_failed_gates():
    ok = {"category_accuracy": 0.9, "high_risk_precision": 0.9, "high_risk_recall": 0.9}
    assert ev.failed_gates(ok) == []
    assert ev.failed_gates({**ok, "high_risk_recall": 0.5}) == ["high_risk_recall"]
