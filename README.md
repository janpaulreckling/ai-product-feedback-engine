# AI Product Feedback Triage & Feature Impact Engine

Turns unstructured customer voice into a ranked product roadmap with dollars attached: an LLM triages raw feedback into structured labels, a 40-row gold standard measures how good that triage is, and DuckDB SQL joins the labels to product telemetry and subscriptions to answer **"which bug or feature request puts the most ARR at risk, and what does it do to funnel conversion and 30-day retention?"**

All data is synthetic and seeded, so everything is reproducible and runs **offline at zero cost** (`--mock`).

![Dashboard preview](docs/dashboard_preview.png)

*Open `reports/dashboard.html` in any browser (single file, no dependencies). The priority-weight sliders re-rank the roadmap live.*

## Problem
Product teams drown in tickets, app reviews, NPS comments and churn exit surveys, while roadmap decisions are made on dashboards that never see that text. This project bridges the two and makes the trade-off explicit: priority is a transparent weighted score (revenue 60%, retention 30%, volume 10%) that a Product Owner can change in one JSON file.

## Architecture

```mermaid
flowchart LR
    A[Unstructured Feedback<br/>feedback_raw.jsonl] --> B[Structured LLM Triage<br/>Pydantic schema, mock or live]
    B --> C[Gold-Standard Eval<br/>40 labeled rows, scorecard]
    B --> E[Escalation Queue<br/>high churn bugs + billing]
    B --> D[DuckDB Product/ARR Impact<br/>events + subscriptions join]
    T[users / product_events / subscriptions] --> D
    K[config/scoring_config.json<br/>weights, pricing, gates] --> D
    K --> C
    D --> F[Roadmap Priority Matrix<br/>+ charts + dashboard]
```

| Stage | File | Output |
|---|---|---|
| 1. Synthetic data + gold set | `src/generate_data.py` | `data/*.csv`, `data/feedback_raw.jsonl`, `data/gold_standard_eval.jsonl` |
| 2. AI triage | `src/triage_agent.py`, `src/schemas.py` | `output/triage_results.jsonl`, `output/urgent_escalations.json` |
| 3. LLM evaluation | `src/evaluate_llm.py` | `reports/eval_scorecard.md` |
| 4. Impact SQL | `sql/feature_impact.sql`, `src/impact.py` | `reports/roadmap_prioritization.md` |
| 5. Charts + dashboard | `src/charts.py`, `src/dashboard.py` | `reports/charts/*.png`, `reports/dashboard.html` |

Taxonomy lives in `src/taxonomy.py`; scoring weights, LLM pricing and quality gates live in `config/scoring_config.json` (each with a written business rationale).

## Run it
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python main.py --mock              # offline, deterministic, $0 (exits 1 if a quality gate fails)
python main.py --mock --no-gate    # same, but a failed gate is reported without a non-zero exit
export ANTHROPIC_API_KEY=...       # never commit keys; .env is git-ignored
python main.py --live              # real LLM triage (default model claude-haiku-5-5, override with --model)
pytest                             # 44 tests: schemas, mock extraction, eval math, SQL integrity, config, charts, dashboard
```

## Priority score
`score = 100 x (0.60 x ARR at risk + 0.30 x 30-day retention drop + 0.10 x feedback volume) / sum(weights)`, each component scaled 0-1 by its maximum across issues.
Revenue is weighted highest because it is the only component measured in dollars and comparable across bugs, billing issues and feature requests; retention gap is a noisier leading indicator on small cohorts; volume is a tie-breaker. See `config/scoring_config.json` for the full rationale and edit the weights there (or try them live in the dashboard).

## Eval scorecard (honest baseline)
**Measured with the deterministic `--mock` keyword-rule backend. No live LLM has been run yet** (no API key was available when this was built), so there are no real LLM metrics here; running `python main.py --live` regenerates `reports/eval_scorecard.md` with them.

| Metric (40-row gold set, `--mock`) | Value | Gate | Status |
|---|---|---|---|
| Category accuracy | 90.0% | >= 85% | PASS |
| High churn-risk precision | 72.7% | >= 75% | FAIL |
| High churn-risk recall | 80.0% | >= 80% | PASS |
| High churn-risk F1 | 76.2% | - | - |
| Simulated avg latency | 248 ms | - | - |
| Estimated cost / 1,000 items | $0.48 | - | - |

The mock deliberately fails the precision gate: it is a keyword baseline for a real LLM to beat, and it misses the hard gold cases (sarcasm, indirect phrasing). Cost uses the assumed prices in the config; the mock itself costs $0.

## Roadmap matrix (top rows)
Full table: `reports/roadmap_prioritization.md`.

| Rank | Issue | Score | 30d retention delta | ARR impact (at risk + churned) |
|---|---|---|---|---|
| 1 | `double_charge` (billing) | 90.8 | -36.3 pp | $8,484 |
| 2 | `cant_cancel` (billing) | 75.9 | -15.1 pp | $8,909 |
| 3 | `sync_failure` (bug) | 49.0 | -14.1 pp | $4,423 |

## Design notes
- **Honest eval:** the gold set is 34 stratified corpus rows plus 6 hand-written hard cases. Mock labels follow the generator's taxonomy, so treat the numbers as a harness demo, not a claim about real-world LLM accuracy.
- **SQL integrity:** zero orphan `user_id`s, `NULLIF` guards on every ratio, tested with empty and zero-ARR inputs; the SQL score is tested against a Python reference of the same formula.
- **Correlational, not causal:** affected-vs-unaffected gaps show association on synthetic data. Churn-risk weights (high 0.60 / medium 0.30 / low 0.10) are Product Owner assumptions.
- **Retention:** users whose day-30 mark is after the last observed event are excluded (right-censoring). Billing tags have no funnel metric because they only occur for paying users.
- **Resilience:** live mode uses a 30 s timeout with 3 SDK retries; a failing item falls back to `unclassified` (logged in `output/triage_errors.json`), results are written line by line, and the run aborts if more than 10% of items fail.
- **Public `docs/`:** `docs/` is published via GitHub Pages (`docs/index.html` is the live dashboard, regenerated by `main.py` together with `reports/dashboard.html`). It must only ever hold synthetic data.
- **Security:** `.env`, API keys and `*.duckdb` are git-ignored; DuckDB runs in memory only; the dashboard makes no network calls and renders feedback text via `textContent`.
