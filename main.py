"""End-to-end pipeline.

  python main.py --mock   offline, deterministic, zero cost
  python main.py --live   real LLM triage (needs ANTHROPIC_API_KEY)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from src import charts, dashboard, evaluate_llm, generate_data, impact, triage_agent
from src.config import DEFAULT_CONFIG_PATH, load_config

ROOT = Path(__file__).resolve().parent
MAX_ERROR_RATE = 0.10  # live mode: abort before eval/SQL if more than 10% of items failed


def main() -> None:
    ap = argparse.ArgumentParser(description="AI Product Feedback Triage & Feature Impact Engine")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mock", action="store_true", help="deterministic offline mode (no API key, no cost)")
    mode.add_argument("--live", action="store_true", help="real LLM triage via the Anthropic API")
    ap.add_argument("--model", default=triage_agent.DEFAULT_MODEL, help="LLM model for --live")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="scoring/pricing config (JSON)")
    ap.add_argument("--no-gate", action="store_true", help="report failed quality gates but exit 0")
    a = ap.parse_args()

    cfg = load_config(Path(a.config))
    print(f"Config: {a.config}")

    print("[1/5] Generating synthetic data + gold-standard set ->", ROOT / "data")
    print("     ", generate_data.generate(ROOT / "data"))

    print(f"[2/5] AI triage ({'mock' if a.mock else a.model}) -> output/")
    tri = triage_agent.run(ROOT / "data", ROOT / "output", mock=a.mock, model=a.model)
    print("     ", tri)
    error_rate = tri["errors"] / tri["triaged"] if tri["triaged"] else 0.0
    if error_rate > MAX_ERROR_RATE:
        print(f"FAIL: {error_rate:.0%} of items errored (max {MAX_ERROR_RATE:.0%}); see output/triage_errors.json")
        raise SystemExit(1)

    print("[3/5] Evaluating against gold standard -> reports/eval_scorecard.md")
    m = evaluate_llm.run(ROOT / "data", ROOT / "reports", mock=a.mock, model=a.model, config=cfg)
    print(f"      category acc {m['category_accuracy']:.1%} | high-risk P {m['high_risk_precision']:.1%} "
          f"R {m['high_risk_recall']:.1%} | est. cost ${m['est_cost_usd']:.4f}")

    print("[4/5] DuckDB product & ARR impact -> reports/roadmap_prioritization.md")
    rows = impact.run(ROOT / "data", ROOT / "output", ROOT / "reports", config=cfg)
    for r in rows[:3]:
        print(f"      #{r['priority_rank']} {r['issue_tag']}: score {r['priority_score']:.1f}, ${r['arr_impact_usd']:,.0f} ARR impact")

    print("[5/5] Charts + dashboard -> reports/charts/, reports/dashboard.html, docs/index.html (GitHub Pages)")
    chart_paths = charts.render_charts(rows, ROOT / "reports" / "charts")
    escalations = json.loads((ROOT / "output" / "urgent_escalations.json").read_text())
    html = dashboard.render_dashboard(rows, m, escalations, tri["triaged"], cfg,
                                      chart_paths, "mock" if a.mock else a.model)
    # Both copies come from one render, so they cannot drift apart. docs/ is published via GitHub Pages:
    # it must only ever hold synthetic data (the dashboard embeds the generated feedback samples).
    for target in (ROOT / "reports" / "dashboard.html", ROOT / "docs" / "index.html"):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")

    bad = evaluate_llm.failed_gates(m, cfg["quality_gates"])
    if bad:
        print(f"FAIL: quality gates not met: {', '.join(bad)} (thresholds in config/scoring_config.json)")
        if not a.no_gate:
            raise SystemExit(1)
    else:
        print("PASS: all quality gates met")
    print("Done.")


if __name__ == "__main__":
    main()
