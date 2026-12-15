from uuid import UUID

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: str = "Contract Intelligence Platform"
    ENV: str = "development"
    DEVELOPMENT_ORGANIZATION_ID: UUID = UUID(
        "00000000-0000-0000-0000-000000000001"
    )
    # the emulator key is public, it is the same on every machine
    COSMOS_ENDPOINT: str = "https://localhost:8081"
    COSMOS_KEY: str = (
        "C2y6yDjf5/R+ob0N8A7Cgv30VRDJIWEHLM+4QDU5DE2nQ9nDuVTqobD4b8mGGyPMbIZnqyMsEcaGQy67XIw/Jw=="
    )
    COSMOS_CONNECTION_STRING: str = ""
    COSMOS_DATABASE: str = "contract_platform"
    UPLOAD_DIR: str = "./uploads"
    ALLOWED_ORIGINS: str = "http://localhost:3000"

    # local keeps files in UPLOAD_DIR, azure_blob needs the two below
    STORAGE_BACKEND: str = "local"
    AZURE_STORAGE_CONNECTION_STRING: str = ""
    AZURE_STORAGE_CONTAINER: str = "contracts"
    KEY_VAULT_URL: str = "https://groubg-kv.vault.azure.net/"
    AZURE_OPENAI_API_KEY: str = ""
    AZURE_OPENAI_ENDPOINT: str = "https://ai26s-master-service.openai.azure.com/"
    AZURE_OPENAI_DEPLOYMENT: str = "gpt-5.4-mini"
    AZURE_OPENAI_API_VERSION: str = "2024-10-21"
    # a whole-contract extraction call on a 30+ page document needs well over
    # the old hard-coded 30s
    AZURE_OPENAI_TIMEOUT_SECONDS: int = 120

    # Standard OpenAI (platform.openai.com) - used once the training Azure
    # subscription is no longer available. Set OPENAI_API_KEY in .env to
    # switch the app over automatically.
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    # Google Gemini, called through its OpenAI-compatible endpoint - no new
    # SDK needed, just a different base_url and key. Set GEMINI_API_KEY in
    # .env to use this (checked before the plain OpenAI key above).
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.1-flash-lite"
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai/"

settings = Settings()
