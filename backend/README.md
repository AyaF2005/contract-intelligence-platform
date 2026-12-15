# Backend - Contract Intelligence Platform

FastAPI backend for the contract platform.

## Stack

- FastAPI
- Azure Cosmos DB (documents, not tables) via the local emulator
- Vector search in Cosmos for retrieval

## Local setup

Requires **Python 3.12 or later** and Docker Desktop.

> **Why 3.12?** `app/services/summary.py` uses nested f-strings (PEP 701).
> Python 3.11 rejects them at parse time with a `SyntaxError`, so the server
> cannot start. Create your virtual environment with Python 3.12+:
> `py -3.12 -m venv .venv` (Windows) or `python3.12 -m venv .venv` (Linux/macOS).

1. Clone the repo and enter the `backend` folder.
2. Copy `.env.example` to `.env`.
3. Start Cosmos:

   ```bash
   docker compose up -d
   ```

   This runs the Cosmos emulator. It takes a couple of minutes on a cold start, so
   wait for the container to report healthy before starting the API.

4. Install dependencies:

   ```bash
   python -m venv venv
   venv\Scripts\Activate
   pip install -r requirements.txt
   ```

5. Create the demo organization and users:

   ```bash
   python scripts/seed.py
   ```

6. Start the API:

   ```bash
   uvicorn app.main:app --reload
   ```

7. Visit http://127.0.0.1:8000/docs

The database and both containers are created on startup, so there are no migrations.
The emulator does not keep data across restarts, so re-run `scripts/seed.py` after
bringing it up again.

### Load test contracts

After running the seed script, load the seven PDF fixtures into Cosmos:

```bash
python scripts/load_test_contracts.py
```

The script uses the existing extraction, chunking, and embedding pipeline. It is
safe to run more than once because PDFs already stored with the same file hash are
skipped. The scanned PDF is retained as a failed contract because OCR is not
supported yet.

### Clear fake contracts

Preview the contract groups that do not match the real PDF fixture hashes:

```bash
python scripts/clear_fake_contracts.py
```

This command performs a dry run only and does not delete anything. Contracts with
at least one version matching a PDF fixture hash are preserved with all their
versions and processing jobs. Organization and user documents are also preserved.

To execute the cleanup in an environment with Cosmos DB access:

```bash
python scripts/clear_fake_contracts.py --confirm
```

The script requires typing `DELETE FAKE CONTRACTS` exactly before deletion.
Selected data is deleted in child-first order: chunks, jobs, versions, and then
contracts.

## Documents

There are two containers, both partitioned by `organizationId`:

- `contracts` - organization, user, contract, version and job documents, told apart by `type`
- `chunks` - chunk documents, with the vector index used for retrieval

Every shape lives in `app/documents/shapes.py`. Build a document there and write
`document.to_item()` rather than assembling a dict by hand, so field names stay the
same everywhere. Fields are camelCase in Cosmos and snake_case in Python.

```python
from app.documents.shapes import ContractDocument

contract = ContractDocument(
    id=contract_id,
    organization_id=org_id,
    name="Nexa Services",
    created_by=user_id,
)
container.upsert_item(contract.to_item())
```

`python scripts/check_documents.py` builds one of every shape and checks the field
names. It needs no database and runs in CI.

Writing several documents that belong together goes in one `execute_item_batch` on
the same partition key, so they cannot half save.

## Reprocessing a contract

Uploading runs extraction, chunking and embedding in the background. To run them
again after a failed job, or after changing the chunking:

```bash
python scripts/reprocess.py <contract_id>
```

It works on the contract's current version and clears the old chunks first, so a
run that produces fewer chunks cannot leave the extra ones behind.

A contract also carries its own status, which the pipeline moves to `processing`
when the job starts and `ready` once the text and the embeddings are both saved.
Contracts stored before that existed still hold the status they were created with.
To bring them in line with their current version, without extracting anything again:

```bash
python scripts/reprocess.py --fix-status
```

## File storage (Task 839)

Contract files go through `app/storage`. Callers work in keys, so nothing outside
that package knows whether the file is on disk or in Azure.

```python
from app.storage import build_key, get_storage

storage = get_storage()
key = build_key(
    organization_id,
    contract_id,
    version_id,
    upload.filename,
)
storage.save(key, upload.file)
```

Keys are `{organization_id}/{contract_id}/{version_id}/{filename}`. The filename
is sanitised in `build_key`, and the local backend re-checks the resolved path so
a key cannot point outside the storage root.

`LocalFileStorage` runs this sprint, under `UPLOAD_DIR`. `AzureBlobStorage`
implements the same interface and is selected with `STORAGE_BACKEND=azure_blob`.
It creates the configured private container if it does not exist. The stable,
unsigned Blob URL is stored as `fileUrl` on the version document and returned by
the upload API; `filePath` remains the storage key used internally for processing.

No delete and no overwrite anywhere in the interface, per NFR-1. `url_for()`
returns `/api/files/{key}` on local.

In App Service, use versionless Key Vault references for
`COSMOS_CONNECTION_STRING`, `AZURE_STORAGE_CONNECTION_STRING`, and
`AZURE_OPENAI_API_KEY`. This lets Azure resolve secrets using the backend's
managed identity and permits secret rotation without changing application code.

## Shared database access

The current organization comes from `current_organization_id`. Read queries must
use helpers from `app/data_access`, where the organization filter is always
applied.

```python
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.dependencies import current_organization_id
from app.data_access.contracts import get_contracts

router = APIRouter()


@router.get("/")
def list_contracts(
    organization_id: UUID = Depends(current_organization_id),
):
    return get_contracts(str(organization_id))
```

Do not query the container directly inside a route. Keep tenant-scoped query logic
in the shared read helpers, and always pass the partition key.