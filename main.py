"""End-to-end pipeline: `python main.py --mock` runs everything offline with zero API cost."""
from __future__ import annotations

import argparse
from pathlib import Path

from src import evaluate_llm, generate_data, impact, triage_agent

ROOT = Path(__file__).resolve().parent
MAX_ERROR_RATE = 0.10  # live mode: abort before eval/SQL if more than 10% of items failed


def main() -> None:
    ap = argparse.ArgumentParser(description="AI Product Feedback Triage & Feature Impact Engine")
    ap.add_argument("--mock", action="store_true", help="deterministic offline mode (no API key, no cost)")
    ap.add_argument("--model", default=triage_agent.DEFAULT_MODEL, help="LLM model for live mode")
    ap.add_argument("--no-gate", action="store_true", help="report failed quality gates but exit 0")
    a = ap.parse_args()

    print("[1/4] Generating synthetic data + gold-standard set ->", ROOT / "data")
    print("     ", generate_data.generate(ROOT / "data"))

    print(f"[2/4] AI triage ({'mock' if a.mock else a.model}) -> output/")
    tri = triage_agent.run(ROOT / "data", ROOT / "output", mock=a.mock, model=a.model)
    print("     ", tri)
    error_rate = tri["errors"] / tri["triaged"] if tri["triaged"] else 0.0
    if error_rate > MAX_ERROR_RATE:
        print(f"FAIL: {error_rate:.0%} of items errored (max {MAX_ERROR_RATE:.0%}); see output/triage_errors.json")
        raise SystemExit(1)

    print("[3/4] Evaluating against gold standard -> reports/eval_scorecard.md")
    m = evaluate_llm.run(ROOT / "data", ROOT / "reports", mock=a.mock, model=a.model)
    print(f"      category acc {m['category_accuracy']:.1%} | high-risk P {m['high_risk_precision']:.1%} "
          f"R {m['high_risk_recall']:.1%} | est. cost ${m['est_cost_usd']:.4f}")

    print("[4/4] DuckDB product & ARR impact -> reports/roadmap_prioritization.md")
    rows = impact.run(ROOT / "data", ROOT / "output", ROOT / "reports")
    for r in rows[:3]:
        print(f"      #{r['priority_rank']} {r['issue_tag']}: ${r['weighted_arr_usd']:,.0f} weighted ARR")
    bad = evaluate_llm.failed_gates(m)
    if bad:
        print(f"FAIL: quality gates not met: {', '.join(bad)} (thresholds in src/evaluate_llm.py)")
        if not a.no_gate:
            raise SystemExit(1)
    else:
        print("PASS: all quality gates met")
    print("Done.")


if __name__ == "__main__":
    main()
