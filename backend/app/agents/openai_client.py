"""
Thin OpenAI API wrapper with cost guardrails, timeout, and graceful configuration errors.
"""

from typing import Any, Optional

from app.core.config import get_settings

settings = get_settings()


class AIConfigurationError(RuntimeError):
    """Raised honestly when OPENAI_API_KEY is not configured."""


def get_openai_client():
    if not settings.openai_configured:
        raise AIConfigurationError(
            "OpenAI API key is not configured. Set OPENAI_API_KEY in the backend .env file to enable AI reasoning."
        )
    from openai import OpenAI

    return OpenAI(
        api_key=settings.OPENAI_API_KEY,
        timeout=settings.OPENAI_TIMEOUT_SECONDS,
        max_retries=1,
    )


def call_openai_chat(
    messages: list[dict[str, Any]],
    json_mode: bool = False,
    max_tokens: Optional[int] = None,
    temperature: float = 0.2,
) -> str:
    client = get_openai_client()
    kwargs: dict[str, Any] = {
        "model": settings.OPENAI_MODEL,
        "messages": messages,
        "max_tokens": max_tokens or settings.OPENAI_MAX_TOKENS,
        "temperature": temperature,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    response = client.chat.completions.create(**kwargs)
    return response.choices[0].message.content or ""
