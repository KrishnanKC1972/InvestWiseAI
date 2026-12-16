from __future__ import annotations

from app.agents import llm


def test_error_classification():
    assert llm._error_kind(429)[0] == "quota"
    assert llm._error_kind(401)[0] == "auth"
    assert llm._error_kind(403)[0] == "auth"
    assert llm._error_kind(400)[0] == "bad_request"
    assert llm._error_kind(503)[0] == "server"
    assert llm._error_kind(None, Exception("network"))[0] == "network"


def test_generate_returns_none_when_disabled():
    # conftest configures LLM_PRIMARY_PROVIDER=none.
    assert llm.generate("system", "user") is None


def test_provider_fallback_chain(monkeypatch):
    settings = llm.settings
    keys = [
        "llm_provider", "llm_primary_provider", "llm_enable_fallback",
        "llm_fallback_order", "google_api_key", "groq_api_key", "llm_max_retries",
    ]
    original = {key: getattr(settings, key) for key in keys}
    calls: list[str] = []
    try:
        object.__setattr__(settings, "llm_provider", "gemini")
        object.__setattr__(settings, "llm_primary_provider", "gemini")
        object.__setattr__(settings, "llm_enable_fallback", True)
        object.__setattr__(settings, "llm_fallback_order", ["groq"])
        object.__setattr__(settings, "google_api_key", "gemini-key")
        object.__setattr__(settings, "groq_api_key", "groq-key")
        object.__setattr__(settings, "llm_max_retries", 0)

        def gemini_fail(model, system, user):
            calls.append("gemini")
            raise llm.ProviderError("gemini outage", kind="server", retryable=False)

        def groq_ok(provider, model, system, user):
            calls.append(provider)
            return "fallback answer"

        monkeypatch.setattr(llm, "_gemini_call", gemini_fail)
        monkeypatch.setattr(llm, "_openai_compatible_call", groq_ok)

        result = llm.generate("system", "user")
        assert result is not None
        assert result.text == "fallback answer"
        assert result.provider == "groq"
        assert calls == ["gemini", "groq"]
        assert result.attempts
    finally:
        for key, value in original.items():
            object.__setattr__(settings, key, value)


def test_no_fallback_on_auth_error_by_default(monkeypatch):
    settings = llm.settings
    keys = [
        "llm_provider", "llm_primary_provider", "llm_enable_fallback",
        "llm_fallback_order", "google_api_key", "groq_api_key", "llm_max_retries",
        "llm_fallback_on_auth_error",
    ]
    original = {key: getattr(settings, key) for key in keys}
    calls: list[str] = []
    try:
        object.__setattr__(settings, "llm_provider", "gemini")
        object.__setattr__(settings, "llm_primary_provider", "gemini")
        object.__setattr__(settings, "llm_enable_fallback", True)
        object.__setattr__(settings, "llm_fallback_order", ["groq"])
        object.__setattr__(settings, "google_api_key", "gemini-key")
        object.__setattr__(settings, "groq_api_key", "groq-key")
        object.__setattr__(settings, "llm_max_retries", 0)
        object.__setattr__(settings, "llm_fallback_on_auth_error", False)

        def gemini_auth(model, system, user):
            calls.append("gemini")
            raise llm.ProviderError("bad key", kind="auth", retryable=False)

        def groq_ok(provider, model, system, user):
            calls.append(provider)
            return "should not happen"

        monkeypatch.setattr(llm, "_gemini_call", gemini_auth)
        monkeypatch.setattr(llm, "_openai_compatible_call", groq_ok)

        result = llm.generate("system", "user")
        assert result is not None
        assert result.text is None
        assert result.error_kind == "auth"
        assert calls == ["gemini"]
    finally:
        for key, value in original.items():
            object.__setattr__(settings, key, value)
