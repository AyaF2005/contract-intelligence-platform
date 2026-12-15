import pytest

from app.core import openai_client
from app.core.openai_client import get_completion


class FakeClient:
    """Stands in for AzureOpenAI. Records the last call, returns a fixed answer or raises an error."""

    def __init__(self, content=None, error=None):
        self.last_call = None
        self._content = content
        self._error = error
        self.chat = self  # so client.chat.completions.create(...) works
        self.completions = self

    def create(self, **kwargs):
        self.last_call = kwargs
        if self._error:
            raise self._error
        message = type("Message", (), {"content": self._content})()
        choice = type("Choice", (), {"message": message})()
        return type("Response", (), {"choices": [choice]})()


def test_returns_the_ai_response(monkeypatch):
    fake = FakeClient(content="Hello there")
    monkeypatch.setattr(openai_client, "get_openai_client", lambda: fake)

    assert get_completion("hi") == "Hello there"


def test_no_system_prompt_means_only_a_user_message(monkeypatch):
    fake = FakeClient(content="ok")
    monkeypatch.setattr(openai_client, "get_openai_client", lambda: fake)

    get_completion("hi")

    assert fake.last_call["messages"] == [{"role": "user", "content": "hi"}]


def test_a_system_prompt_becomes_its_own_message_first(monkeypatch):
    fake = FakeClient(content="ok")
    monkeypatch.setattr(openai_client, "get_openai_client", lambda: fake)

    get_completion("What's the weather?", system_prompt="Be brief.")

    assert fake.last_call["messages"] == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "What's the weather?"},
    ]


def test_a_failed_request_raises_a_clean_error(monkeypatch):
    fake = FakeClient(error=ConnectionError("network down"))
    monkeypatch.setattr(openai_client, "get_openai_client", lambda: fake)

    with pytest.raises(RuntimeError, match="OpenAI request failed"):
        get_completion("hi")


def test_an_empty_response_raises_a_clean_error(monkeypatch):
    fake = FakeClient(content=None)
    monkeypatch.setattr(openai_client, "get_openai_client", lambda: fake)

    with pytest.raises(RuntimeError, match="empty response"):
        get_completion("hi")
        