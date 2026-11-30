"""LLM gateway with provider fallback, retries, and circuit breakers."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx


@dataclass
class CircuitBreaker:
    """Track failures and temporarily stop calls to an unhealthy provider."""

    failure_threshold: int = 3
    recovery_seconds: float = 30.0
    failures: int = 0
    opened_at: float | None = None

    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        if time.monotonic() - self.opened_at >= self.recovery_seconds:
            return "half_open"
        return "open"

    def allow_request(self) -> bool:
        return self.state != "open"

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = time.monotonic()


class LLMGateway:
    """Call OpenAI-compatible LLM providers with fallback and retry."""

    def __init__(self, settings, client: httpx.AsyncClient | None = None):
        self.settings = settings
        self.client = client or httpx.AsyncClient(timeout=settings.llm_timeout_seconds)
        self._owns_client = client is None

        self.providers = {
            "gemini": {
                "key": settings.gemini_api_key,
                "model": settings.llm_primary_model,
                "base_url": settings.llm_primary_base_url,
            },
            "groq": {
                "key": settings.groq_api_key,
                "model": settings.llm_fallback_model,
                "base_url": settings.llm_fallback_base_url,
            },
        }

        self.breakers = {name: CircuitBreaker() for name in self.providers}

        self.usage = {
            "requests": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }

    async def close(self) -> None:
        """Close the HTTP client when the gateway owns it."""
        if self._owns_client:
            await self.client.aclose()

    async def generate(
        self,
        messages: list[dict],
        temperature: float = 0.2,
        max_tokens: int = 1024,
        purpose: str = "chat",
        prompt_version: str | None = None,
        response_format: dict | None = None,
    ) -> dict:
        """Generate a response, trying the fallback provider if needed."""
        self.usage["requests"] += 1

        for name, provider in self.providers.items():
            breaker = self.breakers[name]

            if not provider["key"] or not breaker.allow_request():
                continue

            for attempt in range(2):
                try:
                    payload = {
                        "model": provider["model"],
                        "messages": messages,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                    }

                    if response_format is not None:
                        payload["response_format"] = response_format

                    response = await self.client.post(
                        f"{provider['base_url'].rstrip('/')}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {provider['key']}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                    response.raise_for_status()
                    result = response.json()

                    breaker.record_success()
                    self.usage["successful_requests"] += 1
                    self.usage["prompt_tokens"] += result.get("usage", {}).get("prompt_tokens", 0)
                    self.usage["completion_tokens"] += result.get("usage", {}).get(
                        "completion_tokens", 0
                    )

                    result["provider"] = name
                    return result

                except (httpx.HTTPError, ValueError):
                    breaker.record_failure()
                    if attempt == 0:
                        await asyncio.sleep(0.2)

        self.usage["failed_requests"] += 1
        raise RuntimeError("All configured LLM providers failed")

    async def stream(
        self,
        messages: list[dict],
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> AsyncIterator[str]:
        """Stream response text from the first available healthy provider."""
        self.usage["requests"] += 1

        for name, provider in self.providers.items():
            breaker = self.breakers[name]

            if not provider["key"] or not breaker.allow_request():
                continue

            try:
                async with self.client.stream(
                    "POST",
                    f"{provider['base_url'].rstrip('/')}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {provider['key']}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": provider["model"],
                        "messages": messages,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                        "stream": True,
                    },
                ) as response:
                    response.raise_for_status()

                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue

                        data = line[5:].strip()

                        if data == "[DONE]":
                            breaker.record_success()
                            self.usage["successful_requests"] += 1
                            return

                        try:
                            chunk = json.loads(data)
                            content = chunk.get("choices", [{}])[0].get("delta", {}).get("content")

                            if content:
                                yield content

                        except (ValueError, IndexError, KeyError):
                            continue

            except (httpx.HTTPError, ValueError):
                breaker.record_failure()
                continue

        self.usage["failed_requests"] += 1
        raise RuntimeError("All configured LLM providers failed")

    def get_usage(self) -> dict:
        """Return process-local usage totals."""
        return dict(self.usage)
