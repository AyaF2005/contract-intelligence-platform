import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.documents.enums import ProcessingStatus
from app.documents.shapes import ClauseDocument
from app.main import app
from app.services.comparison import ClausesNotExtractedError

ORG = "00000000-0000-0000-0000-000000000001"
LEFT = "contract-1"
RIGHT = "contract-2"


@pytest.fixture
def client():
    return TestClient(app)


def a_contract(contract_id, name):
    return {"id": contract_id, "name": name}


def a_version(contract_id, status=ProcessingStatus.DONE, version_number=1):
    return {
        "id": f"{contract_id}-version",
        "contractId": contract_id,
        "versionNumber": version_number,
        "processingStatus": status.value,
        "currentClauseRunId": f"{contract_id}-run",
    }


def clause(version_id, raw_type, text, order=0):
    return ClauseDocument(
        id=f"{version_id}-clause-{order}",
        organization_id=ORG,
        version_id=version_id,
        run_id=f"{version_id}-run",
        clause_order=order,
        raw_type=raw_type,
        text=text,
    )


@pytest.fixture(autouse=True)
def stub_the_summary(monkeypatch):
    """No test here should reach the real model; the ones about the summary say what it returns."""
    monkeypatch.setattr(routes, "summarise_changes", lambda left, right, compared: None)


@pytest.fixture(autouse=True)
def stub_contracts(monkeypatch):
    """Both contracts exist, both processed, each with one clause."""
    names = {LEFT: "Nexa Services Agreement", RIGHT: "Orion Services Agreement"}
    versions = {LEFT: a_version(LEFT), RIGHT: a_version(RIGHT)}

    monkeypatch.setattr(
        routes, "get_contract_by_id",
        lambda org, contract_id: a_contract(contract_id, names[contract_id])
        if contract_id in names else None,
    )
    monkeypatch.setattr(
        routes, "get_current_version_for_contract",
        lambda org, contract_id: versions.get(contract_id),
    )
    return {"names": names, "versions": versions}


def stub_clauses(monkeypatch, left, right):
    from app.services import comparison

    stored = {f"{LEFT}-version": left, f"{RIGHT}-version": right}
    monkeypatch.setattr(
        comparison, "get_clauses_for_run",
        lambda org, version_id, run_id: [c.to_item() for c in stored.get(version_id, [])],
    )
    monkeypatch.setattr(routes, "compare_versions", comparison.compare_versions)


def compare(client, left=LEFT, right=RIGHT):
    return client.get(f"/api/contracts/{left}/compare/{right}")


def test_the_clauses_come_back_with_what_each_side_says(client, monkeypatch):
    stub_clauses(
        monkeypatch,
        [clause(f"{LEFT}-version", "Termination", "Thirty days notice.")],
        [clause(f"{RIGHT}-version", "Termination", "Seven days notice.")],
    )

    response = compare(client)

    assert response.status_code == 200
    body = response.json()
    assert body["clauses"][0]["label"] == "Termination"
    assert body["clauses"][0]["change"] == "changed"
    assert body["clauses"][0]["left_text"] == "Thirty days notice."
    assert body["clauses"][0]["right_text"] == "Seven days notice."


def test_both_contracts_are_named_so_the_columns_can_be_labelled(client, monkeypatch):
    stub_clauses(
        monkeypatch,
        [clause(f"{LEFT}-version", "Termination", "Thirty days notice.")],
        [clause(f"{RIGHT}-version", "Termination", "Thirty days notice.")],
    )

    body = compare(client).json()

    assert body["left"]["name"] == "Nexa Services Agreement"
    assert body["right"]["name"] == "Orion Services Agreement"
    assert body["left"]["contract_id"] == LEFT
    assert body["right"]["version_number"] == 1


def test_the_summary_counts_every_outcome(client, monkeypatch):
    stub_clauses(
        monkeypatch,
        [
            clause(f"{LEFT}-version", "Termination", "Thirty days notice.", 0),
            clause(f"{LEFT}-version", "Confidentiality", "Keep it secret.", 1),
            clause(f"{LEFT}-version", "Payment", "Net 30.", 2),
        ],
        [
            clause(f"{RIGHT}-version", "Termination", "Seven days notice.", 0),
            clause(f"{RIGHT}-version", "Confidentiality", "Keep it secret.", 1),
            clause(f"{RIGHT}-version", "Governing Law", "English law.", 2),
        ],
    )

    summary = compare(client).json()["summary"]

    assert summary == {"unchanged": 1, "changed": 1, "added": 1, "removed": 1}


