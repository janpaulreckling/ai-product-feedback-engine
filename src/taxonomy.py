"""Product taxonomy: the single source of truth for categories, areas, issue tags, funnel steps.

Owned by the Product Owner. Generator, triage agent, evaluation and SQL all read from here.
"""
from __future__ import annotations

CATEGORIES = ["bug", "feature_request", "billing_friction", "ux_confusion"]
CHURN_RISKS = ["high", "medium", "low"]
PRODUCT_AREAS = [
    "onboarding", "auth", "dashboard", "reporting",
    "integrations", "collaboration", "checkout", "billing",
]
UNCLASSIFIED_TAG = "unclassified"

# Funnel: signup -> onboarding_completed -> project_created -> report_exported
#         -> invite_sent -> upgrade_started -> payment_completed
FUNNEL_STEPS = [
    "signup", "onboarding_completed", "project_created", "report_exported",
    "invite_sent", "upgrade_started", "payment_completed",
]
# Which funnel step an issue in a product area is expected to hurt. 'billing' is deliberately unmapped:
# billing issues only occur for users who already paid, so a payment-funnel delta would be tautological.
AREA_STEP = {
    "onboarding": "onboarding_completed",
    "auth": "project_created",
    "dashboard": "project_created",
    "reporting": "report_exported",
    "integrations": "report_exported",
    "collaboration": "invite_sent",
    "checkout": "payment_completed",
}

# tag -> (category, product_area, funnel_mult, disengage_boost, weight)
#   funnel_mult / disengage_boost drive the *synthetic* telemetry effect of having the issue.
TAGS = {
    "login_loop":            ("bug", "auth", 0.55, 0.22, 1.0),
    "export_crash":          ("bug", "reporting", 0.50, 0.18, 1.2),
    "sync_failure":          ("bug", "integrations", 0.60, 0.20, 1.0),
    "checkout_error":        ("bug", "checkout", 0.45, 0.15, 0.8),
    "double_charge":         ("billing_friction", "billing", 0.70, 0.25, 0.6),
    "cant_cancel":           ("billing_friction", "billing", 0.85, 0.30, 0.5),
    "invoice_missing":       ("billing_friction", "billing", 0.90, 0.06, 0.8),
    "onboarding_confusing":  ("ux_confusion", "onboarding", 0.70, 0.15, 1.3),
    "navigation_hard_to_find": ("ux_confusion", "dashboard", 0.85, 0.05, 1.1),
    "dark_mode":             ("feature_request", "dashboard", 0.95, 0.02, 1.4),
    "slack_integration":     ("feature_request", "integrations", 0.90, 0.05, 1.0),
    "bulk_edit":             ("feature_request", "collaboration", 0.88, 0.04, 1.0),
}
VALID_TAGS = list(TAGS) + [UNCLASSIFIED_TAG]


def tag_category(tag: str) -> str:
    return TAGS[tag][0] if tag in TAGS else "ux_confusion"


def tag_area(tag: str) -> str:
    return TAGS[tag][1] if tag in TAGS else "dashboard"
