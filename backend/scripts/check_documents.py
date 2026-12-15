"""
Builds one of every document and prints the fields it would write to Cosmos.

Runs in CI without a database. It catches a shape that no longer builds, a field
that lost its camelCase name, and a document missing the partition key.

Usage:
    python scripts/check_documents.py
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

from app.documents.enums import (  # noqa: E402
    ApprovalDecisionType,
    BusinessImpact,
    ClauseCategory,
    ContractDateType,
    ContractType,
    DecisionType,
    FindingType,
    Severity,
    SummaryFieldKey,
)
from app.documents.shapes import (  # noqa: E402
    CHUNKS_CONTAINER,
    CONTRACTS_CONTAINER,
    PARTITION_KEY_PATH,
    ApprovalDecisionDocument,
    ChunkDocument,
    Citation,
    ClauseDocument,
    ContractDateDocument,
    ContractDeletionAuditDocument,
    ContractDocument,
    ConversationDocument,
    Document,
    JobDocument,
    MessageDocument,
    MissingClauseDecision,
    MissingClauseDecisionDocument,
    MissingClauseFindingDocument,
    OrganizationDocument,
    PageDocument,
    RiskFindingDocument,
    SummaryDocument,
    SummaryFieldEditDocument,
    SummaryFieldValue,
    UserDocument,
    VersionDocument,
)

ORG = "00000000-0000-0000-0000-000000000001"

SAMPLES = {
    CONTRACTS_CONTAINER: [
        OrganizationDocument(
            id=ORG,
            organization_id=ORG,
            name="Demo Organization",
        ),
        UserDocument(
            id="demo-editor",
            organization_id=ORG,
            external_id="demo-editor",
            email="editor@demo.local",
            full_name="Demo Editor",
            role="editor",
        ),
        ContractDocument(
            id="contract-1",
            organization_id=ORG,
            name="Nexa Services Agreement",
            created_by="demo-editor",
        ),
        VersionDocument(
            id="version-1",
            organization_id=ORG,
            contract_id="contract-1",
            file_name="agreement.pdf",
            file_path=(f"{ORG}/contract-1/version-1/agreement.pdf"),
            uploaded_by="demo-editor",
        ),
        JobDocument(
            id="job-1",
            organization_id=ORG,
            version_id="version-1",
        ),
        ContractDateDocument(
            id="version-1-start",
            organization_id=ORG,
            contract_id="contract-1",
            version_id="version-1",
            date_type=ContractDateType.START,
            found=True,
            value="March 1, 2023",
            date="2023-03-01",
            page_number=1,
        ),
        ContractDeletionAuditDocument(
            id="contract-deletion-contract-1",
            organization_id=ORG,
            contract_id="contract-1",
            deleted_by="demo-editor",
        ),
        ConversationDocument(
            id="conversation-1",
            organization_id=ORG,
            contract_id="contract-1",
        ),
        MessageDocument(
            id="message-1",
            organization_id=ORG,
            conversation_id="conversation-1",
            sender_type="ai",
            sequence=1,
            text="With thirty days notice [1].",
            citations=[
                Citation(
                    target_type="chunk",
                    target_id="chunk-1",
                    page_number=4,
                )
            ],
        ),
        RiskFindingDocument(
            id="risk-finding-1",
            organization_id=ORG,
            contract_id="contract-1",
            version_id="version-1",
            run_id="risk-run-1",
            finding_order=0,
            finding_type=(FindingType.RISKY_LANGUAGE),
            severity=Severity.HIGH,
            business_impact=BusinessImpact.OPERATIONAL,
            category="Termination Rights",
            evidence=("The Company may terminate immediately."),
            chunk_id="chunk-1",
            page_number=1,
            explanation=("The provision allows immediate termination without notice."),
            suggested_wording=("The Company may terminate with 30 days' written notice."),
        ),
        ApprovalDecisionDocument(
            id="contract-1-approval-decision-1",
            organization_id=ORG,
            contract_id="contract-1",
            version_id="version-1",
            decision=ApprovalDecisionType.APPROVE,
            reason="All required protections are present and risks have been reviewed.",
            decided_by="demo-approver",
        ),
    ],
    CHUNKS_CONTAINER: [
        ChunkDocument(
            id="chunk-1",
            organization_id=ORG,
            version_id="version-1",
            chunk_order=0,
            text=("Either party may end the agreement."),
        ),
        PageDocument(
            id="version-1-page-1",
            organization_id=ORG,
            version_id="version-1",
            page_number=1,
            text=("Either party may end the agreement."),
        ),
        ClauseDocument(
            id="version-1-run-1-clause-0",
            organization_id=ORG,
            version_id="version-1",
            run_id="run-1",
            clause_order=0,
            raw_type="Termination",
            category=(ClauseCategory.TERMINATION),
            text=("Either party may end the agreement."),
        ),
        MissingClauseFindingDocument(
            id="version-1-run-1-missing-governing_law",
            organization_id=ORG,
            contract_id="contract-1",
            version_id="version-1",
            run_id="run-1",
            category=ClauseCategory.GOVERNING_LAW,
            contract_type=ContractType.NDA,
            explanation="No clause categorized as 'Governing Law' was found.",
        ),
        MissingClauseDecisionDocument(
            id="version-1-missing-governing_law",
            organization_id=ORG,
            contract_id="contract-1",
            version_id="version-1",
            category=ClauseCategory.GOVERNING_LAW,
            status="rejected",
            decided_run_id="run-1",
            decided_contract_type=ContractType.NDA,
            decisions=[
                MissingClauseDecision(
                    decision=DecisionType.REJECT,
                    decided_by="demo-editor",
                    run_id="run-1",
                    contract_type=ContractType.NDA,
                )
            ],
        ),
        SummaryDocument(
            id="version-1-summary",
            organization_id=ORG,
            version_id="version-1",
            contract_id="contract-1",
            summary_text="This is a test summary.",
            fields=[SummaryFieldValue(key=SummaryFieldKey.PARTIES, value="Nexa; Client", page_number=1)],
        ),
        SummaryFieldEditDocument(
            id="version-1-summary-edit-1",
            organization_id=ORG,
            version_id="version-1",
            contract_id="contract-1",
            field_key=SummaryFieldKey.PARTIES,
            previous_value="Nexa",
            new_value="Nexa; Client",
            edited_by="demo-editor",
        ),
    ],
}

partition_field = PARTITION_KEY_PATH.lstrip("/")
problems = []

for container, documents in SAMPLES.items():
    print(f"\n{container}  (partition key {PARTITION_KEY_PATH})")

    for document in documents:
        item = document.to_item()

        print(f"  - {item['type']:13} {len(item):2} fields: {', '.join(item)}")

        if partition_field not in item:
            problems.append(f"{item['type']} has no {partition_field}")

        if not item.get("id"):
            problems.append(f"{item['type']} has no id")

        underscored = [key for key in item if "_" in key]

        if underscored:
            problems.append(f"{item['type']} is not camelCase: {underscored}")

shapes = [document_class.__name__ for document_class in Document.__subclasses__()]
covered = {type(document).__name__ for documents in SAMPLES.values() for document in documents}
missing = set(shapes) - covered

if missing:
    problems.append(f"shapes with no sample here: {sorted(missing)}")

if problems:
    print("\nPROBLEMS:")

    for problem in problems:
        print(f"  - {problem}")

    sys.exit(1)

print(f"\nAll {len(shapes)} document shapes are valid.")
