"""Stage 3 - deterministic evaluation of the triage pipeline against the gold-standard set."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from src.taxonomy import CATEGORIES
from src.triage_agent import DEFAULT_MODEL, get_backend, read_jsonl, triage_items

ROOT = Path(__file__).resolve().parent.parent

from src.config import load_config

# Pricing and quality gates live in config/scoring_config.json (loaded per run; see load_config).
_CFG = load_config()
PRICE_IN_PER_MTOK = _CFG["llm_pricing"]["input_per_mtok"]
PRICE_OUT_PER_MTOK = _CFG["llm_pricing"]["output_per_mtok"]
THRESHOLDS = {k: _CFG["quality_gates"][k] for k in ("category_accuracy", "high_risk_precision", "high_risk_recall")}


def safe_div(num: float, den: float) -> float:
    """Zero-division protection: 0.0 when there is nothing to divide by."""
    return num / den if den else 0.0


def accuracy(gold: Sequence[str], pred: Sequence[str]) -> float:
    return safe_div(sum(g == p for g, p in zip(gold, pred)), len(gold))


def precision_recall_f1(gold: Sequence[str], pred: Sequence[str], positive: str = "high") -> Dict[str, float]:
    tp = sum(g == positive and p == positive for g, p in zip(gold, pred))
    fp = sum(g != positive and p == positive for g, p in zip(gold, pred))
    fn = sum(g == positive and p != positive for g, p in zip(gold, pred))
    prec, rec = safe_div(tp, tp + fp), safe_div(tp, tp + fn)
    return {"precision": prec, "recall": rec, "f1": safe_div(2 * prec * rec, prec + rec),
            "tp": tp, "fp": fp, "fn": fn}


def percentile(values: List[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def estimate_cost(input_tokens: int, output_tokens: int, pricing: Optional[Dict] = None) -> float:
    p_in = pricing["input_per_mtok"] if pricing else PRICE_IN_PER_MTOK
    p_out = pricing["output_per_mtok"] if pricing else PRICE_OUT_PER_MTOK
    return input_tokens / 1e6 * p_in + output_tokens / 1e6 * p_out


def compute_metrics(gold: List[dict], results, pricing: Optional[Dict] = None) -> Dict[str, object]:
    assert len(gold) == len(results), f"gold ({len(gold)}) and results ({len(results)}) differ in length"
    g = lambda k: [row[k] for row in gold]  # noqa: E731
    p = lambda k: [getattr(r, k) for r in results]  # noqa: E731
    hr = precision_recall_f1(g("churn_risk"), p("churn_risk"))
    lat = [r.latency_ms for r in results]
    tin, tout = sum(r.input_tokens for r in results), sum(r.output_tokens for r in results)
    confusion = {a: {b: 0 for b in CATEGORIES} for a in CATEGORIES}
    for gc, pc in zip(g("category"), p("category")):
        confusion[gc][pc] += 1
    return {
        "n": len(gold),
        "category_accuracy": accuracy(g("category"), p("category")),
        "product_area_accuracy": accuracy(g("product_area"), p("product_area")),
        "issue_tag_accuracy": accuracy(g("normalized_issue_tag"), p("normalized_issue_tag")),
        "churn_risk_accuracy": accuracy(g("churn_risk"), p("churn_risk")),
        "high_risk_precision": hr["precision"], "high_risk_recall": hr["recall"], "high_risk_f1": hr["f1"],
        "high_risk_counts": hr,
        "latency_avg_ms": safe_div(sum(lat), len(lat)), "latency_p95_ms": percentile(lat, 0.95),
        "input_tokens": tin, "output_tokens": tout,
        "est_cost_usd": estimate_cost(tin, tout, pricing),
        "est_cost_per_1k_items_usd": safe_div(estimate_cost(tin, tout, pricing), len(gold)) * 1000,
        "confusion": confusion,
    }


def failed_gates(m: Dict[str, object], gates: Optional[Dict[str, float]] = None) -> List[str]:
    return [k for k, t in (gates or THRESHOLDS).items() if k in THRESHOLDS and m[k] < t]


def render_scorecard(m: Dict[str, object], backend_name: str, errors: List[dict], config: Optional[Dict] = None) -> str:
    cfg = config or load_config()
    gates, pricing = cfg["quality_gates"], cfg["llm_pricing"]
    pct = lambda x: f"{x * 100:.1f}%"  # noqa: E731
    gate = lambda k, v: "PASS" if v >= gates[k] else "FAIL"  # noqa: E731
    hc = m["high_risk_counts"]
    lines = [
        "# LLM Triage Evaluation Scorecard", "",
        f"- Backend: `{backend_name}`" + (" (deterministic offline mock; latency is simulated)" if backend_name == "mock" else ""),
        f"- Gold-standard items: **{m['n']}** (`data/gold_standard_eval.jsonl`)",
        *(["- **Honest baseline:** these are deterministic keyword-rule results. No live LLM has been measured yet; "
           "run `python main.py --live` with `ANTHROPIC_API_KEY` set to add real numbers."] if backend_name == "mock" else []), "",
        "## Quality", "",
        "| Metric | Value | Threshold | Gate |", "|---|---|---|---|",
        f"| Category accuracy | {pct(m['category_accuracy'])} | >= {pct(gates['category_accuracy'])} | {gate('category_accuracy', m['category_accuracy'])} |",
        f"| High churn-risk precision | {pct(m['high_risk_precision'])} | >= {pct(gates['high_risk_precision'])} | {gate('high_risk_precision', m['high_risk_precision'])} |",
        f"| High churn-risk recall | {pct(m['high_risk_recall'])} | >= {pct(gates['high_risk_recall'])} | {gate('high_risk_recall', m['high_risk_recall'])} |",
        f"| High churn-risk F1 | {pct(m['high_risk_f1'])} | - | - |",
        f"| Product-area accuracy | {pct(m['product_area_accuracy'])} | - | - |",
        f"| Issue-tag accuracy | {pct(m['issue_tag_accuracy'])} | - | - |",
        f"| Churn-risk accuracy (3-class) | {pct(m['churn_risk_accuracy'])} | - | - |", "",
        f"High-risk confusion: TP={hc['tp']}, FP={hc['fp']}, FN={hc['fn']}", "",
        "## Latency & Cost", "",
        "| Metric | Value |", "|---|---|",
        f"| Avg latency | {m['latency_avg_ms']:.0f} ms |",
        f"| P95 latency | {m['latency_p95_ms']:.0f} ms |",
        f"| Tokens (in / out) | {m['input_tokens']:,} / {m['output_tokens']:,} |",
        f"| Estimated cost (this run) | ${m['est_cost_usd']:.4f} |",
        f"| Estimated cost per 1,000 items | ${m['est_cost_per_1k_items_usd']:.2f} |", "",
        f"_Cost uses assumed prices of ${pricing['input_per_mtok']:.2f} / ${pricing['output_per_mtok']:.2f} per 1M input/output tokens (`config/scoring_config.json`); "
        "the mock backend spends $0 in reality and estimates tokens as chars/4._", "",
        "## Category confusion matrix (rows = gold, cols = predicted)", "",
        "| gold \\ pred | " + " | ".join(CATEGORIES) + " |", "|---|" + "---|" * len(CATEGORIES),
    ]
    for gc, row in m["confusion"].items():
        lines.append(f"| {gc} | " + " | ".join(str(row[c]) for c in CATEGORIES) + " |")
    lines += ["", "## Misclassified items (category or churn risk)", ""]
    if not errors:
        lines.append("None.")
    else:
        lines += ["| ID | Gold (cat / risk) | Pred (cat / risk) | Text |", "|---|---|---|---|"]
        for e in errors:
            lines.append(f"| {e['id']} | {e['gold']} | {e['pred']} | {e['text'][:90]} |")
    return "\n".join(lines) + "\n"


def run(data_dir: Path = ROOT / "data", report_dir: Path = ROOT / "reports",
        mock: bool = True, model: str = DEFAULT_MODEL, config: Optional[Dict] = None) -> Dict[str, object]:
    cfg = config or load_config()
    gold = read_jsonl(Path(data_dir) / "gold_standard_eval.jsonl")
    backend = get_backend(mock, model)
    results = triage_items(gold, backend)
    m = compute_metrics(gold, results, cfg["llm_pricing"])
    errors = [
        {"id": g["feedback_id"], "gold": f"{g['category']} / {g['churn_risk']}",
         "pred": f"{r.category} / {r.churn_risk}", "text": g["text"]}
        for g, r in zip(gold, results)
        if g["category"] != r.category or g["churn_risk"] != r.churn_risk
    ]
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "eval_scorecard.md").write_text(render_scorecard(m, backend.name, errors, cfg))
    return m


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    a = ap.parse_args()
    res = run(mock=a.mock, model=a.model)
    print({k: round(v, 3) for k, v in res.items() if isinstance(v, float)})
    bad = failed_gates(res)
    if bad:
        print(f"FAIL: quality gates not met: {', '.join(bad)}")
        raise SystemExit(1)
    print("PASS: all quality gates met")
