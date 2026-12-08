# LLM Triage Evaluation Scorecard

- Backend: `mock` (deterministic offline mock; latency is simulated)
- Gold-standard items: **40** (`data/gold_standard_eval.jsonl`)
- **Honest baseline:** these are deterministic keyword-rule results. No live LLM has been measured yet; run `python main.py --live` with `ANTHROPIC_API_KEY` set to add real numbers.

## Quality

| Metric | Value | Threshold | Gate |
|---|---|---|---|
| Category accuracy | 90.0% | >= 85.0% | PASS |
| High churn-risk precision | 72.7% | >= 75.0% | FAIL |
| High churn-risk recall | 80.0% | >= 80.0% | PASS |
| High churn-risk F1 | 76.2% | - | - |
| Product-area accuracy | 90.0% | - | - |
| Issue-tag accuracy | 90.0% | - | - |
| Churn-risk accuracy (3-class) | 70.0% | - | - |

High-risk confusion: TP=8, FP=3, FN=2

## Latency & Cost

| Metric | Value |
|---|---|
| Avg latency | 248 ms |
| P95 latency | 281 ms |
| Tokens (in / out) | 7,338 / 2,400 |
| Estimated cost (this run) | $0.0193 |
| Estimated cost per 1,000 items | $0.48 |

_Cost uses assumed prices of $1.00 / $5.00 per 1M input/output tokens (`config/scoring_config.json`); the mock backend spends $0 in reality and estimates tokens as chars/4._

## Category confusion matrix (rows = gold, cols = predicted)

| gold \ pred | bug | feature_request | billing_friction | ux_confusion |
|---|---|---|---|---|
| bug | 11 | 0 | 1 | 2 |
| feature_request | 0 | 9 | 0 | 0 |
| billing_friction | 0 | 0 | 10 | 1 |
| ux_confusion | 0 | 0 | 0 | 6 |

## Misclassified items (category or churn risk)

| ID | Gold (cat / risk) | Pred (cat / risk) | Text |
|---|---|---|---|
| g002 | bug / low | bug / medium | NPS 7/10: Webhook deliveries are failing intermittently, sync is unreliable. |
| g003 | ux_confusion / medium | ux_confusion / low | NPS 3/10: Too many steps in the setup, I gave up halfway through the onboarding. |
| g006 | ux_confusion / low | ux_confusion / medium | ★★★☆☆ I can't find where the settings are. The menu is so confusing, everything is buried. |
| g007 | bug / high | ux_confusion / low | Kicked out of my account every few minutes, I'm about to give up on this tool. |
| g015 | ux_confusion / medium | ux_confusion / low | Hi team, The onboarding checklist doesn't explain anything, I don't understand what a work |
| g017 | feature_request / low | feature_request / high | Switching to a competitor is not on my list, I just really want a dark mode. |
| g020 | ux_confusion / low | ux_confusion / medium | I can't find where the settings are. The menu is so confusing, everything is buried. |
| g025 | billing_friction / medium | billing_friction / high | Hello support, Why do I need to email support just to cancel? Make cancelling self-serve. |
| g026 | bug / medium | ux_confusion / low | NPS 5/10: Getting kicked out all the time, I have to keep starting over. |
| g028 | bug / low | bug / medium | Hi team, Webhook deliveries are failing intermittently, sync is unreliable. |
| g030 | billing_friction / medium | billing_friction / high | Thanks for the quick refund after you charged me twice, but I'm still wary of your billing |
| g033 | billing_friction / high | ux_confusion / medium | I keep getting charged and I can't find a way to stop it. |
| g036 | bug / medium | billing_friction / medium | Export of my invoices to PDF crashes every time. |
