import pytest
from pydantic import ValidationError

from app.documents.enums import DecisionType
from app.schemas.missing_clauses import MissingClauseDecisionRequest


def test_accepts_override_with_value_and_justification():
    request = MissingClauseDecisionRequest(
        decision=DecisionType.OVERRIDE,
        override_value="Governed by the laws of England and Wales.",
        justification="Liability exists under 4.6, miscategorized as Warranty.",
    )

    assert request.decision == DecisionType.OVERRIDE
    assert request.override_value == "Governed by the laws of England and Wales."
    assert request.justification == "Liability exists under 4.6, miscategorized as Warranty."


@pytest.mark.parametrize("decision", [DecisionType.ACCEPT, DecisionType.REJECT])
def test_accepts_decision_without_override_fields(decision):
    request = MissingClauseDecisionRequest(decision=decision)

    assert request.decision == decision
    assert request.override_value is None
    assert request.justification is None


def test_rejects_override_without_value():
    with pytest.raises(ValidationError):
        MissingClauseDecisionRequest(
            decision=DecisionType.OVERRIDE,
            justification="Liability exists under 4.6.",
        )


def test_rejects_override_without_justification():
    with pytest.raises(ValidationError):
        MissingClauseDecisionRequest(
            decision=DecisionType.OVERRIDE,
            override_value="Governed by the laws of England and Wales.",
        )


def test_rejects_override_with_neither_value_nor_justification():
    with pytest.raises(ValidationError):
        MissingClauseDecisionRequest(decision=DecisionType.OVERRIDE)


@pytest.mark.parametrize("decision", [DecisionType.ACCEPT, DecisionType.REJECT])
def test_rejects_override_value_for_non_override(decision):
    with pytest.raises(ValidationError):
        MissingClauseDecisionRequest(
            decision=decision,
            override_value="Some text.",
        )


@pytest.mark.parametrize("decision", [DecisionType.ACCEPT, DecisionType.REJECT])
def test_rejects_justification_for_non_override(decision):
    with pytest.raises(ValidationError):
        MissingClauseDecisionRequest(
            decision=decision,
            justification="Some reasoning.",
        )


def test_rejects_blank_override_value():
    with pytest.raises(ValidationError):
        MissingClauseDecisionRequest(
            decision=DecisionType.OVERRIDE,
            override_value="   ",
            justification="Liability exists under 4.6.",
        )


def test_rejects_blank_justification():
    with pytest.raises(ValidationError):
        MissingClauseDecisionRequest(
            decision=DecisionType.OVERRIDE,
            override_value="Governed by the laws of England and Wales.",
            justification="   ",
        )
