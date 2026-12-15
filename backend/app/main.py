from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import (
    CORSMiddleware,
)

from app.api.routes import (
    approval_review,
    contract_intelligence,
    contracts,
    files,
    finding_reviews,
    health_scores,
)
from app.core.config import settings
from app.core.cosmos import (
    create_database_and_containers,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_database_and_containers()
    yield


app = FastAPI(
    title="Contract Intelligence Platform API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=(settings.ALLOWED_ORIGINS.split(",")),
    # A wildcard origin and allow_credentials=True are mutually exclusive
    # per the CORS spec - browsers refuse to honor that combination, and
    # FastAPI correctly omits the header entirely rather than violate it.
    # The app authenticates via the X-Visitor-Id header, not cookies, so
    # credentialed requests were never actually needed here.
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

app.include_router(
    contract_intelligence.router,
    prefix="/api/contracts",
    tags=["Contract Intelligence"],
)
app.include_router(
    contracts.router,
    prefix="/api/contracts",
    tags=["Contracts"],
)

app.include_router(
    finding_reviews.router,
    prefix="/api/contracts",
    tags=["Risk Findings"],
)

app.include_router(
    health_scores.router,
    prefix="/api/contracts",
    tags=["Health Score"],
)

app.include_router(
    approval_review.router,
    prefix="/api/contracts",
    tags=["Approval Review"],
)

app.include_router(
    files.router,
    prefix="/api/files",
    tags=["Files"],
)


@app.get("/")
def root():
    return {"message": ("Contract Intelligence Platform API is running")}
