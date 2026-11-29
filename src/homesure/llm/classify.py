"""Classify HomeSure questions into docs, personal, or off_topic."""

from typing import Literal

from homesure.llm.prompts import load_prompt

QuestionCategory = Literal["docs", "personal", "off_topic"]

VALID_CATEGORIES = {"docs", "personal", "off_topic"}


def parse_category(response: str) -> QuestionCategory:
    """Validate and normalize a classifier response."""
    category = response.strip().lower()

    if category not in VALID_CATEGORIES:
        raise ValueError(f"Invalid question category: {response!r}")

    return category  # type: ignore[return-value]


async def classify_question(
    gateway,
    question: str,
    version: int = 2,
) -> QuestionCategory:
    """Classify a question using the selected versioned prompt."""
    if not question or not question.strip():
        raise ValueError("Question must not be empty")

    prompt = load_prompt("classify", version)
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": question.strip()},
    ]

    result = await gateway.generate(
        messages=messages,
        temperature=0,
        max_tokens=256,
        purpose="classify",
        prompt_version=str(version),
    )

    try:
        content = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Invalid LLM classifier response") from exc

    if not isinstance(content, str):
        raise ValueError("Classifier response content must be text")

    return parse_category(content)
