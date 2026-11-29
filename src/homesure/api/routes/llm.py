"""LLM chat and usage API routes."""

import time
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from homesure.api.deps import get_db_session
from homesure.db.models import LLMCall

router = APIRouter(tags=["llm"])


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=1024, ge=1, le=8192)
    stream: bool = False


@router.post("/v1/chat")
async def chat(
    payload: ChatRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
):
    """Generate an LLM response and record usage and latency."""
    gateway = request.app.state.llm_gateway
    messages = [message.model_dump() for message in payload.messages]

    start_time = time.perf_counter()

    if payload.stream:

        async def generate() -> AsyncIterator[str]:
            try:
                async for content in gateway.stream(
                    messages,
                    temperature=payload.temperature,
                    max_tokens=payload.max_tokens,
                ):
                    yield f"data: {content}\n\n"
                yield "data: [DONE]\n\n"
            except RuntimeError:
                yield "event: error\ndata: LLM providers unavailable\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
        )

    try:
        result = await gateway.generate(
            messages,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
        )

        latency_ms = int((time.perf_counter() - start_time) * 1000)
        usage_data = result.get("usage", {})
        provider_name = result.get("provider", "unknown")
        provider_config = gateway.providers.get(provider_name, {})

        db.add(
            LLMCall(
                provider=provider_name,
                model=provider_config.get("model", "unknown"),
                status="ok",
                prompt_tokens=usage_data.get("prompt_tokens", 0),
                completion_tokens=usage_data.get("completion_tokens", 0),
                latency_ms=latency_ms,
            )
        )
        await db.commit()

        return result

    except RuntimeError as exc:
        latency_ms = int((time.perf_counter() - start_time) * 1000)

        db.add(
            LLMCall(
                provider="unknown",
                model="unknown",
                status="error",
                prompt_tokens=0,
                completion_tokens=0,
                latency_ms=latency_ms,
            )
        )
        await db.commit()

        raise HTTPException(
            status_code=503,
            detail="All LLM providers are unavailable",
        ) from exc


@router.get("/v1/usage")
async def usage(request: Request) -> dict:
    """Return LLM usage totals."""
    return request.app.state.llm_gateway.get_usage()


@router.get("/v1/llm/status")
async def llm_status(request: Request) -> dict:
    """Return the status of configured LLM providers."""
    gateway = request.app.state.llm_gateway

    return {
        "providers": [
            {
                "name": name,
                "model": provider["model"],
                "configured": bool(provider["key"]),
                "breaker_state": gateway.breakers[name].state,
            }
            for name, provider in gateway.providers.items()
        ]
    }
