from uuid import UUID

from pydantic import BaseModel


class UploadAccepted(BaseModel):
    contract_id: UUID
    # the contract and the version's number, not a UUID
    version_id: str
    version_number: int
    job_id: UUID
    status: str
    file_name: str
    file_size_bytes: int
    file_url: str | None


class DuplicateContract(BaseModel):
    message: str
    contract_id: UUID
    version_id: str


class VersionCandidate(BaseModel):
    """A contract an upload looks like a new version of, before it is stored."""

    contract_id: UUID
    name: str
    next_version: int
    # why it looks that way, said plainly enough to show the reader
    reason: str
    # certain enough to preselect the offer rather than merely raise it
    certain: bool


class VersionCandidateResponse(BaseModel):
    # None is the ordinary answer: most uploads are new contracts
    candidate: VersionCandidate | None = None


class SimilarContract(BaseModel):
    """A contract this one reads like a later draft of."""

    contract_id: UUID
    name: str
    next_version: int
    reason: str


class SimilarContractResponse(BaseModel):
    # None is the ordinary answer: most contracts are not drafts of another
    similar: SimilarContract | None = None
