"""Pydantic schemas for structured LLM extraction."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from src.taxonomy import VALID_TAGS

Category = Literal["bug", "feature_request", "billing_friction", "ux_confusion"]
ChurnRisk = Literal["high", "medium", "low"]
ProductArea = Literal[
    "onboarding", "auth", "dashboard", "reporting",
    "integrations", "collaboration", "checkout", "billing",
]


class Extraction(BaseModel):
    """What the LLM must return for one feedback item."""
    category: Category
    product_area: ProductArea
    sentiment_score: float = Field(ge=-1.0, le=1.0)
    churn_risk: ChurnRisk
    normalized_issue_tag: str

    @field_validator("normalized_issue_tag")
    @classmethod
    def _known_tag(cls, v: str) -> str:
        if v not in VALID_TAGS:
            raise ValueError(f"unknown issue tag {v!r}; expected one of {VALID_TAGS}")
        return v


class TriageResult(Extraction):
    """Extraction plus run metadata, one per feedback item."""
    feedback_id: str
    user_id: str
    source: str
    text: str
    latency_ms: float = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    error: Optional[str] = None  # set when the LLM call failed and the item fell back to 'unclassified'
