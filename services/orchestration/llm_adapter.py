"""Provider-agnostic LLM adapter (OpenAI-compatible / vLLM / Ollama).

Never leaks secrets into prompts or logs. Defaults to disabled when
``llm_enabled=False``.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from packages.common.errors import LLMUnavailable
from packages.common.redact import redact_text
from packages.common.settings import Settings
from packages.schemas.decision import LLMModelInfo, LLMUsage


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model_info: LLMModelInfo
    usage: LLMUsage


class LLMPort(Protocol):
    async def complete_json(self, *, system_prompt: str, user_prompt: str) -> LLMResponse: ...


class OpenAICompatibleLLMAdapter:
    """Calls any OpenAI-compatible ``/chat/completions`` endpoint (vLLM, Ollama, NIM, OpenAI)."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    async def complete_json(self, *, system_prompt: str, user_prompt: str) -> LLMResponse:
        if not self._settings.llm_enabled:
            raise LLMUnavailable("LLM_ENABLED is false")
        if not self._settings.llm_base_url or not self._settings.llm_model:
            raise LLMUnavailable("LLM_BASE_URL or LLM_MODEL is not configured")

        base_url = self._settings.llm_base_url.rstrip("/")
        url = f"{base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self._settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self._settings.llm_api_key.get_secret_value()}"

        payload: dict = {
            "model": self._settings.llm_model,
            "temperature": self._settings.llm_temperature,
            "max_tokens": self._settings.llm_max_output_tokens,
            "messages": [
                {"role": "system", "content": redact_text(system_prompt)},
                {"role": "user", "content": redact_text(user_prompt)},
            ],
        }
        if "nvidia" not in base_url.lower():
            payload["response_format"] = {"type": "json_object"}
        else:
            payload["chat_template_kwargs"] = {"enable_thinking": False}

        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(
                timeout=self._settings.llm_timeout_seconds,
                transport=self._transport,
            ) as client:
                resp = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMUnavailable("LLM request timed out") from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailable(f"LLM HTTP error: {type(exc).__name__}") from exc

        latency_ms = (time.monotonic() - t0) * 1000.0
        if resp.status_code in (429, 503) or resp.status_code >= 500:
            raise LLMUnavailable(f"LLM upstream returned HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise LLMUnavailable(f"LLM request rejected HTTP {resp.status_code}")

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise LLMUnavailable("LLM returned empty choices")
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if not content or not isinstance(content, str):
            raise LLMUnavailable("LLM returned empty or null message content")
        u = data.get("usage") or {}
        usage = LLMUsage(
            prompt_tokens=u.get("prompt_tokens"),
            completion_tokens=u.get("completion_tokens"),
            total_tokens=u.get("total_tokens"),
            latency_ms=round(latency_ms, 2),
            http_status=resp.status_code,
        )
        info = LLMModelInfo(
            provider=self._settings.llm_provider or "openai-compatible",
            model=self._settings.llm_model,
            base_url=base_url,
            temperature=self._settings.llm_temperature,
            prompt_template_version="decision-v1",
        )
        return LLMResponse(content=content, model_info=info, usage=usage)
