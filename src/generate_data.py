"""Stage 1 - synthetic customer feedback + telemetry + gold-standard eval set.

Deterministic (seeded). Telemetry is generated *after* each user's hidden issue tags are drawn,
so users who hit an issue show a real funnel drop-off / lower retention. The triage agent never
sees these hidden tags; it has to recover them from the raw text.
"""
from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from src.taxonomy import AREA_STEP, TAGS

SNAPSHOT = date(2026, 6, 30)
ROOT = Path(__file__).resolve().parent.parent

# (text, true churn risk) per tag
TEMPLATES: Dict[str, List[tuple]] = {
    "login_loop": [
        ("I enter my password, the page reloads, and I'm back on the login screen. Stuck in a login loop for two days.", "medium"),
        ("Can't sign in at all. After the SSO redirect it sends me back to the login page again and again. This is blocking my whole team.", "high"),
        ("Login keeps bouncing me back to the sign-in screen on mobile. Annoying.", "medium"),
        ("Session expires immediately after I log in so I can't use the app. If this isn't fixed this week we're switching tools.", "high"),
    ],
    "export_crash": [
        ("The app crashes every time I export a report to PDF. Lost an hour of work.", "medium"),
        ("CSV export hangs at 90% and then throws an error. I need these numbers for my board meeting tomorrow, this is unacceptable and I'm ready to cancel.", "high"),
        ("Export to Excel gives me a blank file. Please fix the export bug.", "low"),
        ("Report export fails with 'Something went wrong' for any dataset over 10k rows.", "medium"),
        ("Exporting reports is broken since the last update. We're evaluating competitors because of it.", "high"),
    ],
    "sync_failure": [
        ("Salesforce sync stopped working three days ago, records are not syncing.", "medium"),
        ("Our integration keeps disconnecting and data isn't syncing to HubSpot. Sales is working with stale data and leadership is furious. Considering switching.", "high"),
        ("Sync with Google Sheets fails silently, no error, nothing updates.", "medium"),
        ("Webhook deliveries are failing intermittently, sync is unreliable.", "low"),
    ],
    "checkout_error": [
        ("Clicking 'Upgrade' shows a spinner forever and the payment never goes through. Tried three cards.", "high"),
        ("Checkout page throws a 500 error when I enter my card. I want to pay you but I can't!", "medium"),
        ("Payment form freezes after entering the card number, can't complete checkout.", "medium"),
        ("Can't complete my purchase, the checkout button does nothing. I'll go with a competitor if this continues.", "high"),
    ],
    "double_charge": [
        ("I was charged twice this month for the same subscription. Need a refund immediately.", "high"),
        ("Double charge on my card, two identical payments of $29. Please refund the duplicate.", "high"),
        ("Billing error: my card got charged twice. Annoyed but hoping support resolves it.", "medium"),
        ("Charged twice for the annual plan, this is the second time it happened.", "high"),
    ],
    "cant_cancel": [
        ("I can't find any way to cancel my subscription. There is no cancel button in settings.", "high"),
        ("Tried to cancel my plan three times, the cancel flow just errors out. Dispute with my bank is next.", "high"),
        ("Why do I need to email support just to cancel? Make cancelling self-serve.", "medium"),
        ("Unable to cancel subscription, the cancel link goes to a 404.", "high"),
    ],
    "invoice_missing": [
        ("I can't find my invoices anywhere, my accountant needs a VAT invoice for this quarter.", "medium"),
        ("Invoice PDF is missing the company name and VAT ID. Need a corrected invoice.", "low"),
        ("Where do I download receipts? The billing page only shows the amounts.", "low"),
        ("Never received an invoice for last month's payment, finance is asking.", "medium"),
    ],
    "onboarding_confusing": [
        ("I had no idea what to do after signing up. The setup wizard is confusing and I got lost.", "medium"),
        ("The onboarding checklist doesn't explain anything, I don't understand what a workspace is versus a project.", "medium"),
        ("Too many steps in the setup, I gave up halfway through the onboarding.", "medium"),
        ("The getting started tour is confusing. Not sure where to begin.", "low"),
    ],
    "navigation_hard_to_find": [
        ("I can't find where the settings are. The menu is so confusing, everything is buried.", "low"),
        ("The new dashboard layout moved everything around and I can't find anything. Please bring back the old navigation.", "medium"),
        ("It took me 10 minutes to find the filters. Not intuitive at all.", "low"),
        ("Hard to find the archive feature, the menu structure makes no sense.", "low"),
    ],
    "dark_mode": [
        ("Please add a dark mode, my eyes hurt working late at night.", "low"),
        ("Feature request: dark theme. Everyone on my team asks for it.", "low"),
        ("Would love a dark mode option!", "low"),
        ("Dark mode is the one thing missing for me, otherwise great product.", "low"),
    ],
    "slack_integration": [
        ("Please add a Slack integration so we get alerts in our channels.", "low"),
        ("Feature request: Slack notifications. Without it we keep missing updates, we may move to a tool that has it.", "medium"),
        ("Would be great to post reports to Slack automatically.", "low"),
        ("Any plans for a Slack integration? It's a must-have for our team.", "medium"),
    ],
    "bulk_edit": [
        ("I wish I could bulk edit multiple items at once instead of one by one.", "low"),
        ("Feature request: bulk actions for tasks, editing hundreds of rows manually is painful.", "medium"),
        ("Please add multi-select and bulk edit for team members and permissions.", "low"),
        ("We need bulk editing; doing it one at a time wastes hours each week.", "medium"),
    ],
}

