import json

import pytest

from src import triage_agent
from src.schemas import TriageResult
from src.triage_agent import MockBackend, build_escalations, is_urgent, read_jsonl


def test_mock_is_deterministic():
    b = MockBackend()
    t = "Charged twice this month, need a refund immediately."
    assert b.classify(t) == b.classify(t)


def test_mock_extraction_examples():
    b = MockBackend()
    e = b.classify("I was charged twice this month. Need a refund immediately.")[0]
    assert (e.category, e.normalized_issue_tag, e.churn_risk) == ("billing_friction", "double_charge", "high")
    e = b.classify("Please add a dark mode, my eyes hurt.")[0]
    assert (e.category, e.normalized_issue_tag, e.churn_risk) == ("feature_request", "dark_mode", "low")
    e = b.classify("I had no idea what to do after signing up.")[0]
    assert e.normalized_issue_tag == "onboarding_confusing"  # 'signing up' must not match 'sign in'
    assert b.classify("something vague")[0].normalized_issue_tag == "unclassified"


def test_all_results_validate(pipeline):
    rows = read_jsonl(pipeline["out"] / "triage_results.jsonl")
    raw = read_jsonl(pipeline["data"] / "feedback_raw.jsonl")
    assert len(rows) == len(raw) > 0
    for r in rows:
        TriageResult(**r)


def mk(cat, risk):
    return TriageResult(feedback_id="f", user_id="u", source="s", text="t", category=cat, product_area="auth",
                        sentiment_score=0, churn_risk=risk, normalized_issue_tag="login_loop",
                        latency_ms=1, input_tokens=1, output_tokens=1)


def test_escalation_routing():
    results = [mk("bug", "high"), mk("billing_friction", "high"), mk("feature_request", "high"),
               mk("ux_confusion", "high"), mk("bug", "medium"), mk("billing_friction", "low")]
    assert [is_urgent(r) for r in results] == [True, True, False, False, False, False]
    assert len(build_escalations(results)) == 2


def test_escalation_file_matches_results(pipeline):
    esc = json.load(open(pipeline["out"] / "urgent_escalations.json"))
    rows = read_jsonl(pipeline["out"] / "triage_results.jsonl")
    assert len(esc) == sum(1 for r in rows if r["churn_risk"] == "high" and r["category"] in ("bug", "billing_friction"))


def test_live_mode_requires_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    pytest.importorskip("anthropic")
    with pytest.raises(RuntimeError):
        triage_agent.get_backend(mock=False)


class FlakyBackend:
    """Fails on every second item to prove one API error doesn't lose the run."""
    def __init__(self):
        self.n = 0

    def classify(self, text):
        self.n += 1
        if self.n % 2 == 0:
            raise TimeoutError("simulated API timeout")
        return MockBackend().classify(text)


def test_per_item_failure_falls_back_and_saves_incrementally():
    items = [{"feedback_id": f"f{i}", "user_id": "u1", "text": "Please add a dark mode"} for i in range(4)]
    saved = []
    res = triage_agent.triage_items(items, FlakyBackend(), on_result=saved.append)
    assert len(res) == len(saved) == 4
    assert [r.error is not None for r in res] == [False, True, False, True]
    assert res[1].normalized_issue_tag == "unclassified" and "TimeoutError" in res[1].error
