"""Extract structured information from HomeSure RERA documents."""

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from homesure.llm.prompts import load_prompt


class ExtractionResult(BaseModel):
    """Validated information extracted from a source document."""

    model_config = ConfigDict(extra="forbid")

    document_type: str = Field(min_length=1)
    project_name: str | None = None
    promoter_name: str | None = None
    rera_registration_number: str | None = None
    location: str | None = None
    carpet_area: str | None = None
    agreement_value: str | None = None
    important_dates: list[str] = Field(default_factory=list)
    key_obligations: list[str] = Field(default_factory=list)
    source_pages: list[int] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)


def parse_extraction(response: str) -> ExtractionResult:
    """Parse JSON and validate the extracted document information."""
    if not isinstance(response, str) or not response.strip():
        raise ValueError("Extraction response must not be empty")

    try:
        data = json.loads(response)
        return ExtractionResult.model_validate(data)
    except (json.JSONDecodeError, ValidationError, TypeError) as exc:
        raise ValueError("Invalid document extraction response") from exc


async def extract_document(
    gateway: Any,
    document_text: str,
    version: int = 1,
) -> ExtractionResult:
    """Extract structured information, retrying once for invalid output."""
    if not document_text or not document_text.strip():
        raise ValueError("Document text must not be empty")

    prompt = load_prompt("extract", version)

    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": document_text.strip()},
    ]

    for attempt in range(2):
        result = await gateway.generate(
            messages=messages,
            temperature=0,
            max_tokens=2048,
            purpose="extract",
            prompt_version=str(version),
            response_format={"type": "json_object"},
        )

        try:
            content = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("Invalid LLM extraction response") from exc

        try:
            return parse_extraction(content)
        except ValueError:
            if attempt == 1:
                raise

            messages.extend(
                [
                    {"role": "assistant", "content": str(content)},
                    {
                        "role": "user",
                        "content": (
                            "Your previous response was invalid. "
                            "Return a corrected JSON object matching "
                            "the extraction schema exactly. Do not add "
                            "Markdown or explanations."
                        ),
                    },
                ]
            )

    raise ValueError("Document extraction failed")


class LegalSection(BaseModel):
    """A legal provision extracted from a source document."""

    model_config = ConfigDict(extra="forbid")

    section_number: str | None = None
    section_title: str | None = None
    legal_requirement: str = Field(min_length=1)
    applicability: str | None = None
    source_pages: list[int] = Field(default_factory=list)


class LegalExtractionResult(BaseModel):
    """Validated information from a legal reference document."""

    model_config = ConfigDict(extra="forbid")

    document_type: str = Field(min_length=1)
    document_title: str | None = None
    issuing_authority: str | None = None
    important_dates: list[str] = Field(default_factory=list)
    sections: list[LegalSection] = Field(default_factory=list)
    source_pages: list[int] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)


def parse_legal_extraction(response: str) -> LegalExtractionResult:
    """Parse and validate legal extraction JSON."""
    if not isinstance(response, str) or not response.strip():
        raise ValueError("Extraction response must not be empty")

    try:
        data = json.loads(response)
        return LegalExtractionResult.model_validate(data)
    except (json.JSONDecodeError, ValidationError, TypeError) as exc:
        raise ValueError("Invalid legal document extraction response") from exc


async def extract_legal_document(
    gateway: Any,
    document_text: str,
    version: int = 1,
) -> LegalExtractionResult:
    """Extract legal provisions, retrying once for invalid output."""
    if not document_text or not document_text.strip():
        raise ValueError("Document text must not be empty")

    prompt = load_prompt("extract_legal", version)

    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": document_text.strip()},
    ]

    for attempt in range(2):
        result = await gateway.generate(
            messages=messages,
            temperature=0,
            max_tokens=2048,
            purpose="extract_legal",
            prompt_version=str(version),
            response_format={"type": "json_object"},
        )

        try:
            content = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("Invalid LLM extraction response") from exc

        try:
            return parse_legal_extraction(content)
        except ValueError:
            if attempt == 1:
                raise

            messages.extend(
                [
                    {"role": "assistant", "content": str(content)},
                    {
                        "role": "user",
                        "content": (
                            "Your previous response was invalid. "
                            "Return corrected JSON matching the legal "
                            "extraction schema exactly. Do not add "
                            "Markdown or explanations."
                        ),
                    },
                ]
            )

    raise ValueError("Legal document extraction failed")
