"""Loads and validates config/scoring_config.json (priority weights, churn weights, LLM pricing, quality gates)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config" / "scoring_config.json"


def load_config(path: Optional[Path] = None) -> Dict[str, Any]:
    cfg = json.loads(Path(path or DEFAULT_CONFIG_PATH).read_text())
    pw = cfg["priority_weights"]
    for k in ("arr_at_risk", "retention_delta", "feedback_volume"):
        if not isinstance(pw[k], (int, float)) or pw[k] < 0:
            raise ValueError(f"priority_weights.{k} must be a non-negative number")
    if sum(pw[k] for k in ("arr_at_risk", "retention_delta", "feedback_volume")) <= 0:
        raise ValueError("priority weights must not all be zero")
    for k in ("high", "medium", "low"):
        if not 0 <= cfg["churn_risk_weights"][k] <= 1:
            raise ValueError(f"churn_risk_weights.{k} must be within 0..1")
    for k in ("input_per_mtok", "output_per_mtok"):
        if cfg["llm_pricing"][k] < 0:
            raise ValueError(f"llm_pricing.{k} must be >= 0")
    return cfg
