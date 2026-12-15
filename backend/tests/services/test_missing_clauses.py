from unittest.mock import MagicMock

import pytest

from app.documents.enums import (
    ClauseCategory,
    ContractType,
    DocumentType,
    FindingStatus,
    FindingType,
)
from app.services.clause_extraction import ExtractedClause
from app.services.missing_clauses import (
    build_findings,
    finding_id,
    merge_findings_with_decisions,
    missing_categories,
    present_categories,
    save_findings,
)

ORG = "00000000-0000-0000-0000-000000000001"


def clause(category, raw_type="X", text="x"):
    return ExtractedClause(raw_type=raw_type, text=text, category=category)


def finding(category, contract_type="framework_agreement"):
    return {
        "id": f"version-1-run-b-missing-{category.lower().replace(' ', '_')}",
        "category": category,
        "explanation": f"No clause categorized as '{category}' was found.",
        "contractType": contract_type,
    }


def decision(
    category,
    status="rejected",
    decided_contract_type="framework_agreement",
    decided_run_id="run-a",
    override_value=None,
    justification=None,
    history=None,
):
    return {
        "id": f"version-1-missing-{category.lower().replace(' ', '_')}",
        "category": category,
        "status": status,
        "overrideValue": override_value,
        "justification": justification,
        "decidedRunId": decided_run_id,
        "decidedContractType": decided_contract_type,
        "decisions": history
        or [
            {
                "decision": "reject",
                "decidedBy": "user-1",
                "decidedAt": "2026-09-01T10:00:00Z",
                "overrideValue": override_value,
                "justification": justification,
            }
        ],
    }


# --- present_categories -----------------------------------------------------


def test_present_categories_ignores_none_and_other():
    clauses = [
        clause(ClauseCategory.CONFIDENTIALITY),
        clause(None),
        clause(ClauseCategory.OTHER),
        clause(ClauseCategory.GOVERNING_LAW),
    ]
    assert present_categories(clauses) == {
        ClauseCategory.CONFIDENTIALITY,
        ClauseCategory.GOVERNING_LAW,
    }


def test_present_categories_deduplicates_a_repeated_category():
    clauses = [
        clause(ClauseCategory.PAYMENT_TERMS, raw_type="Fees"),
        clause(ClauseCategory.PAYMENT_TERMS, raw_type="Late Payment Charge"),
    ]
    assert present_categories(clauses) == {ClauseCategory.PAYMENT_TERMS}


# --- missing_categories : the five profiles --------------------------------


def test_nda_all_expected_present_means_no_findings():
    clauses = [
        clause(ClauseCategory.CONFIDENTIALITY),
        clause(ClauseCategory.GOVERNING_LAW),
    ]
    assert missing_categories(ContractType.NDA, clauses) == []


def test_nda_one_missing_category():
    clauses = [clause(ClauseCategory.CONFIDENTIALITY)]
    assert missing_categories(ContractType.NDA, clauses) == [
        ClauseCategory.GOVERNING_LAW
    ]


def test_employment_multiple_missing_categories():
    clauses = [clause(ClauseCategory.EMPLOYMENT_TERMS)]
    assert missing_categories(ContractType.EMPLOYMENT, clauses) == [
        ClauseCategory.COMPENSATION,
        ClauseCategory.LEAVE,
    ]


@pytest.mark.parametrize(
    "contract_type, whole_profile",
    [
        (
            ContractType.NDA,
            {ClauseCategory.CONFIDENTIALITY, ClauseCategory.GOVERNING_LAW},
        ),
        (
            ContractType.EMPLOYMENT,
            {
                ClauseCategory.EMPLOYMENT_TERMS,
                ClauseCategory.COMPENSATION,
                ClauseCategory.LEAVE,
            },
        ),
        (
            ContractType.SERVICE_AGREEMENT,
            {
                ClauseCategory.PAYMENT_TERMS,
                ClauseCategory.CONFIDENTIALITY,
                ClauseCategory.GOVERNING_LAW,
                ClauseCategory.TERMINATION,
            },
        ),
        (
            ContractType.FRAMEWORK_AGREEMENT,
            {
                ClauseCategory.PAYMENT_TERMS,
                ClauseCategory.LIABILITY,
                ClauseCategory.GOVERNING_LAW,
                ClauseCategory.TERMINATION,
            },
        ),
        (
            ContractType.LEASE,
            {ClauseCategory.PAYMENT_TERMS, ClauseCategory.TERMINATION},
        ),
    ],
)
def test_each_profile_reports_its_whole_set_when_nothing_is_covered(
    contract_type, whole_profile
):
    # one OTHER clause -> the run is non-empty but covers nothing
    result = missing_categories(contract_type, [clause(ClauseCategory.OTHER)])
    assert set(result) == whole_profile


