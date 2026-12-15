# CI pipelines

Two pipelines, split so a frontend change does not run backend checks and vice versa.

| File | Runs when | Checks |
|---|---|---|
| `backend-ci.yml` | anything under `backend/` changes | install, ruff lint, app imports, document shapes are valid |
| `frontend-ci.yml` | anything under `frontend/` changes | `npm ci`, ESLint, `tsc --noEmit`, `next build` |
| `backend-deploy.yml` | backend changes merged to `main` | validate, configure and deploy `groubg`, then health-check |
| `frontend-deploy.yml` | frontend changes merged to `main` | validate, configure and deploy `groupg`, then health-check |

Both run in about a minute and neither needs a database.

## Creating the pipelines

For each file:

1. **Pipelines > New pipeline**
2. **Azure Repos Git** > **Project G**
3. **Existing Azure Pipelines YAML file**
4. Pick the file, then **Save** (not *Save and run*)
5. Rename it to something readable, e.g. `backend-ci` / `frontend-ci`

Create all four pipelines. Before saving the two deployment pipelines, replace
`<AZURE_SERVICE_CONNECTION>` with the Azure Resource Manager service connection
name. The connection should use workload identity federation and be scoped to
resource group `ai26s-team-g`.

## Making them run on pull requests

This is the part that is easy to miss. **Azure Repos does not support the `pr:`
trigger in YAML** - it is a GitHub/Bitbucket feature and is silently ignored here.
Both files set `pr: none` so it is obvious that this is deliberate.

To get PR runs you add a branch policy instead:

**Repos > Branches > `main` > ... > Branch policies > Build Validation > +**

- Build pipeline: `backend-ci`
- Path filter: `/backend/*`
- Trigger: Automatic
- Policy requirement: Required

Repeat with `frontend-ci` and `/frontend/*`. The path filter matters - without it
every frontend PR waits on the backend build and vice versa.

## What the backend checks actually catch

The two custom checks are not busywork, they are both bugs we have already hit:

- **App imports** runs with no Cosmos reachable. The client is built on first use
  rather than at import, so this catches "a fresh clone does not start" without
  needing a database. That has broken `main` twice before.
- **`scripts/check_documents.py`** builds one of every document shape and checks the
  field names. A shape can import perfectly and still write the wrong keys, and every
  part of the app has to agree on them.

## Things deliberately left out

- **Tests.** `tests/` runs locally with `pytest` and needs no database. Worth adding as a step.
- **`ruff format --check`.** Enabling it today would reformat 11 files in one go.
  Worth doing as its own PR so the diff is reviewable, rather than hiding it in here.
- **Anything against a real Cosmos.** The emulator takes minutes to start and is not
  worth it per build. The shape check covers what would otherwise be caught late.
- **Caching.** Both jobs are fast enough that pip/npm caching is not worth the extra
  moving parts yet.
- **Deployment from CI.** CI remains safe to use as PR build validation. The
  separate deployment definitions run only when their path reaches `main`.

## Production deployment

The deployment definitions target these Linux Code App Services:

| Component | App Service | Runtime |
|---|---|---|
| Frontend | `groupg` | Node.js 22 LTS |
| Backend | `groubg` | Python 3.12 |

They query Azure for each app's real `defaultHostName`. The frontend build receives
the backend URL through `NEXT_PUBLIC_API_BASE_URL`, and the backend receives the
frontend URL through `ALLOWED_ORIGINS`; no hostname is guessed or hardcoded.

The frontend is built as a Next.js standalone server on the pipeline agent and
deployed with `node server.js`. App Service remote builds are disabled so Oryx
does not reinstall production-only dependencies and omit Tailwind or other
build-time packages.

The backend pipeline configures versionless Key Vault references for
`cosmosdb-secret`, `storagekey`, and `gpt5-key`. Enable the `groubg` system-assigned
managed identity and grant it **Key Vault Secrets User** on `groubg-kv`. It also
starts the backend App Service and waits for the `Running` state before ZIP Deploy,
preventing Kudu's `Site Disabled` response when the app was stopped.

Backend deployments clean the previous `wwwroot` through Kudu's VFS API before
the Azure Web App task starts Oryx. The cleanup uses the service connection's
App Service audience token, so SCM basic publishing authentication can remain
disabled. Linux installs the official CPU-only PyTorch wheel, avoiding the
multi-gigabyte Triton/GPU stack that exceeds App Service deployment storage. If
ZIP Deploy fails, the pipeline prints Kudu's deployment log automatically. It
also verifies that every Key Vault reference resolves before deployment and
prints recent container logs when startup health fails.

Azure Repos YAML cannot distinguish a merged PR from a direct push to `main`.
To guarantee deploys only happen after merges, deny direct pushes to `main` and
require PRs through branch security and policies. The path filters then ensure a
frontend-only merge deploys only the frontend and a backend-only merge deploys
only the backend.

## Local equivalents

Everything CI runs, you can run yourself:

```bash
# backend
cd backend
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
python -c "from app.main import app"
python scripts/check_documents.py

# frontend
cd frontend
npm ci
npm run lint
npx tsc --noEmit
npm run build
```

Note CI pins **Python 3.12** and **Node 22**. If you are on a different version
locally you can hit problems that CI does not, and the other way round.
