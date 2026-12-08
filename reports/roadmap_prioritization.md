# Product Roadmap Priority Matrix

Ranked by priority score (0-100) = 0.60 x ARR at risk + 0.30 x 30-day retention drop + 0.10 x feedback volume, each scaled to the max across issues (weights: `config/scoring_config.json`). Generated from AI-extracted issue tags joined to product events and subscriptions (`sql/feature_impact.sql`).

Total impact (churn-weighted active ARR + churned ARR) across all tags: **$37,884**

| Rank | Tier | Score | Issue tag | Category | Area | Affected users | Funnel delta | 30d retention delta | Exposed ARR | Weighted ARR | Churned ARR | Impact type | Share of total impact |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | P0 | 90.8 | `double_charge` | billing_friction | billing | 17 | n/a | -36.3 pp | $2,928 | $1,296 | $7,188 | ARR at Risk | 22.4% |
| 2 | P0 | 75.9 | `cant_cancel` | billing_friction | billing | 16 | n/a | -15.1 pp | $6,348 | $3,809 | $5,100 | ARR at Risk | 23.5% |
| 3 | P0 | 49.0 | `sync_failure` | bug | integrations | 35 | -17.0 pp (`report_exported`) | -14.1 pp | $4,260 | $1,843 | $2,580 | ARR at Risk | 11.7% |
| 4 | P1 | 39.4 | `onboarding_confusing` | ux_confusion | onboarding | 43 | -28.8 pp (`onboarding_completed`) | -14.5 pp | $3,072 | $307 | $2,376 | ARR at Risk | 7.1% |
| 5 | P1 | 35.4 | `login_loop` | bug | auth | 28 | -23.0 pp (`project_created`) | -19.1 pp | $1,536 | $461 | $1,536 | ARR at Risk | 5.3% |
| 6 | P1 | 35.1 | `invoice_missing` | billing_friction | billing | 19 | n/a | +9.3 pp | $9,072 | $1,186 | $3,420 | ARR at Risk | 12.2% |
| 7 | P2 | 34.6 | `export_crash` | bug | reporting | 38 | -33.0 pp (`report_exported`) | -24.1 pp | $1,884 | $600 | $348 | ARR at Risk | 2.5% |
| 8 | P2 | 28.0 | `bulk_edit` | feature_request | collaboration | 31 | +4.2 pp (`invite_sent`) | -13.8 pp | $1,392 | $278 | $1,188 | Revenue Opportunity | 3.9% |
| 9 | P2 | 20.2 | `dark_mode` | feature_request | dashboard | 42 | -4.4 pp (`project_created`) | +4.7 pp | $1,044 | $104 | $1,536 | Revenue Opportunity | 4.3% |
| 10 | P2 | 17.4 | `slack_integration` | feature_request | integrations | 39 | -3.1 pp (`report_exported`) | +13.1 pp | $6,000 | $1,319 | $0 | Revenue Opportunity | 3.5% |
| 11 | P2 | 17.1 | `navigation_hard_to_find` | ux_confusion | dashboard | 46 | -15.1 pp (`project_created`) | +3.0 pp | $4,464 | $1,061 | $0 | ARR at Risk | 2.8% |
| 12 | P2 | 7.6 | `checkout_error` | bug | checkout | 24 | -9.4 pp (`payment_completed`) | +6.4 pp | $1,044 | $348 | $0 | ARR at Risk | 0.9% |

## Top priorities

- **#1 `double_charge`** (billing_friction, billing): 17 users affected, $2,928 active ARR exposed ($1,296 churn-weighted), retention -36.3 pp vs unaffected, $7,188 ARR already churned.
- **#2 `cant_cancel`** (billing_friction, billing): 16 users affected, $6,348 active ARR exposed ($3,809 churn-weighted), retention -15.1 pp vs unaffected, $5,100 ARR already churned.
- **#3 `sync_failure`** (bug, integrations): 35 users affected, $4,260 active ARR exposed ($1,843 churn-weighted), retention -14.1 pp vs unaffected, $2,580 ARR already churned.

## Method & assumptions

- **Affected** = users with at least one feedback item triaged to the tag; **unaffected** = all other users.
- **Funnel delta** = share reaching the tag's mapped funnel step (affected minus unaffected); see `AREA_STEP` in `src/taxonomy.py`. Billing tags have no funnel metric (n/a): they only occur for users who already paid.
- **30d retention** = any product event 30+ days after signup; users whose day-30 mark is after the last observed event are excluded (right-censoring). **ARR** = MRR x 12 on active subscriptions.
- **Churned ARR** (canceled subscriptions of affected users) counts in full in the priority score and share.
- **Churn-risk weights** (config, Product Owner assumption): high 0.60, medium 0.30, low 0.10 of exposed ARR.
- **Why revenue is weighted highest:** Revenue impact is weighted highest because the roadmap exists to protect and grow revenue: ARR at risk (churn-weighted active ARR plus ARR already lost) is the only component measured in dollars and is directly comparable across bugs, billing issues and feature requests.
- **Revenue Opportunity** is the same weighted ARR for feature requests (retention/expansion at stake); **ARR at Risk** for bugs, billing and UX.
- Correlational analysis on synthetic data: gaps show association, not proven causation. Small groups are noisy.
