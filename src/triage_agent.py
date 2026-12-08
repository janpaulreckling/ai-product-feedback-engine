"""Stage 2 - AI triage & structured extraction.

Two interchangeable backends behind one interface:
  * MockBackend      - deterministic keyword/lexicon rules, zero cost, runs offline (`--mock`).
  * AnthropicBackend - live LLM call; output is validated against the same Pydantic schema.
High churn-risk bugs and billing issues are routed to output/urgent_escalations.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.schemas import Extraction, TriageResult
from src.taxonomy import TAGS, UNCLASSIFIED_TAG, VALID_TAGS, tag_area, tag_category

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "claude-haiku-5-5"

SYSTEM_PROMPT = (
    "You triage customer feedback for a B2B SaaS product. Return ONLY a JSON object with keys: "
    "category (bug|feature_request|billing_friction|ux_confusion), "
    "product_area (onboarding|auth|dashboard|reporting|integrations|collaboration|checkout|billing), "
    "sentiment_score (float -1..1), churn_risk (high|medium|low), "
    f"normalized_issue_tag (one of: {', '.join(VALID_TAGS)}). "
    "churn_risk is high when the customer threatens to cancel, switch, dispute, or is blocked from core work."
)

# Ordered: first match wins, so specific billing phrases precede generic ones.
TAG_RULES: List[Tuple[str, str]] = [
    ("double_charge", r"charged (me )?twice|double charge|duplicate (charge|payment)|twice for"),
    ("cant_cancel", r"(can'?t|cannot|unable to|tried to)\W+(\w+\W+){0,4}cancel|just to cancel|no cancel|cancel (flow|link)|cancelling self"),
    ("invoice_missing", r"invoice|receipt"),
    ("checkout_error", r"checkout|upgrade|payment (never|form)|purchase"),
    ("login_loop", r"login|log in|sign.?in\b|\bsso\b|session expires|password"),
    ("export_crash", r"export"),
    ("sync_failure", r"\bsync|webhook|keeps disconnecting"),
    ("dark_mode", r"dark (mode|theme)"),
    ("slack_integration", r"slack"),
    ("bulk_edit", r"bulk|multi-select"),
    ("onboarding_confusing", r"onboarding|setup|getting started|after signing up"),
    ("navigation_hard_to_find", r"navigation|menu|can'?t find|hard to find|find the"),
]
HIGH_CUES = r"cancel(?!ling self)|second time|switch|competitor|refund|leaving|dispute|unacceptable|furious|blocking|evaluating|ready to|move to a tool"
MEDIUM_CUES = r"frustrat|annoy|again|still|lost|stuck|broken|fails|crash|can'?t|wary|unreliable|must-have|wastes|painful"
NEGATIVE = r"crash|broken|fail|can'?t|cannot|unable|stuck|lost|confus|annoy|furious|unacceptable|error|freez|hang|missing|painful|wary|hurt|forever|killing"
POSITIVE = r"love|great|thanks|would be great|please add"


def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))


class MockBackend:
    """Deterministic offline classifier. Latency is simulated from a text hash so runs repeat exactly."""
    name = "mock"

    def classify(self, text: str) -> Tuple[Extraction, float, int, int]:
        low = text.lower()
        tag = next((t for t, rx in TAG_RULES if re.search(rx, low)), UNCLASSIFIED_TAG)
        if re.search(HIGH_CUES, low):
            risk = "high"
        elif re.search(MEDIUM_CUES, low):
            risk = "medium"
        else:
            risk = "low"
        neg = len(re.findall(NEGATIVE, low))
        pos = len(re.findall(POSITIVE, low))
        score = max(-1.0, min(1.0, round(0.1 + 0.25 * pos - 0.3 * neg, 2)))
        ext = Extraction(category=tag_category(tag), product_area=tag_area(tag),
                         sentiment_score=score, churn_risk=risk, normalized_issue_tag=tag)
        jitter = int(hashlib.md5(text.encode()).hexdigest(), 16) % 40
        latency = 180.0 + 0.6 * len(text) + jitter
        return ext, latency, estimate_tokens(SYSTEM_PROMPT + text), 60


class AnthropicBackend:
    """Live backend. Requires ANTHROPIC_API_KEY; invalid JSON / schema violations get one retry."""

    def __init__(self, model: str = DEFAULT_MODEL):
        import anthropic  # imported lazily so --mock needs no SDK or key
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY is not set (use --mock for the offline pipeline).")
        self.client = anthropic.Anthropic(timeout=30, max_retries=3)
        self.model = model
        self.name = model

    def classify(self, text: str) -> Tuple[Extraction, float, int, int]:
        last_err: Optional[Exception] = None
        for _ in range(2):
            t0 = time.perf_counter()
            resp = self.client.messages.create(
                model=self.model, max_tokens=200, system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": text}],
            )
            latency = (time.perf_counter() - t0) * 1000
            raw = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            try:
                m = re.search(r"\{.*\}", raw, re.S)
                ext = Extraction.model_validate(json.loads(m.group(0) if m else raw))
                return ext, latency, resp.usage.input_tokens, resp.usage.output_tokens
            except Exception as e:  # noqa: BLE001 - retry on any parse/validation failure
                last_err = e
        raise ValueError(f"LLM output failed schema validation twice: {last_err}")


def get_backend(mock: bool, model: str = DEFAULT_MODEL):
    return MockBackend() if mock else AnthropicBackend(model)


def fallback_extraction() -> Extraction:
    """Used when an item cannot be classified (API error / invalid output). 'medium' keeps it visible to review."""
    return Extraction(category="ux_confusion", product_area="dashboard", sentiment_score=0.0,
                      churn_risk="medium", normalized_issue_tag=UNCLASSIFIED_TAG)


def triage_items(items: List[dict], backend, on_result=None) -> List[TriageResult]:
    """Classify items one by one. A failing item falls back to 'unclassified' with `error` set; the run continues.
    `on_result` is called after every item so callers can persist progress incrementally."""
    out = []
    for it in items:
        err: Optional[str] = None
        try:
            ext, latency, tin, tout = backend.classify(it["text"])
        except Exception as e:  # noqa: BLE001 - isolate per-item failures
            ext, latency, tin, tout, err = fallback_extraction(), 0.0, 0, 0, f"{type(e).__name__}: {e}"[:300]
        r = TriageResult(
            feedback_id=it["feedback_id"], user_id=it["user_id"], source=it.get("source", ""),
            text=it["text"], latency_ms=latency, input_tokens=tin, output_tokens=tout, error=err,
            **ext.model_dump(),
        )
        out.append(r)
        if on_result:
            on_result(r)
    return out


def is_urgent(r: TriageResult) -> bool:
    return r.churn_risk == "high" and r.category in ("bug", "billing_friction")


def build_escalations(results: List[TriageResult]) -> List[dict]:
    return [
        {"feedback_id": r.feedback_id, "user_id": r.user_id, "category": r.category,
         "product_area": r.product_area, "issue_tag": r.normalized_issue_tag,
         "sentiment_score": r.sentiment_score, "source": r.source, "text": r.text,
         "reason": f"high churn risk + {r.category}"}
        for r in results if is_urgent(r)
    ]


def read_jsonl(path: Path) -> List[dict]:
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def run(data_dir: Path = ROOT / "data", out_dir: Path = ROOT / "output",
        mock: bool = True, model: str = DEFAULT_MODEL, limit: Optional[int] = None) -> Dict[str, int]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    items = read_jsonl(Path(data_dir) / "feedback_raw.jsonl")[:limit]
    # Results are appended line by line, so an interruption keeps everything classified so far.
    with open(out_dir / "triage_results.jsonl", "w") as f:
        def save(r: TriageResult) -> None:
            f.write(r.model_dump_json() + "\n")
            f.flush()
        results = triage_items(items, get_backend(mock, model), on_result=save)
    errors = [{"feedback_id": r.feedback_id, "error": r.error} for r in results if r.error]
    with open(out_dir / "triage_errors.json", "w") as f:
        json.dump(errors, f, indent=2)
    esc = build_escalations(results)
    with open(out_dir / "urgent_escalations.json", "w") as f:
        json.dump(esc, f, indent=2, ensure_ascii=False)
    return {"triaged": len(results), "escalated": len(esc), "errors": len(errors)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mock", action="store_true", help="offline deterministic mode (no API calls)")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    print(run(mock=a.mock, model=a.model, limit=a.limit))
