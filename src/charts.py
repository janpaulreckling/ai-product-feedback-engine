"""Executive PNG charts (muted slate palette, single accent) rendered from the roadmap matrix."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SLATE_900, SLATE_600, SLATE_400, SLATE_200, BG = "#0F172A", "#475569", "#94A3B8", "#CBD5E1", "#FFFFFF"
ACCENT = "#2563EB"


def _label(tag: str) -> str:
    return tag.replace("_", " ").replace("cant ", "can't ")


def _style(ax) -> None:
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(SLATE_200)
    ax.tick_params(colors=SLATE_600, length=0)
    ax.set_axisbelow(True)


def arr_at_risk_chart(rows: List[Dict], path: Path) -> Path:
    data = sorted(rows, key=lambda r: r["arr_impact_usd"])
    labels = [_label(r["issue_tag"]) + (" (request)" if r["category"] == "feature_request" else "") for r in data]
    at_risk = [r["weighted_arr_usd"] for r in data]
    churned = [r["churned_arr_usd"] for r in data]
    fig, ax = plt.subplots(figsize=(9, 6.2), dpi=160, facecolor=BG)
    ax.barh(labels, at_risk, color=ACCENT, height=0.62, label="Active ARR at risk (churn-weighted)")
    ax.barh(labels, churned, left=at_risk, color=SLATE_200, height=0.62, label="ARR already churned")
    for i, r in enumerate(data):
        ax.text(r["arr_impact_usd"] + max(x["arr_impact_usd"] for x in data) * 0.012, i,
                f"${r['arr_impact_usd']:,.0f}", va="center", fontsize=9, color=SLATE_900)
    ax.set_xlim(0, max(r["arr_impact_usd"] for r in data) * 1.15 or 1)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax.grid(axis="x", color="#E2E8F0", linewidth=0.8)
    _style(ax)
    ax.legend(frameon=False, fontsize=9, labelcolor=SLATE_600, loc="lower right")
    top = data[-1]
    fig.suptitle(f"{_label(top['issue_tag']).capitalize()} puts the most ARR in play, ${top['arr_impact_usd']:,.0f}",
                 x=0.02, ha="left", fontsize=14, fontweight="bold", color=SLATE_900)
    ax.set_title("ARR at risk by product issue and feature request (annualized, USD)", loc="left",
                 fontsize=10, color=SLATE_600, pad=8)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=BG)
    plt.close(fig)
    return Path(path)


def retention_delta_chart(rows: List[Dict], path: Path) -> Path:
    data = [r for r in rows if r["retention_affected"] is not None and r["retention_unaffected"] is not None]
    data = sorted(data, key=lambda r: r["retention_delta"])  # worst (most negative) first, drawn at the top
    labels = [_label(r["issue_tag"]) for r in data]
    fig, ax = plt.subplots(figsize=(9, 6.2), dpi=160, facecolor=BG)
    ys = range(len(data))
    for y, r in zip(ys, data):
        ax.plot([r["retention_affected"] * 100, r["retention_unaffected"] * 100], [y, y], color=SLATE_200, linewidth=3, zorder=1)
    ax.scatter([r["retention_unaffected"] * 100 for r in data], list(ys), color=SLATE_400, s=70, zorder=2, label="Unaffected users")
    ax.scatter([r["retention_affected"] * 100 for r in data], list(ys), color=ACCENT, s=70, zorder=3, label="Affected users")
    for y, r in zip(ys, data):
        ax.text(max(r["retention_affected"], r["retention_unaffected"]) * 100 + 1.5, y,
                f"{r['retention_delta'] * 100:+.1f} pp", va="center", fontsize=9, color=SLATE_900)
    ax.set_yticks(list(ys))
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="x", color="#E2E8F0", linewidth=0.8)
    _style(ax)
    ax.legend(frameon=False, fontsize=9, labelcolor=SLATE_600, loc="lower left")
    worst = data[0]
    fig.suptitle(f"Users hit by {_label(worst['issue_tag'])} retain {abs(worst['retention_delta']) * 100:.0f} pp less"
                 if worst["retention_delta"] < 0 else "No issue shows a retention drop in this cohort",
                 x=0.02, ha="left", fontsize=14, fontweight="bold", color=SLATE_900)
    ax.set_title("30-day retention: affected vs. unaffected users, sorted by gap", loc="left",
                 fontsize=10, color=SLATE_600, pad=8)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=BG)
    plt.close(fig)
    return Path(path)


def render_charts(rows: List[Dict], out_dir: Path) -> Dict[str, Path]:
    out_dir = Path(out_dir)
    return {
        "arr": arr_at_risk_chart(rows, out_dir / "arr_at_risk_by_issue.png"),
        "retention": retention_delta_chart(rows, out_dir / "retention_delta_by_issue.png"),
    }
