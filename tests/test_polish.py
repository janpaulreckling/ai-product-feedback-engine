import copy
import json
import re

import pytest

from src import charts, dashboard, evaluate_llm as ev, impact
from src.config import DEFAULT_CONFIG_PATH, load_config
from src.triage_agent import read_jsonl


def test_config_loads_with_rationale_and_expected_defaults():
    cfg = load_config()
    pw = cfg["priority_weights"]
    assert (pw["arr_at_risk"], pw["retention_delta"], pw["feedback_volume"]) == (0.60, 0.30, 0.10)
    assert all(len(pw["rationale"][k]) > 40 for k in ("arr_at_risk", "retention_delta", "feedback_volume"))
    assert "highest" in pw["rationale"]["arr_at_risk"]
    assert cfg["llm_pricing"]["input_per_mtok"] > 0 and cfg["llm_pricing"]["rationale"]


@pytest.mark.parametrize("mutate", [
    lambda c: c["priority_weights"].update(arr_at_risk=-1),
    lambda c: c["priority_weights"].update(arr_at_risk=0, retention_delta=0, feedback_volume=0),
    lambda c: c["churn_risk_weights"].update(high=1.5),
    lambda c: c["llm_pricing"].update(input_per_mtok=-1),
])
def test_invalid_config_rejected(tmp_path, mutate):
    cfg = copy.deepcopy(json.loads(DEFAULT_CONFIG_PATH.read_text()))
    mutate(cfg)
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(cfg))
    with pytest.raises(ValueError):
        load_config(p)


def test_pricing_comes_from_config():
    cheap = {"input_per_mtok": 0.0, "output_per_mtok": 0.0}
    assert ev.estimate_cost(10_000_000, 10_000_000, cheap) == 0.0
    assert ev.estimate_cost(1_000_000, 0, {"input_per_mtok": 2.0, "output_per_mtok": 9.0}) == 2.0


def test_weights_change_ranking(pipeline):
    def top(weights):
        cfg = load_config()
        cfg["priority_weights"].update(weights)
        return impact.run_sql(impact.connect(pipeline["data"], pipeline["out"] / "triage_results.jsonl", cfg))[0]["issue_tag"]
    by_volume = top({"arr_at_risk": 0, "retention_delta": 0, "feedback_volume": 1})
    by_arr = top({"arr_at_risk": 1, "retention_delta": 0, "feedback_volume": 0})
    rows = impact.run_sql(impact.connect(pipeline["data"], pipeline["out"] / "triage_results.jsonl"))
    assert by_volume == max(rows, key=lambda r: r["affected_users"])["issue_tag"]
    assert by_arr == max(rows, key=lambda r: r["arr_impact_usd"])["issue_tag"]


def reference_score(row, rows, w):
    """Python mirror of the SQL (and dashboard JS) formula; guards against the three drifting apart."""
    mx = lambda k: max(r[k] for r in rows) or 0  # noqa: E731
    sc = lambda v, m: v / m if m else 0  # noqa: E731
    total = w["arr_at_risk"] + w["retention_delta"] + w["feedback_volume"]
    return 100 * (w["arr_at_risk"] * sc(row["arr_impact_usd"], mx("arr_impact_usd"))
                  + w["retention_delta"] * sc(row["retention_drop"], mx("retention_drop"))
                  + w["feedback_volume"] * sc(row["affected_users"], mx("affected_users"))) / total


def test_sql_score_matches_reference_formula(pipeline):
    cfg = load_config()
    rows = impact.run_sql(impact.connect(pipeline["data"], pipeline["out"] / "triage_results.jsonl", cfg))
    for r in rows:
        assert r["priority_score"] == pytest.approx(reference_score(r, rows, cfg["priority_weights"]))
        assert 0 <= r["priority_score"] <= 100


@pytest.fixture(scope="module")
def built(pipeline, tmp_path_factory):
    out = tmp_path_factory.mktemp("rep")
    cfg = load_config()
    rows = impact.run(pipeline["data"], pipeline["out"], out, config=cfg)
    metrics = ev.run(pipeline["data"], out, mock=True, config=cfg)
    paths = charts.render_charts(rows, out / "charts")
    esc = json.loads((pipeline["out"] / "urgent_escalations.json").read_text())
    n = len(read_jsonl(pipeline["out"] / "triage_results.jsonl"))
    html_path = dashboard.write_dashboard(out / "dashboard.html", rows, metrics, esc, n, cfg, paths, "mock")
    return {"paths": paths, "html": html_path.read_text(), "rows": rows, "esc": esc, "n": n}


def test_charts_are_pngs(built):
    for p in built["paths"].values():
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and p.stat().st_size > 10_000


def test_dashboard_is_self_contained(built):
    html = built["html"]
    assert not re.search(r'(src|href)\s*=\s*["\']https?://', html)
    assert not re.search(r"<link[^>]+stylesheet", html) and "<script src" not in html
    assert html.count("data:image/png;base64,") == 2
    for token in ('id="w-arr"', 'id="w-ret"', 'id="w-vol"', "tabular-nums", "#F8FAFC", "#E2E8F0", "esc-list"):
        assert token in html


def test_dashboard_payload_is_valid_json_and_matches(built):
    m = re.search(r'<script id="data" type="application/json">(.*?)</script>', built["html"], re.S)
    data = json.loads(m.group(1))
    assert len(data["rows"]) == len(built["rows"])
    assert data["kpi"]["escalations"] == len(built["esc"]) and data["kpi"]["feedback"] == built["n"]
    assert data["weights"] == {"arr": 0.6, "ret": 0.3, "vol": 0.1}


def test_dashboard_script_injection_is_neutralized():
    s = dashboard._json_for_script({"t": "</script><script>alert(1)</script>"})
    assert "</script" not in s and json.loads(s.replace("<\\/", "</"))["t"].startswith("</script>")


def test_pages_copy_matches_report():
    """docs/index.html (GitHub Pages) must be byte-identical to reports/dashboard.html; main.py writes both."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    report, pages = root / "reports" / "dashboard.html", root / "docs" / "index.html"
    if not report.exists() or not pages.exists():
        pytest.skip("run `python main.py --mock` first to generate the dashboard")
    assert pages.read_bytes() == report.read_bytes(), "regenerate with `python main.py --mock`"
