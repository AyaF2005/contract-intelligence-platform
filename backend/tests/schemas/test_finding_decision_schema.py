import pytest
from pydantic import ValidationError

from app.documents.enums import DecisionType
from app.schemas.risk_findings import (
    FindingDecisionRequest,
)


def test_accepts_override_with_replacement_wording():
    request = FindingDecisionRequest(
        decision=DecisionType.OVERRIDE,
        replacement_wording=("Either party may terminate with 60 days' written notice."),
    )

    assert request.decision == DecisionType.OVERRIDE
    assert request.replacement_wording == "Either party may terminate with 60 days' written notice."


@pytest.mark.parametrize(
    "decision",
    [
        DecisionType.ACCEPT,
        DecisionType.REJECT,
    ],
)
def test_accepts_decision_without_replacement(
    decision,
):
    request = FindingDecisionRequest(
        decision=decision,
    )

    assert request.decision == decision
    assert request.replacement_wording is None


def test_rejects_override_without_replacement():
    with pytest.raises(ValidationError):
        FindingDecisionRequest(
            decision=DecisionType.OVERRIDE,
        )


@pytest.mark.parametrize(
    "decision",
    [
        DecisionType.ACCEPT,
        DecisionType.REJECT,
    ],
)
def test_rejects_replacement_for_non_override(
    decision,
):
    with pytest.raises(ValidationError):
        FindingDecisionRequest(
            decision=decision,
            replacement_wording=("Replacement text."),
        )


def test_rejects_blank_override_replacement():
    with pytest.raises(ValidationError):
        FindingDecisionRequest(
            decision=DecisionType.OVERRIDE,
            replacement_wording="   ",
        )
