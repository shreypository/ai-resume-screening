"""Startup configuration validation (fail-fast)."""
import pytest

from app.core.config import Settings
from app.core.exceptions import ConfigurationError


def test_valid_with_anthropic_key():
    Settings(database_url="x", anthropic_api_key="k", openai_api_key="").assert_valid()


def test_valid_with_openai_key():
    Settings(
        database_url="x", llm_provider="openai",
        anthropic_api_key="", openai_api_key="k",
    ).assert_valid()


def test_missing_all_keys_fails():
    # Pin provider so an ambient .env (e.g. LLM_PROVIDER=mock) can't relax the
    # key requirement this test is asserting.
    s = Settings(database_url="x", llm_provider="anthropic",
                 anthropic_api_key="", openai_api_key="")
    with pytest.raises(ConfigurationError) as exc:
        s.assert_valid()
    assert "ANTHROPIC_API_KEY" in str(exc.value)


def test_missing_database_url_fails():
    s = Settings(database_url="", anthropic_api_key="k")
    with pytest.raises(ConfigurationError) as exc:
        s.assert_valid()
    assert "DATABASE_URL" in str(exc.value)


def test_missing_everything_lists_all():
    s = Settings(database_url="", llm_provider="anthropic",
                 anthropic_api_key="", openai_api_key="")
    with pytest.raises(ConfigurationError) as exc:
        s.assert_valid()
    msg = str(exc.value)
    assert "DATABASE_URL" in msg
    assert "ANTHROPIC_API_KEY" in msg
