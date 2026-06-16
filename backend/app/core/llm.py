"""LLM factory. Returns a LangChain chat model bound to a structured-output schema.

Keeping this in one place means agents never import a provider directly — switch
between Anthropic, OpenAI and the offline mock (or add Azure/Bedrock) here
without touching agents. ``LLM_PROVIDER=mock`` runs the whole pipeline with
deterministic, no-cost outputs (see app/core/mock_llm.py).
"""
from typing import Type, TypeVar

from pydantic import BaseModel

from app.core.config import get_settings

T = TypeVar("T", bound=BaseModel)


def _base_model(model_name: str):
    settings = get_settings()
    if settings.llm_provider == "mock":
        # Should never reach here: structured_llm short-circuits to the mock
        # provider before constructing a base model. Guard anyway.
        raise ValueError("mock provider does not build a base chat model")
    if settings.llm_provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=model_name,
            temperature=settings.llm_temperature,
            api_key=settings.anthropic_api_key,
            max_tokens=2000,
        )
    elif settings.llm_provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model_name,
            temperature=settings.llm_temperature,
            api_key=settings.openai_api_key,
        )
    raise ValueError(f"Unknown llm_provider: {settings.llm_provider}")


def structured_llm(schema: Type[T], *, reasoning: bool = True):
    """Return a model that emits an instance of `schema`.

    reasoning=True picks the stronger model (match/score/report/interview),
    reasoning=False picks the cheaper parser model.
    """
    settings = get_settings()
    if settings.llm_provider == "mock":
        # Fully offline: deterministic, schema-valid outputs, no network calls.
        from app.core.mock_llm import mock_structured_llm

        return mock_structured_llm(schema, reasoning=reasoning)
    model_name = settings.reasoning_model if reasoning else settings.parser_model
    return _base_model(model_name).with_structured_output(schema)


def chat_model():
    """Return a plain (free-text) chat model for the recruiter assistant.

    Unlike ``structured_llm`` this returns un-parsed text. Mock mode never builds
    a model — callers route to ``app.core.mock_llm.mock_chat_answer`` instead — so
    this is only reached for the real providers.
    """
    settings = get_settings()
    if settings.llm_provider == "mock":
        raise ValueError("chat_model() must not be called in mock mode")
    return _base_model(settings.reasoning_model)
