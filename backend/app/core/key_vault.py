
from functools import lru_cache

from azure.core.exceptions import ResourceNotFoundError
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

from app.core.config import settings


@lru_cache
def get_key_vault_client() -> SecretClient:
    """The Key Vault client. Built on first use, same pattern as get_client() in cosmos.py."""
    credential = DefaultAzureCredential()
    return SecretClient(vault_url=settings.KEY_VAULT_URL, credential=credential)


def get_secret(secret_name: str) -> str:
    """Fetch a secret's current value by name from the vault.

    Raises ValueError with a clear message if the secret doesn't exist,
    instead of letting the raw Azure SDK exception surface.
    """
    client = get_key_vault_client()
    try:
        secret = client.get_secret(secret_name)
    except ResourceNotFoundError:
        raise ValueError(f"Secret '{secret_name}' was not found in the key vault") from None
    return secret.value

