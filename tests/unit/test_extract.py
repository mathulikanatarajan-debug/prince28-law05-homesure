import asyncio

import pytest

from homesure.llm.extract import (
    ExtractionResult,
    LegalExtractionResult,
    extract_document,
    extract_legal_document,
    parse_extraction,
    parse_legal_extraction,
)

VALID_RESPONSE = """
{
    "document_type": "RERA Agreement",
    "project_name": "Green Valley",
    "promoter_name": "ABC Developers",
    "rera_registration_number": "TN/01/Building/0001/2025",
    "location": "Chennai, Tamil Nadu",
    "carpet_area": "1200 sq.ft",
    "agreement_value": "7500000 INR",
    "important_dates": ["2025-01-15"],
    "key_obligations": ["Promoter must complete the project"],
    "source_pages": [1, 2],
    "confidence": 0.95
}
"""

VALID_LEGAL_RESPONSE = """
{
    "document_type": "Act",
    "document_title": "Real Estate (Regulation and Development) Act, 2016",
    "issuing_authority": "Government of India",
    "important_dates": ["2016-03-25"],
    "sections": [
        {
            "section_number": "Section 13",
            "section_title": "No deposit or advance to be taken",
            "legal_requirement": "Sign agreement before collecting over ten percent.",
            "applicability": "Promoters and allottees",
            "source_pages": [12]
        }
    ],
    "source_pages": [12],
    "confidence": 0.98
}
"""


class FakeGateway:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        content = self.responses.pop(0)

        return {
            "choices": [
                {
                    "message": {
                        "content": content,
                    }
                }
            ]
        }


# Property extraction tests


def test_parse_valid_extraction():
    result = parse_extraction(VALID_RESPONSE)

    assert isinstance(result, ExtractionResult)
    assert result.project_name == "Green Valley"
    assert result.carpet_area == "1200 sq.ft"
    assert result.source_pages == [1, 2]
    assert result.confidence == 0.95


def test_parse_extraction_rejects_invalid_json():
    with pytest.raises(ValueError, match="Invalid document extraction"):
        parse_extraction("not valid json")


def test_parse_extraction_rejects_invalid_confidence():
    invalid = VALID_RESPONSE.replace('"confidence": 0.95', '"confidence": 2')

    with pytest.raises(ValueError, match="Invalid document extraction"):
        parse_extraction(invalid)


def test_parse_extraction_rejects_extra_fields():
    invalid = VALID_RESPONSE.replace(
        '"confidence": 0.95',
        '"confidence": 0.95, "invented_field": "value"',
    )

    with pytest.raises(ValueError, match="Invalid document extraction"):
        parse_extraction(invalid)


def test_parse_extraction_rejects_empty_response():
    with pytest.raises(ValueError, match="must not be empty"):
        parse_extraction("")


def test_extract_document_success():
    gateway = FakeGateway([VALID_RESPONSE])

    result = asyncio.run(
        extract_document(
            gateway,
            "Page 1: RERA Agreement for Green Valley.",
        )
    )

    assert result.project_name == "Green Valley"
    assert len(gateway.calls) == 1
    assert gateway.calls[0]["purpose"] == "extract"
    assert gateway.calls[0]["prompt_version"] == "1"
    assert gateway.calls[0]["response_format"] == {"type": "json_object"}


def test_extract_document_retries_invalid_response():
    gateway = FakeGateway(["invalid json", VALID_RESPONSE])

    result = asyncio.run(
        extract_document(
            gateway,
            "Page 1: RERA Agreement for Green Valley.",
        )
    )

    assert result.project_name == "Green Valley"
    assert len(gateway.calls) == 2


def test_extract_document_fails_after_two_invalid_responses():
    gateway = FakeGateway(["invalid", "still invalid"])

    with pytest.raises(ValueError, match="Invalid document extraction"):
        asyncio.run(
            extract_document(
                gateway,
                "Some document text",
            )
        )

    assert len(gateway.calls) == 2


def test_extract_document_rejects_empty_text():
    gateway = FakeGateway([])

    with pytest.raises(ValueError, match="Document text must not be empty"):
        asyncio.run(extract_document(gateway, "  "))

    assert len(gateway.calls) == 0


# Legal document extraction tests


def test_parse_valid_legal_extraction():
    result = parse_legal_extraction(VALID_LEGAL_RESPONSE)

    assert isinstance(result, LegalExtractionResult)
    assert result.document_type == "Act"
    assert result.document_title == ("Real Estate (Regulation and Development) Act, 2016")
    assert result.issuing_authority == "Government of India"
    assert result.sections[0].section_number == "Section 13"
    assert result.sections[0].source_pages == [12]
    assert result.source_pages == [12]
    assert result.confidence == 0.98


def test_parse_legal_extraction_rejects_invalid_json():
    with pytest.raises(ValueError, match="Invalid legal document extraction"):
        parse_legal_extraction("not valid json")


def test_parse_legal_extraction_rejects_invalid_confidence():
    invalid = VALID_LEGAL_RESPONSE.replace(
        '"confidence": 0.98',
        '"confidence": 2',
    )

    with pytest.raises(ValueError, match="Invalid legal document extraction"):
        parse_legal_extraction(invalid)


def test_parse_legal_extraction_rejects_extra_fields():
    invalid = VALID_LEGAL_RESPONSE.replace(
        '"confidence": 0.98',
        '"confidence": 0.98, "invented_field": "value"',
    )

    with pytest.raises(ValueError, match="Invalid legal document extraction"):
        parse_legal_extraction(invalid)


def test_extract_legal_document_success():
    gateway = FakeGateway([VALID_LEGAL_RESPONSE])

    result = asyncio.run(
        extract_legal_document(
            gateway,
            "Page 12: Section 13 of the RERA Act.",
        )
    )

    assert result.document_type == "Act"
    assert result.sections[0].section_number == "Section 13"
    assert len(gateway.calls) == 1
    assert gateway.calls[0]["purpose"] == "extract_legal"
    assert gateway.calls[0]["prompt_version"] == "1"
    assert gateway.calls[0]["response_format"] == {"type": "json_object"}


def test_extract_legal_document_retries_invalid_response():
    gateway = FakeGateway(["invalid json", VALID_LEGAL_RESPONSE])

    result = asyncio.run(
        extract_legal_document(
            gateway,
            "Page 12: Section 13 of the RERA Act.",
        )
    )

    assert result.document_type == "Act"
    assert len(gateway.calls) == 2


def test_extract_legal_document_fails_after_two_invalid_responses():
    gateway = FakeGateway(["invalid", "still invalid"])

    with pytest.raises(
        ValueError,
        match="Invalid legal document extraction",
    ):
        asyncio.run(
            extract_legal_document(
                gateway,
                "Some legal document text",
            )
        )

    assert len(gateway.calls) == 2


def test_extract_legal_document_rejects_empty_text():
    gateway = FakeGateway([])

    with pytest.raises(ValueError, match="Document text must not be empty"):
        asyncio.run(extract_legal_document(gateway, "  "))

    assert len(gateway.calls) == 0
