from typing import Any
from uuid import uuid4

from app.data_access.risk_findings import (
    save_risk_analysis_run,
)
from app.documents.shapes import (
    RiskFindingDocument,
    utc_now,
)
from app.schemas.explanations import (
    ExplanationInputFinding,
)
from app.schemas.severity import (
    SeverityInputFinding,
)
from app.schemas.suggested_wording import (
    SuggestedWordingInputFinding,
)
from app.services.explanations import (
    generate_finding_explanations,
)
from app.services.missing_protections import (
    identify_missing_protections_in_chunks,
)
from app.services.risk_detection import (
    identify_risks_in_chunks,
)
from app.services.severity import (
    assess_finding_severity,
)
from app.services.suggested_wording import (
    generate_suggested_wording,
)


def analyze_and_store_version_risks(
    organization_id: str,
    contract_id: str,
    version_id: str,
    chunks: list[dict[str, Any]],
) -> list[RiskFindingDocument]:
    """Analyze one fixed contract version and commit one complete run."""

    run_id = uuid4().hex

    risk_response = identify_risks_in_chunks(chunks)
    missing_response = identify_missing_protections_in_chunks(chunks)

    base_findings = [
        {
            "finding_type": finding.finding_type,
            "category": finding.category,
            "evidence": finding.evidence,
            "chunk_id": finding.chunk_id,
            "page_number": finding.page_number,
            "protection_id": None,
        }
        for finding in risk_response.findings
    ]

    base_findings.extend(
        {
            "finding_type": finding.finding_type,
            "category": finding.category,
            "evidence": None,
            "chunk_id": None,
            "page_number": None,
            "protection_id": finding.protection_id.value,
        }
        for finding in missing_response.findings
    )

    if not base_findings:
        save_risk_analysis_run(
            organization_id=organization_id,
            version_id=version_id,
            run_id=run_id,
            findings=[],
            completed_at=utc_now(),
        )
        return []

    severity_response = assess_finding_severity(
        [
            SeverityInputFinding(
                finding_type=finding["finding_type"],
                category=finding["category"],
                evidence=finding["evidence"],
            )
            for finding in base_findings
        ]
    )

    severities_by_index = {
        assessment.finding_index: assessment.severity for assessment in severity_response.assessments
    }

    business_impacts_by_index = {
        assessment.finding_index: assessment.business_impact for assessment in severity_response.assessments
    }

    explanation_response = generate_finding_explanations(
        [
            ExplanationInputFinding(
                finding_type=finding["finding_type"],
                category=finding["category"],
                severity=severities_by_index[finding_index],
                evidence=finding["evidence"],
            )
            for finding_index, finding in enumerate(base_findings)
        ]
    )

    explanations_by_index = {
        explanation.finding_index: explanation.explanation for explanation in explanation_response.explanations
    }

    wording_response = generate_suggested_wording(
        [
            SuggestedWordingInputFinding(
                finding_type=finding["finding_type"],
                category=finding["category"],
                severity=severities_by_index[finding_index],
                explanation=explanations_by_index[finding_index],
                evidence=finding["evidence"],
            )
            for finding_index, finding in enumerate(base_findings)
        ]
    )

    wording_by_index = {
        suggestion.finding_index: suggestion.suggested_wording for suggestion in wording_response.suggestions
    }

    stored_findings = [
        RiskFindingDocument(
            id=(f"{version_id}-{run_id}-risk-{finding_index}"),
            organization_id=organization_id,
            contract_id=contract_id,
            version_id=version_id,
            run_id=run_id,
            finding_order=finding_index,
            finding_type=finding["finding_type"],
            severity=severities_by_index[finding_index],
            business_impact=business_impacts_by_index[finding_index],
            category=finding["category"],
            evidence=finding["evidence"],
            chunk_id=finding["chunk_id"],
            page_number=finding["page_number"],
            protection_id=finding["protection_id"],
            explanation=explanations_by_index[finding_index],
            suggested_wording=wording_by_index[finding_index],
        )
        for finding_index, finding in enumerate(base_findings)
    ]

    save_risk_analysis_run(
        organization_id=organization_id,
        version_id=version_id,
        run_id=run_id,
        findings=stored_findings,
        completed_at=utc_now(),
    )

    return stored_findings
