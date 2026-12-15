import time
from functools import lru_cache

from openai import AzureOpenAI, InternalServerError, OpenAI, RateLimitError

from app.core.config import settings
from app.core.key_vault import get_secret

# Only used for Gemini's free tier - the temporary "high demand" 503 and the
# per-minute rate-limit 429 are both real but transient, so a short retry is
# genuinely more likely to succeed than fail. Kept small: a demo needs
# reliability, not a long silent hang.
_TRANSIENT_RETRY_ATTEMPTS = 2
_TRANSIENT_RETRY_DELAY_SECONDS = 6


# Cached so we only build the client once, not on every call.
# Same pattern as get_client() in cosmos.py and get_key_vault_client() in key_vault.py.
@lru_cache
def get_openai_client() -> OpenAI | AzureOpenAI:
    # Once the training Azure subscription is gone, a personal-account key
    # takes over automatically - no other code needs to change. Gemini is
    # checked first since it has a genuine free tier; falls back to a plain
    # OpenAI key, then to the original Azure path if neither is set.
    if settings.GEMINI_API_KEY:
        return OpenAI(api_key=settings.GEMINI_API_KEY, base_url=settings.GEMINI_BASE_URL)
    if settings.OPENAI_API_KEY:
        return OpenAI(api_key=settings.OPENAI_API_KEY)

    api_key = settings.AZURE_OPENAI_API_KEY or get_secret("gpt5-key")
    return AzureOpenAI(
        api_key=api_key,
        api_version=settings.AZURE_OPENAI_API_VERSION,
        azure_endpoint=settings.AZURE_OPENAI_ENDPOINT,
    )


def _active_model() -> str:
    if settings.GEMINI_API_KEY:
        return settings.GEMINI_MODEL
    if settings.OPENAI_API_KEY:
        return settings.OPENAI_MODEL
    return settings.AZURE_OPENAI_DEPLOYMENT


def get_completion(prompt: str, system_prompt: str | None = None) -> str:
    # "messages" is how chat models expect input: a list of turns.
    # system_prompt sets the AI's behavior/role, if we want one.
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    client = get_openai_client()
    last_err: Exception | None = None
    for attempt in range(_TRANSIENT_RETRY_ATTEMPTS + 1):
        try:
            response = client.chat.completions.create(
                model=_active_model(),
                messages=messages,
                # don't hang forever if Azure is slow, but allow for a big document
                timeout=settings.AZURE_OPENAI_TIMEOUT_SECONDS,
            )
            break
        except (RateLimitError, InternalServerError) as err:
            last_err = err
            if attempt < _TRANSIENT_RETRY_ATTEMPTS:
                time.sleep(_TRANSIENT_RETRY_DELAY_SECONDS)
                continue
            raise RuntimeError(f"OpenAI request failed: {err}") from err
        except Exception as err:
            raise RuntimeError(f"OpenAI request failed: {err}") from err
    else:
        raise RuntimeError(f"OpenAI request failed: {last_err}")

    content = response.choices[0].message.content
    if content is None:
        raise RuntimeError("OpenAI returned an empty response")
    return content