def test_findings_follow_clause_category_definition_order():
    result = missing_categories(
        ContractType.SERVICE_AGREEMENT, [clause(ClauseCategory.OTHER)]
    )
    # ClauseCategory declares TERMINATION, CONFIDENTIALITY, ... GOVERNING_LAW,
    # ... PAYMENT_TERMS -- findings come back in that order every run
    assert result == [
        ClauseCategory.TERMINATION,
        ClauseCategory.CONFIDENTIALITY,
        ClauseCategory.GOVERNING_LAW,
        ClauseCategory.PAYMENT_TERMS,
    ]


# --- missing_categories : edge cases --------------------------------------


def test_other_contract_type_never_produces_findings():
    assert (
        missing_categories(ContractType.OTHER, [clause(ClauseCategory.CONFIDENTIALITY)])
        == []
    )


def test_zero_extracted_clauses_reports_nothing_missing():
    assert missing_categories(ContractType.NDA, []) == []


def test_extra_unrelated_categories_do_not_change_the_result():
    clauses = [
        clause(ClauseCategory.CONFIDENTIALITY),
        clause(ClauseCategory.GOVERNING_LAW),
        clause(ClauseCategory.INSURANCE),
        clause(ClauseCategory.FORCE_MAJEURE),
    ]
    assert missing_categories(ContractType.NDA, clauses) == []


def test_synonyms_mapped_to_one_canonical_category_cover_it_once():
    clauses = [
        clause(ClauseCategory.CONFIDENTIALITY, raw_type="Confidentiality"),
        clause(ClauseCategory.CONFIDENTIALITY, raw_type="Non-Disclosure Obligations"),
        clause(ClauseCategory.GOVERNING_LAW, raw_type="Governing Law & Jurisdiction"),
    ]
    assert missing_categories(ContractType.NDA, clauses) == []


def test_a_none_category_does_not_satisfy_an_expectation():
    assert missing_categories(ContractType.NDA, [clause(None)]) == [
        ClauseCategory.CONFIDENTIALITY,
        ClauseCategory.GOVERNING_LAW,
    ]


def test_an_other_category_does_not_satisfy_an_expectation():
    assert missing_categories(ContractType.NDA, [clause(ClauseCategory.OTHER)]) == [
        ClauseCategory.CONFIDENTIALITY,
        ClauseCategory.GOVERNING_LAW,
    ]


def test_none_and_other_are_ignored_but_real_categories_still_count():
    clauses = [
        clause(ClauseCategory.CONFIDENTIALITY),
        clause(None),
        clause(ClauseCategory.OTHER),
    ]
    assert missing_categories(ContractType.NDA, clauses) == [
        ClauseCategory.GOVERNING_LAW
    ]


# --- finding_id -----------------------------------------------------------


def test_finding_id_is_deterministic_and_run_scoped():
    first = finding_id("version-1", "run-a", ClauseCategory.GOVERNING_LAW)
    again = finding_id("version-1", "run-a", ClauseCategory.GOVERNING_LAW)
    assert first == again == "version-1-run-a-missing-governing_law"
    # a different run gets a different id, so re-runs never collide
    assert finding_id("version-1", "run-b", ClauseCategory.GOVERNING_LAW) != first


# --- build_findings -----------------------------------------------------


def test_build_findings_is_one_document_per_category_in_order():
    findings = build_findings(
        ORG,
        "contract-1",
        "version-1",
        "run-a",
        ContractType.NDA,
        [ClauseCategory.CONFIDENTIALITY, ClauseCategory.GOVERNING_LAW],
    )
    assert [f.id for f in findings] == [
        "version-1-run-a-missing-confidentiality",
        "version-1-run-a-missing-governing_law",
    ]


