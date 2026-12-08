# AI Product Feedback Triage & Feature Impact Engine

## Problem
Product teams drown in unstructured customer voice (tickets, app reviews, NPS comments, churn exit surveys) while roadmap
decisions are made on quantitative dashboards that never see that text. This project bridges the two: an LLM turns raw feedback
into structured, benchmarked labels, and DuckDB SQL joins those labels to product telemetry and subscriptions to answer
**"which bug or feature request puts the most ARR at risk, and what does it do to funnel conversion and 30-day retention?"**

All data is synthetic and seeded, so the whole pipeline is reproducible and runs **offline at zero cost** (`--mock`).

## Architecture

```mermaid
flowchart LR
    A[Unstructured Feedback<br/>feedback_raw.jsonl] --> B[Structured LLM Triage<br/>Pydantic schema, mock or live]
    B --> C[Gold-Standard Eval<br/>40 labeled rows, scorecard]
    B --> E[Escalation Queue<br/>high churn bugs + billing]
    B --> D[DuckDB Product/ARR Impact<br/>events + subscriptions join]
    T[users / product_events / subscriptions] --> D
    D --> F[Roadmap Priority Matrix]
```

| Stage | File | Output |
|---|---|---|
| 1. Synthetic data + gold set | `src/generate_data.py` | `data/*.csv`, `data/feedback_raw.jsonl`, `data/gold_standard_eval.jsonl` |
| 2. AI triage | `src/triage_agent.py`, `src/schemas.py` | `output/triage_results.jsonl`, `output/urgent_escalations.json` |
| 3. LLM evaluation | `src/evaluate_llm.py` | `reports/eval_scorecard.md` |
| 4. Impact SQL | `sql/feature_impact.sql`, `src/impact.py` | `reports/roadmap_prioritization.md` |

Taxonomy (categories, product areas, issue tags, funnel mapping) lives in `src/taxonomy.py`.

## Run it
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python main.py --mock     # full pipeline, offline, deterministic, $0; exits 1 if a quality gate fails
python main.py --mock --no-gate   # same, but report failed gates without a non-zero exit
pytest                    # 32 tests: schemas, mock extraction, eval math, SQL integrity
```
Live LLM mode (needs `ANTHROPIC_API_KEY` in your environment, never committed): `python main.py --model claude-haiku-5-5`.

## Sample output (mock backend)
**Eval scorecard** (`reports/eval_scorecard.md`): category accuracy 90.0%, high churn-risk recall 80.0% (pass) but precision 72.7%
(fails the 75% gate), ~250 ms simulated latency, ~$0.48 estimated per 1,000 items. The mock misses the deliberately hard
gold cases, leaving headroom a real LLM should beat.

**Roadmap matrix** (`reports/roadmap_prioritization.md`), top rows:

| Rank | Issue tag | Funnel delta | 30d retention delta | Exposed ARR | Weighted ARR | Churned ARR |
|---|---|---|---|---|---|---|
| 1 | `double_charge` (billing) | n/a | -36.3 pp | $2,928 | $1,296 | $7,188 |
| 2 | `cant_cancel` (billing) | n/a | -15.1 pp | $6,348 | $3,809 | $5,100 |
| 3 | `sync_failure` (bug) | -17.0 pp | -14.1 pp | $4,260 | $1,843 | $2,580 |

## Design notes
- **Honest eval:** the gold set is 34 stratified corpus rows plus 6 hand-written hard cases. Mock labels follow the generator's
  taxonomy, so treat the numbers as a harness demo, not a claim about real-world LLM accuracy.
- **SQL integrity:** zero orphan `user_id`s, `NULLIF` guards on every ratio, tested with empty and zero-ARR inputs.
- **Correlational, not causal:** affected-vs-unaffected gaps show association. Churn weights (high 0.60 / medium 0.30 / low 0.10) are PO assumptions.
- **Resilience:** live mode uses a 30 s timeout with 3 SDK retries; a failing item falls back to `unclassified` (logged in `output/triage_errors.json`) and results are written line by line.
- **Retention:** users whose day-30 mark is after the last observed event are excluded (right-censoring). Billing tags have no funnel metric because they only occur for paying users.
- **Security:** `.env`, API keys and `*.duckdb` are git-ignored; DuckDB runs in memory only.