# Vague phrasings with no obvious keywords: a keyword-based mock misses these, which keeps the
# eval honest (accuracy < 100%) and gives an LLM something to beat.
VAGUE: Dict[str, List[tuple]] = {
    "login_loop": [("Getting kicked out all the time, I have to keep starting over.", "medium")],
    "checkout_error": [("I tried to buy the pro plan but nothing happened.", "medium")],
    "sync_failure": [("My numbers are always out of date compared to our CRM.", "medium")],
    "bulk_edit": [("Doing this for each row one by one is killing me.", "low")],
    "export_crash": [("Getting my reports out of the tool just doesn't work anymore.", "medium")],
}

SOURCE_PREFIX = {
    "support_ticket": ["", "Hi team, ", "Hello support, "],
    "app_review": ["★☆☆☆☆ ", "★★☆☆☆ ", "★★★☆☆ "],
    "nps_verbatim": ["NPS 3/10: ", "NPS 5/10: ", "NPS 7/10: "],
    "churn_survey": ["Exit survey - main reason I'm leaving: "],
}

# Hand-written hard cases for the gold set: (text, category, area, tag, churn_risk)
HARD_CASES = [
    ("Export of my invoices to PDF crashes every time.", "bug", "reporting", "export_crash", "medium"),
    ("Thanks for the quick refund after you charged me twice, but I'm still wary of your billing.", "billing_friction", "billing", "double_charge", "medium"),
    ("Switching to a competitor is not on my list, I just really want a dark mode.", "feature_request", "dashboard", "dark_mode", "low"),
    ("Kicked out of my account every few minutes, I'm about to give up on this tool.", "bug", "auth", "login_loop", "high"),
    ("I keep getting charged and I can't find a way to stop it.", "billing_friction", "billing", "cant_cancel", "high"),
    ("Please add Slack alerts, the email notifications arrive far too late.", "feature_request", "integrations", "slack_integration", "low"),
]


def _weighted_tags(rng: random.Random) -> List[str]:
    names = list(TAGS)
    weights = [TAGS[t][4] for t in names]
    r = rng.random()
    n = 0 if r < 0.40 else (1 if r < 0.90 else 2)
    picked: List[str] = []
    while len(picked) < n:
        t = rng.choices(names, weights)[0]
        if t not in picked:
            picked.append(t)
    return picked


