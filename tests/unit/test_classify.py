"""Unit tests for the HomeSure question classifier."""

import pytest

from homesure.llm.classify import classify_question, parse_category


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ("docs", "docs"),
        ("PERSONAL", "personal"),
        ("off_topic", "off_topic"),
        ("  docs  ", "docs"),
    ],
)
def test_parse_category_valid(response, expected):
    assert parse_category(response) == expected


@pytest.mark.parametrize(
    "response",
    ["", "unknown", "documents", "docs personal"],
)
def test_parse_category_invalid(response):
    with pytest.raises(ValueError):
        parse_category(response)


@pytest.mark.asyncio
async def test_classify_question_returns_category():
    class FakeGateway:
        async def generate(self, **kwargs):
            assert kwargs["purpose"] == "classify"
            assert kwargs["temperature"] == 0
            assert kwargs["max_tokens"] == 256
            assert kwargs["prompt_version"] == "2"
            return {"choices": [{"message": {"content": "docs"}}]}

    result = await classify_question(
        FakeGateway(),
        "What is carpet area under RERA?",
    )
    assert result == "docs"


@pytest.mark.asyncio
async def test_classify_question_rejects_empty_question():
    class FakeGateway:
        async def generate(self, **kwargs):
            raise AssertionError("Gateway should not be called")

    with pytest.raises(ValueError, match="must not be empty"):
        await classify_question(FakeGateway(), "  ")


@pytest.mark.asyncio
async def test_classify_question_rejects_invalid_response():
    class FakeGateway:
        async def generate(self, **kwargs):
            return {"choices": [{"message": {"content": "unknown"}}]}

    with pytest.raises(ValueError, match="Invalid question category"):
        await classify_question(FakeGateway(), "What is RERA?")


@pytest.mark.asyncio
async def test_classify_question_rejects_malformed_response():
    class FakeGateway:
        async def generate(self, **kwargs):
            return {}

    with pytest.raises(ValueError, match="Invalid LLM classifier response"):
        await classify_question(FakeGateway(), "What is RERA?")