def test_build_findings_populates_the_durable_story_204_context():
    (finding,) = build_findings(
        ORG,
        "contract-1",
        "version-1",
        "run-a",
        ContractType.LEASE,
        [ClauseCategory.TERMINATION],
    )
    assert finding.type is DocumentType.MISSING_CLAUSE_FINDING
    assert finding.organization_id == ORG
    assert finding.contract_id == "contract-1"
    assert finding.version_id == "version-1"
    assert finding.run_id == "run-a"
    assert finding.finding_type is FindingType.MISSING_CLAUSE
    assert finding.category is ClauseCategory.TERMINATION
    assert finding.contract_type is ContractType.LEASE
    assert finding.status is FindingStatus.OPEN
    assert finding.created_at is not None
    assert "Termination" in finding.explanation
    assert "lease" in finding.explanation


def test_build_findings_is_empty_for_no_categories():
    assert build_findings(ORG, "c", "v", "r", ContractType.NDA, []) == []


def test_finding_document_serialises_camel_case_and_partitioned():
    (finding,) = build_findings(
        ORG,
        "contract-1",
        "version-1",
        "run-a",
        ContractType.NDA,
        [ClauseCategory.GOVERNING_LAW],
    )
    item = finding.to_item()
    assert item["organizationId"] == ORG
    assert item["type"] == "missing_clause_finding"
    assert item["findingType"] == "missing_clause"
    assert item["status"] == "open"
    assert item["category"] == "Governing Law"
    assert item["contractType"] == "nda"
    assert not [key for key in item if "_" in key]


# --- save_findings -----------------------------------------------------


def test_save_findings_upserts_every_document_and_deletes_nothing(monkeypatch):
    container = MagicMock()
    monkeypatch.setattr(
        "app.services.missing_clauses.get_chunks_container", lambda: container
    )

    findings = build_findings(
        ORG,
        "contract-1",
        "version-1",
        "run-a",
        ContractType.NDA,
        [ClauseCategory.CONFIDENTIALITY, ClauseCategory.GOVERNING_LAW],
    )
    save_findings(findings)

    assert container.upsert_item.call_count == 2
    container.delete_item.assert_not_called()
    saved = [call.args[0] for call in container.upsert_item.call_args_list]
    assert [item["runId"] for item in saved] == ["run-a", "run-a"]


def test_save_findings_does_nothing_for_an_empty_list(monkeypatch):
    def boom():
        raise AssertionError("the container must not be touched for an empty list")

    monkeypatch.setattr("app.services.missing_clauses.get_chunks_container", boom)

    save_findings([])


# --- merge_findings_with_decisions (US 204) ---------------------------------


def test_finding_with_no_decision_is_open_and_carries_no_history():
    merged = merge_findings_with_decisions(
        [finding("Liability")], [], ContractType.FRAMEWORK_AGREEMENT
    )

    assert len(merged) == 1
    item = merged[0]
    assert item["status"] == "open"
    assert item["still_missing"] is True
    assert item["needs_re_review"] is False
    assert item["re_review_reason"] is None
    assert item["decided_by"] is None
    assert item["decided_at"] is None
    assert item["decisions"] == []
    # the live finding's own fields are used, not anything decision-derived
    assert item["id"] == finding("Liability")["id"]
    assert item["explanation"] == finding("Liability")["explanation"]
    assert item["expected_because"] == "framework_agreement"


def test_finding_with_matching_decision_and_unchanged_context_needs_no_review():
    merged = merge_findings_with_decisions(
        [finding("Liability")],
        [decision("Liability")],
        ContractType.FRAMEWORK_AGREEMENT,
    )

    item = merged[0]
    assert item["status"] == "rejected"
    assert item["needs_re_review"] is False
    assert item["re_review_reason"] is None
    assert item["decided_by"] == "user-1"
    assert item["decided_at"] == "2026-09-01T10:00:00Z"
    assert len(item["decisions"]) == 1


