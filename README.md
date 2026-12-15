# Contract Intelligence Platform

An AI platform that turns dense contracts into clear decisions. Upload a PDF and it extracts and categorizes the clauses, flags risks and missing protections, scores the contract's health, answers questions with page citations, compares versions, and guides approvers through a review.

**Live demo:** [contract-ai-demo.vercel.app](https://contract-ai-demo.vercel.app). Every visitor gets their own private workspace, with no sign-up.

Built by **Team-G** during the **ASAL Technologies AI Software Engineer internship** (Summer 2026).

## Features

- **Upload and processing pipeline:** PDF text extraction, chunking, and `all-MiniLM-L6-v2` embeddings stored for vector search in Azure Cosmos DB
- **Clause intelligence:** clause extraction and categorization, with each clause located on its PDF page
- **Risk detection:** severity levels, plain-language explanations, suggested wording, and missing clauses and protections
- **Health score:** a single score per contract, built from its risks and gaps
- **Ask AI:** retrieval-augmented Q&A with page citations, within one contract or across all of them
- **Compare:** version detection, side-by-side version comparison and comparison reports
- **Deadlines:** extracted dates and notice deadlines, collected in an action center
- **Approval review:** approver decisions on each finding, an audit trail, and a generated PDF approval package

## Architecture

```mermaid
flowchart LR
    UI["Next.js frontend<br/>(Vercel)"] -->|REST| API["FastAPI backend<br/>(Railway)"]
    API --> DB[("Azure Cosmos DB<br/>contracts + chunks<br/>vector index")]
    API --> FS["File storage<br/>(local volume / Azure Blob)"]
    API --> EMB["sentence-transformers<br/>embeddings"]
    API --> LLM["LLM via OpenAI-compatible API<br/>(Azure OpenAI / Gemini)"]
```

Both Cosmos containers are partitioned by `organizationId`, so every organization's data stays separate.

## Tech stack

| Layer | Tools |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic, pdfplumber, sentence-transformers, ReportLab |
| Data | Azure Cosmos DB (NoSQL + vector search), Azure Blob Storage, Azure Key Vault |
| AI | LLM through an OpenAI-compatible client: Azure OpenAI during the internship, Gemini in the public deployment |
| Frontend | Next.js 14, TypeScript, MUI, Tailwind CSS, react-pdf |
| Quality and delivery | 900+ pytest tests, ruff, Docker (Cosmos emulator), Azure Pipelines CI/CD, Railway, Vercel |

## My role (Aya Fares)

- Set up the backend foundation: the FastAPI skeleton, the data models and the Docker-based local environment, including the migrations used before the team moved from PostgreSQL to Cosmos DB
- Owned the contract list feature end to end: the list API (paging, sorting, organization scoping), search and filters, and the list page with debounced search, filter dropdowns, pagination and URL-driven state
- Built the Azure Key Vault and Azure OpenAI clients and the processing-status polling
- Worked on the approval review experience, and presented the Approver Dashboard in the final demo
- After the internship, deployed the platform publicly (Railway, Vercel, Cosmos DB), moved the AI calls to Gemini, and added a private workspace for each visitor

## Team

| Member | Focus |
|---|---|
| Mohammad Abu Hijleh | Upload, storage and processing pipeline |
| Abd Alrahman Remawi | Ask AI chat with citations |
| Nagham Massis | Contract detail page, UI/UX design and design tokens |
| Yazan Assi | Data access layer, contract detail API, health score |
| Zaina Abdalhaq | Text extraction, chunking, embeddings, dashboard |
| Aya Fares | Backend setup, contract list feature, Azure clients, public deployment |

Mentored by Omar Dalal and Ala'aldin Odeh.

## Repository layout

- `backend/`: FastAPI and Azure Cosmos DB ([backend/README.md](backend/README.md) covers the document shapes, file storage, reprocessing and data rules)
- `frontend/`: Next.js app
- `azure-pipelines/`: CI and App Service deployment for both

## Run it locally

You need Docker Desktop, Python 3.12 and Node 20.

### Backend

```
cd backend
copy .env.example .env
docker compose up -d
```

That starts the Cosmos emulator. A cold start takes a few minutes, so wait until `docker compose ps` reports it healthy. Then:

```
python -m venv venv
venv\Scripts\Activate
pip install -r requirements.txt

python scripts/seed.py
uvicorn app.main:app --reload
```

The database and its containers are created on startup, so there are no migrations to run. `seed.py` adds the demo organization and two demo users. The API runs on http://127.0.0.1:8000, with interactive docs at http://127.0.0.1:8000/docs.

The AI features need an LLM key in `backend/.env`: either `GEMINI_API_KEY`, or the `AZURE_OPENAI_*` values.

### Frontend

```
cd frontend
npm ci
npm run dev
```

Then open http://localhost:3000. The frontend expects the API on port 8000. If the API runs elsewhere, set the address in `frontend/.env.local`:

```
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8010
```

### Load the sample contracts

Seven public sample contracts are included in `backend/tests/fixtures/contracts`. With the emulator up and `seed.py` already run:

```
python scripts/load_test_contracts.py
```

They go through the same upload and processing pipeline as a real upload. One of them is a scanned PDF and is meant to fail, so there is a failed contract to build against.

### Troubleshooting

- **Everything disappeared after a restart:** the emulator does not keep data. Run `scripts/seed.py` again, and `scripts/load_test_contracts.py` if you want the sample contracts back.
- **Port 8000 is taken:** start the API with `uvicorn app.main:app --reload --port 8010` and point the frontend at it.
- **The first upload is slow:** the embedding model is downloaded once, then cached.
- **The emulator behaves oddly:** rebuild it with `docker compose down -v` and then `docker compose up -d`.
- **`npm run dev` cannot find a module under a path that looks cut in half:** npm breaks when the repo's folder name has a space or a non-English character. Clone it somewhere plain like `C:\dev\contract-intelligence-platform`.