def _feedback_text(rng: random.Random, tag: str, source: str):
    pool = TEMPLATES[tag] + (VAGUE.get(tag, []) if rng.random() < 0.35 else [])
    text, risk = rng.choice(pool)
    text = rng.choice(SOURCE_PREFIX[source]) + text
    if source == "churn_survey":
        risk = "high"
    return text, risk


def generate(out_dir: Path = ROOT / "data", seed: int = 42, n_users: int = 600) -> Dict[str, int]:
    rng = random.Random(seed)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    users, events, subs, feedback = [], [], [], []
    truth: List[dict] = []
    # (probability of reaching step, earliest day, latest day, parent step)
    chain = [
        ("onboarding_completed", 0.88, 0, 2, "signup"),
        ("project_created", 0.82, 1, 5, "onboarding_completed"),
        ("report_exported", 0.62, 3, 12, "project_created"),
        ("invite_sent", 0.48, 3, 15, "project_created"),
        ("upgrade_started", 0.38, 7, 25, "project_created"),
        ("payment_completed", 0.62, 8, 28, "upgrade_started"),
    ]

    for i in range(1, n_users + 1):
        uid = f"u{i:04d}"
        signup = date(2026, 1, 1) + timedelta(days=rng.randrange(0, 90))
        tags = _weighted_tags(rng)
        users.append({
            "user_id": uid, "signup_date": signup.isoformat(),
            "country": rng.choice(["US", "US", "US", "DE", "UK", "CA", "IN", "BR"]),
            "acquisition_channel": rng.choice(["organic", "paid_search", "referral", "outbound"]),
            "company_size": rng.choice(["1-10", "11-50", "51-200", "201+"]),
        })

        step_mult = {s: 1.0 for s, *_ in chain}
        for t in tags:
            step = AREA_STEP.get(TAGS[t][1])
            if step in step_mult:
                step_mult[step] *= TAGS[t][2]
        p_disengage = min(0.85, 0.28 + sum(TAGS[t][3] for t in tags))
        churn_day: Optional[int] = rng.randint(5, 29) if rng.random() < p_disengage else None

        def alive(day: int) -> bool:
            return churn_day is None or day <= churn_day

        reached = {"signup": 0}
        events.append((uid, "signup", signup.isoformat() + " 09:00:00"))
        for step, p, lo, hi, parent in chain:
            if parent not in reached:
                continue
            if rng.random() < p * step_mult[step]:
                day = max(rng.randint(lo, hi), reached[parent])
                if alive(day):
                    reached[step] = day
                    events.append((uid, step, f"{(signup + timedelta(days=day)).isoformat()} {rng.randint(8, 20):02d}:{rng.randint(0, 59):02d}:00"))
        # Billing issues (double charge, can't cancel, invoice) can only happen to users who actually pay.
        billing_tags = [t for t in tags if TAGS[t][1] == "billing"]
        if billing_tags and "payment_completed" not in reached:
            day = rng.randint(8, 20)
            if alive(day):
                for step in ("upgrade_started", "payment_completed"):
                    if step not in reached:
                        reached[step] = day
                        events.append((uid, step, f"{(signup + timedelta(days=day)).isoformat()} {rng.randint(8, 20):02d}:{rng.randint(0, 59):02d}:00"))
            else:
                tags = [t for t in tags if t not in billing_tags]
        for day in range(1, 90):
            if alive(day) and rng.random() < 0.22:
                events.append((uid, "session_start", f"{(signup + timedelta(days=day)).isoformat()} {rng.randint(8, 20):02d}:{rng.randint(0, 59):02d}:00"))

        if "payment_completed" in reached:
            plan = rng.choices(["pro", "team"], [0.7, 0.3])[0]
            start = signup + timedelta(days=reached["payment_completed"])
            canceled = churn_day is not None and rng.random() < 0.85
            subs.append({
                "subscription_id": f"s{i:04d}", "user_id": uid, "plan": plan,
                "mrr_usd": 29 if plan == "pro" else 99, "start_date": start.isoformat(),
                "end_date": (signup + timedelta(days=churn_day)).isoformat() if canceled else "",
                "status": "canceled" if canceled else "active",
            })
        else:
            subs.append({
                "subscription_id": f"s{i:04d}", "user_id": uid, "plan": "free", "mrr_usd": 0,
                "start_date": signup.isoformat(), "end_date": "", "status": "active",
            })
        is_canceled = subs[-1]["status"] == "canceled"

        for t in tags:
            source = rng.choices(["support_ticket", "app_review", "nps_verbatim"], [0.45, 0.30, 0.25])[0]
            text, risk = _feedback_text(rng, t, source)
            created = signup + timedelta(days=min(rng.randint(3, 25), churn_day or 25))
            truth.append({"user_id": uid, "source": source, "created_at": created.isoformat(),
                          "text": text, "tag": t, "risk": risk})
        if is_canceled and tags and rng.random() < 0.65:
            t = rng.choice(tags)
            text, risk = _feedback_text(rng, t, "churn_survey")
            end = date.fromisoformat(subs[-1]["end_date"])
            truth.append({"user_id": uid, "source": "churn_survey", "created_at": end.isoformat(),
                          "text": text, "tag": t, "risk": risk})

    rng.shuffle(truth)
    for n, row in enumerate(sorted(truth, key=lambda r: r["created_at"]), start=1):
        row["feedback_id"] = f"f{n:05d}"
    truth.sort(key=lambda r: r["feedback_id"])
    for r in truth:
        feedback.append({k: r[k] for k in ("feedback_id", "user_id", "source", "created_at", "text")})

    _write_csv(out_dir / "users.csv", users)
    _write_csv(out_dir / "subscriptions.csv", subs)
    with open(out_dir / "product_events.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["user_id", "event_name", "event_ts"])
        w.writerows(events)
    _write_jsonl(out_dir / "feedback_raw.jsonl", feedback)
    gold = _build_gold(rng, truth, [u["user_id"] for u in users])
    _write_jsonl(out_dir / "gold_standard_eval.jsonl", gold)
    return {"users": len(users), "events": len(events), "subscriptions": len(subs),
            "feedback": len(feedback), "gold": len(gold)}


def _build_gold(rng: random.Random, truth: List[dict], user_ids: List[str]) -> List[dict]:
    """34 stratified rows sampled from the feedback corpus + 6 hand-written hard cases = 40."""
    by_tag: Dict[str, List[dict]] = {t: [] for t in TAGS}
    for r in truth:
        by_tag[r["tag"]].append(r)
    for rows in by_tag.values():
        rng.shuffle(rows)
    gold, seen = [], set()
    tags = list(TAGS)
    while len(gold) < 34:
        for t in tags:
            if len(gold) >= 34:
                break
            while by_tag[t] and by_tag[t][-1]["text"] in seen:
                by_tag[t].pop()
            if by_tag[t]:
                r = by_tag[t].pop()
                seen.add(r["text"])
                gold.append({"text": r["text"], "user_id": r["user_id"], "source": r["source"],
                             "category": TAGS[t][0], "product_area": TAGS[t][1],
                             "normalized_issue_tag": t, "churn_risk": r["risk"]})
    for text, cat, area, tag, risk in HARD_CASES:
        gold.append({"text": text, "user_id": rng.choice(user_ids), "source": "support_ticket",
                     "category": cat, "product_area": area, "normalized_issue_tag": tag, "churn_risk": risk})
    rng.shuffle(gold)
    return [{"feedback_id": f"g{n:03d}", **g} for n, g in enumerate(gold, start=1)]


def _write_csv(path: Path, rows: List[dict]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _write_jsonl(path: Path, rows: List[dict]) -> None:
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    print(generate())
