from app.data_access import (
    risk_findings as data_access,
)

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"
VERSION_ID = "version-1"


class FakeContainer:
    def __init__(self):
        self.query = None
        self.parameters = None
        self.partition_key = None

    def query_items(
        self,
        query,
        parameters,
        partition_key,
    ):
        self.query = query
        self.parameters = parameters
        self.partition_key = partition_key

        return [
            {
                "id": "finding-1",
                "runId": "run-1",
            },
            {
                "id": "finding-2",
                "runId": "run-2",
            },
        ]


def test_lists_findings_from_all_analysis_runs(
    monkeypatch,
):
    container = FakeContainer()

    monkeypatch.setattr(
        data_access,
        "get_contracts_container",
        lambda: container,
    )

    findings = data_access.get_all_risk_findings_for_version(
        ORG,
        CONTRACT_ID,
        VERSION_ID,
    )

    assert [finding["runId"] for finding in findings] == [
        "run-1",
        "run-2",
    ]
    assert container.partition_key == ORG
    assert "c.contractId = @contractId" in (container.query)
    assert "c.versionId = @versionId" in (container.query)
    assert "c.runId" not in container.query
    assert container.parameters == [
        {
            "name": "@type",
            "value": "risk_finding",
        },
        {
            "name": "@contractId",
            "value": CONTRACT_ID,
        },
        {
            "name": "@versionId",
            "value": VERSION_ID,
        },
    ]