def test_a_re_run_alone_does_not_trigger_re_review():
    # decided_run_id ("run-a") differs from whatever run produced this
    # finding, but the category is STILL missing and the contract type is
    # UNCHANGED -- nothing about the finding actually changed, so this must
    # not be flagged. Re-flagging here would nag Editors on every re-run.
    merged = merge_findings_with_decisions(
        [finding("Liability")],
        [decision("Liability", decided_run_id="run-a")],
        ContractType.FRAMEWORK_AGREEMENT,
    )

    assert merged[0]["needs_re_review"] is False


def test_contract_type_change_flags_re_review_even_though_still_missing():
    merged = merge_findings_with_decisions(
        [finding("Liability", contract_type="lease")],
        [decision("Liability", decided_contract_type="framework_agreement")],
        ContractType.LEASE,
    )

    item = merged[0]
    assert item["still_missing"] is True
    assert item["needs_re_review"] is True
    assert item["re_review_reason"] == "The contract type has changed since this decision was made."


def test_decision_with_no_matching_finding_is_kept_not_dropped():
    # the category was rejected, then a later run no longer reports it missing
    merged = merge_findings_with_decisions(
        [], [decision("Liability")], ContractType.FRAMEWORK_AGREEMENT
    )

    assert len(merged) == 1
    item = merged[0]
    assert item["category"] == "Liability"
    assert item["status"] == "rejected"
    assert item["still_missing"] is False
    assert item["needs_re_review"] is True
    assert item["re_review_reason"] == "This category is no longer detected as missing."
    # no live finding to source these from -- falls back to the decision's
    # own stable id and the type it was decided against
    assert item["id"] == "version-1-missing-liability"
    assert item["expected_because"] == "framework_agreement"
    assert len(item["decisions"]) == 1


def test_no_longer_missing_takes_priority_over_a_contract_type_change():
    merged = merge_findings_with_decisions(
        [],
        [decision("Liability", decided_contract_type="framework_agreement")],
        ContractType.LEASE,
    )

    assert merged[0]["re_review_reason"] == "This category is no longer detected as missing."


def test_decided_by_and_at_come_from_the_latest_history_entry():
    history = [
        {"decision": "reject", "decidedBy": "user-1", "decidedAt": "2026-09-01T10:00:00Z"},
        {"decision": "override", "decidedBy": "user-2", "decidedAt": "2026-09-05T09:00:00Z"},
    ]
    merged = merge_findings_with_decisions(
        [finding("Liability")],
        [decision("Liability", status="overridden", history=history)],
        ContractType.FRAMEWORK_AGREEMENT,
    )

    item = merged[0]
    assert item["decided_by"] == "user-2"
    assert item["decided_at"] == "2026-09-05T09:00:00Z"
    # the FULL history is returned, not just the latest entry
    assert len(item["decisions"]) == 2


def test_override_fields_pass_through():
    merged = merge_findings_with_decisions(
        [finding("Liability")],
        [
            decision(
                "Liability",
                status="overridden",
                override_value="Liability capped at 12 months' Charges.",
                justification="Liability exists under 4.6, categorized as Warranty.",
            )
        ],
        ContractType.FRAMEWORK_AGREEMENT,
    )

    item = merged[0]
    assert item["override_value"] == "Liability capped at 12 months' Charges."
    assert item["justification"] == "Liability exists under 4.6, categorized as Warranty."


def test_findings_come_before_orphaned_decisions_in_the_result():
    merged = merge_findings_with_decisions(
        [finding("Termination")],
        [decision("Liability")],  # no matching finding -- orphaned
        ContractType.FRAMEWORK_AGREEMENT,
    )

    assert [item["category"] for item in merged] == ["Termination", "Liability"]


def test_multiple_findings_and_decisions_are_matched_by_category_not_position():
    merged = merge_findings_with_decisions(
        [finding("Liability"), finding("Termination")],
        [decision("Termination", status="accepted")],
        ContractType.FRAMEWORK_AGREEMENT,
    )

    by_category = {item["category"]: item for item in merged}
    assert by_category["Liability"]["status"] == "open"
    assert by_category["Termination"]["status"] == "accepted"


def test_empty_inputs_return_empty():
    assert merge_findings_with_decisions([], [], ContractType.NDA) == []