def test_400_when_a_contract_is_compared_with_itself(client):
    response = compare(client, LEFT, LEFT)

    assert response.status_code == 400


def test_404_when_the_other_contract_does_not_exist(client):
    response = compare(client, LEFT, "missing")

    assert response.status_code == 404


def test_409_when_a_contract_has_not_finished_processing(client, monkeypatch):
    monkeypatch.setattr(
        routes, "get_current_version_for_contract",
        lambda org, contract_id: a_version(contract_id, ProcessingStatus.EXTRACTING)
        if contract_id == RIGHT else a_version(contract_id),
    )

    response = compare(client)

    assert response.status_code == 409
    assert "Orion Services Agreement" in response.json()["detail"]


def test_409_when_the_clauses_have_not_been_extracted(client, monkeypatch):
    def not_extracted(org, left_id, right_id):
        raise ClausesNotExtractedError

    monkeypatch.setattr(routes, "compare_versions", not_extracted)

    response = compare(client)

    assert response.status_code == 409
    assert "clauses extracted" in response.json()["detail"]


def test_the_change_summary_comes_back_with_the_comparison(client, monkeypatch):
    stub_clauses(
        monkeypatch,
        [clause(f"{LEFT}-version", "Termination", "Thirty days notice.")],
        [clause(f"{RIGHT}-version", "Termination", "Seven days notice.")],
    )
    monkeypatch.setattr(routes, "summarise_changes", lambda left, right, compared: "Notice is shorter.")

    body = compare(client).json()

    assert body["change_summary"] == "Notice is shorter."


def test_the_summary_is_told_which_contracts_it_is_describing(client, monkeypatch):
    stub_clauses(
        monkeypatch,
        [clause(f"{LEFT}-version", "Termination", "Thirty days notice.")],
        [clause(f"{RIGHT}-version", "Termination", "Seven days notice.")],
    )
    captured = {}

    def capture(left_name, right_name, compared):
        captured["names"] = (left_name, right_name)
        return "A summary."

    monkeypatch.setattr(routes, "summarise_changes", capture)

    compare(client)

    assert captured["names"] == ("Nexa Services Agreement", "Orion Services Agreement")


def test_a_comparison_still_returns_when_no_summary_could_be_written(client, monkeypatch):
    stub_clauses(
        monkeypatch,
        [clause(f"{LEFT}-version", "Termination", "Thirty days notice.")],
        [clause(f"{RIGHT}-version", "Termination", "Seven days notice.")],
    )
    monkeypatch.setattr(routes, "summarise_changes", lambda left, right, compared: None)

    response = compare(client)

    assert response.status_code == 200
    assert response.json()["change_summary"] is None
    assert len(response.json()["clauses"]) == 1


def download(client, left=LEFT, right=RIGHT):
    return client.get(f"/api/contracts/{left}/compare/{right}/report")


def stub_a_pair(monkeypatch):
    stub_clauses(
        monkeypatch,
        [clause(f"{LEFT}-version", "Termination", "Thirty days notice.")],
        [clause(f"{RIGHT}-version", "Termination", "Seven days notice.")],
    )


def test_the_report_downloads_as_a_document(client, monkeypatch):
    stub_a_pair(monkeypatch)

    response = download(client)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "attachment" in response.headers["content-disposition"]


def test_the_report_is_named_after_both_contracts(client, monkeypatch):
    stub_a_pair(monkeypatch)

    disposition = download(client).headers["content-disposition"]

    assert "nexa-services-agreement" in disposition
    assert "orion-services-agreement" in disposition


def test_the_report_carries_the_comparison(client, monkeypatch):
    stub_a_pair(monkeypatch)
    monkeypatch.setattr(routes, "summarise_changes", lambda left, right, compared: "Notice is shorter.")

    body = download(client).text

    assert "Nexa Services Agreement" in body
    assert "Thirty days notice." in body
    assert "Seven days notice." in body
    assert "Notice is shorter." in body


def test_400_when_the_report_compares_a_contract_with_itself(client):
    assert download(client, LEFT, LEFT).status_code == 400


def test_404_when_a_contract_in_the_report_does_not_exist(client):
    assert download(client, LEFT, "missing").status_code == 404


def test_409_when_the_report_has_no_clauses_to_compare(client, monkeypatch):
    def not_extracted(org, left_version, right_version):
        raise ClausesNotExtractedError

    monkeypatch.setattr(routes, "compare_versions", not_extracted)

    assert download(client).status_code == 409
