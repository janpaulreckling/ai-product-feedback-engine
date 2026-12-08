"""Stage 4 runner - loads data into in-memory DuckDB, executes sql/feature_impact.sql, writes the roadmap report."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, List, Optional

import duckdb

from src.config import load_config
from src.taxonomy import AREA_STEP

ROOT = Path(__file__).resolve().parent.parent
SQL_PATH = ROOT / "sql" / "feature_impact.sql"


def connect(data_dir: Path, triage_path: Path, config: Optional[Dict] = None) -> duckdb.DuckDBPyConnection:
    """In-memory connection (no .duckdb file is ever written) with all source tables registered."""
    con = duckdb.connect(":memory:")
    d = Path(data_dir)
    con.execute(f"CREATE TABLE users AS SELECT * FROM read_csv_auto('{d / 'users.csv'}')")
    con.execute(f"CREATE TABLE events AS SELECT * FROM read_csv_auto('{d / 'product_events.csv'}')")
    con.execute(f"CREATE TABLE subscriptions AS SELECT * FROM read_csv_auto('{d / 'subscriptions.csv'}')")
    con.execute(f"CREATE TABLE triage AS SELECT * FROM read_json_auto('{triage_path}')")
    con.execute("CREATE TABLE area_step (product_area VARCHAR, funnel_step VARCHAR)")
    con.executemany("INSERT INTO area_step VALUES (?, ?)", list(AREA_STEP.items()))
    cfg = config or load_config()
    con.execute("CREATE TABLE risk_weight (risk_rank INT, churn_risk VARCHAR, weight DOUBLE)")
    con.executemany("INSERT INTO risk_weight VALUES (?, ?, ?)",
                    [(3, "high", cfg["churn_risk_weights"]["high"]),
                     (2, "medium", cfg["churn_risk_weights"]["medium"]),
                     (1, "low", cfg["churn_risk_weights"]["low"])])
    pw = cfg["priority_weights"]
    con.execute("CREATE TABLE priority_weights (arr_at_risk DOUBLE, retention_delta DOUBLE, feedback_volume DOUBLE)")
    con.execute("INSERT INTO priority_weights VALUES (?, ?, ?)",
                [pw["arr_at_risk"], pw["retention_delta"], pw["feedback_volume"]])
    return con


def run_sql(con: duckdb.DuckDBPyConnection, sql_path: Path = SQL_PATH) -> List[Dict[str, object]]:
    cur = con.execute(Path(sql_path).read_text())
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _pp(x) -> str:
    return "n/a" if x is None else f"{x * 100:+.1f} pp"


def render_roadmap(rows: List[Dict[str, object]], config: Optional[Dict] = None) -> str:
    cfg = config or load_config()
    pw, cw = cfg["priority_weights"], cfg["churn_risk_weights"]
    total_weighted = sum(r["weighted_arr_usd"] + r["churned_arr_usd"] for r in rows)
    fully_churned = [r["issue_tag"] for r in rows if r["exposed_arr_usd"] == 0 and r["churned_arr_usd"] > 0]
    lines = [
        "# Product Roadmap Priority Matrix", "",
        f"Ranked by priority score (0-100) = {pw['arr_at_risk']:.2f} x ARR at risk + {pw['retention_delta']:.2f} x 30-day retention drop "
        f"+ {pw['feedback_volume']:.2f} x feedback volume, each scaled to the max across issues (weights: `config/scoring_config.json`). "
        "Generated from AI-extracted issue tags joined to product events and subscriptions (`sql/feature_impact.sql`).", "",
        f"Total impact (churn-weighted active ARR + churned ARR) across all tags: **${total_weighted:,.0f}**", "",
        "| Rank | Tier | Score | Issue tag | Category | Area | Affected users | Funnel delta | 30d retention delta | Exposed ARR | Weighted ARR | Churned ARR | Impact type | Share of total impact |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        share = r["share_of_total_impact"]
        step_note = " (`%s`)" % r["funnel_step"] if r["funnel_step"] else ""
        lines.append(
            f"| {r['priority_rank']} | {r['priority_tier']} | {r['priority_score']:.1f} | `{r['issue_tag']}` | {r['category']} | {r['product_area']} "
            f"| {r['affected_users']} | {_pp(r['funnel_delta'])}{step_note} | {_pp(r['retention_delta'])} "
            f"| ${r['exposed_arr_usd']:,.0f} | ${r['weighted_arr_usd']:,.0f} | ${r['churned_arr_usd']:,.0f} | {r['impact_type']} "
            f"| {'n/a' if share is None else f'{share * 100:.1f}%'} |"
        )
    if fully_churned:
        lines += ["", "> **Already lost:** every paying affected user has canceled for "
                  + ", ".join(f"`{t}`" for t in fully_churned) + ", so active exposed ARR is $0. "
                  "Their rank is driven by churned ARR and the retention gap."]
    lines += ["", "## Top priorities", ""]
    for r in rows[:3]:
        lines.append(
            f"- **#{r['priority_rank']} `{r['issue_tag']}`** ({r['category']}, {r['product_area']}): "
            f"{r['affected_users']} users affected, ${r['exposed_arr_usd']:,.0f} active ARR exposed "
            f"(${r['weighted_arr_usd']:,.0f} churn-weighted), retention {_pp(r['retention_delta'])} vs unaffected, "
            f"${r['churned_arr_usd']:,.0f} ARR already churned."
        )
    lines += [
        "", "## Method & assumptions", "",
        "- **Affected** = users with at least one feedback item triaged to the tag; **unaffected** = all other users.",
        "- **Funnel delta** = share reaching the tag's mapped funnel step (affected minus unaffected); see `AREA_STEP` in `src/taxonomy.py`. Billing tags have no funnel metric (n/a): they only occur for users who already paid.",
        "- **30d retention** = any product event 30+ days after signup; users whose day-30 mark is after the last observed event are excluded (right-censoring). **ARR** = MRR x 12 on active subscriptions.",
        "- **Churned ARR** (canceled subscriptions of affected users) counts in full in the priority score and share.",
        f"- **Churn-risk weights** (config, Product Owner assumption): high {cw['high']:.2f}, medium {cw['medium']:.2f}, low {cw['low']:.2f} of exposed ARR.",
        f"- **Why revenue is weighted highest:** {pw['rationale']['arr_at_risk']}",
        "- **Revenue Opportunity** is the same weighted ARR for feature requests (retention/expansion at stake); **ARR at Risk** for bugs, billing and UX.",
        "- Correlational analysis on synthetic data: gaps show association, not proven causation. Small groups are noisy.",
    ]
    return "\n".join(lines) + "\n"


def run(data_dir: Path = ROOT / "data", out_dir: Path = ROOT / "output",
        report_dir: Path = ROOT / "reports", config: Optional[Dict] = None) -> List[Dict[str, object]]:
    cfg = config or load_config()
    con = connect(data_dir, Path(out_dir) / "triage_results.jsonl", cfg)
    rows = run_sql(con)
    Path(report_dir).mkdir(parents=True, exist_ok=True)
    (Path(report_dir) / "roadmap_prioritization.md").write_text(render_roadmap(rows, cfg))
    return rows


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(f"{len(run())} issue tags ranked -> reports/roadmap_prioritization.md")
