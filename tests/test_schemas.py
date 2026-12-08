import pytest
from pydantic import ValidationError

from src.schemas import Extraction
from src.taxonomy import TAGS


def valid(**kw):
    base = dict(category="bug", product_area="auth", sentiment_score=-0.5,
                churn_risk="high", normalized_issue_tag="login_loop")
    base.update(kw)
    return base


def test_valid_extraction():
    assert Extraction(**valid()).churn_risk == "high"


@pytest.mark.parametrize("bad", [
    {"category": "complaint"}, {"churn_risk": "critical"}, {"product_area": "mobile"},
    {"sentiment_score": 1.5}, {"sentiment_score": -1.01}, {"normalized_issue_tag": "made_up"},
])
def test_invalid_extraction_rejected(bad):
    with pytest.raises(ValidationError):
        Extraction(**valid(**bad))


def test_taxonomy_is_consistent():
    for tag, (cat, area, *_rest) in TAGS.items():
        Extraction(category=cat, product_area=area, sentiment_score=0, churn_risk="low", normalized_issue_tag=tag)
