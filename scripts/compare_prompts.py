"""Evaluate all 20 questions using HomeSure classifier prompts V1, V2, and V3."""

import argparse
import asyncio
import json
from pathlib import Path

from homesure.config import get_settings
from homesure.llm.gateway import LLMGateway
from homesure.llm.prompts import load_prompt

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "eval" / "prompt_testset.jsonl"
RESULTS_DIR = ROOT / "eval" / "results"

LABELS = {"docs", "personal", "off_topic"}

VERSIONS_TO_TEST = [1, 2, 3]
QUESTIONS_TO_TEST = 20
MAX_TOKENS = 1024


def load_dataset() -> list[dict]:
    """Load and validate the evaluation dataset."""
    rows = [
        json.loads(line)
        for line in DATASET.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]

    for row in rows:
        if not {"id", "question", "expected"} <= row.keys():
            raise ValueError(f"Invalid dataset row: {row}")

        if row["expected"] not in LABELS:
            raise ValueError(f"Invalid expected label: {row['expected']}")

    return rows


async def evaluate_version(
    gateway: LLMGateway,
    version: int,
    rows: list[dict],
    delay: float,
) -> dict:
    """Evaluate one prompt version against the selected questions."""
    prompt = load_prompt("classify", version)
    results = []

    for row in rows:
        question = row["question"]

        print("\n" + "=" * 70)
        print(f"V{version} - QUESTION Q{row['id']}")
        print("=" * 70)
        print(f"Question: {question}")
        print(f"Expected: {row['expected']}")

        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": question},
        ]

        try:
            response = await gateway.generate(
                messages=messages,
                temperature=0,
                max_tokens=MAX_TOKENS,
                purpose="classify",
                prompt_version=str(version),
            )

            choices = response.get("choices") or []

            if not choices:
                raw_prediction = ""
                finish_reason = None
            else:
                choice = choices[0]
                message = choice.get("message") or {}
                raw_prediction = message.get("content") or ""
                finish_reason = choice.get("finish_reason")

            prediction = raw_prediction.strip().lower()

            if prediction not in LABELS:
                prediction = "invalid"

            response_error = None

            if not raw_prediction.strip():
                response_error = "Provider returned empty content"
            elif prediction == "invalid":
                response_error = "Invalid classification label"

            result = {
                "id": row["id"],
                "question": question,
                "expected": row["expected"],
                "raw_prediction": raw_prediction,
                "predicted": prediction,
                "correct": prediction == row["expected"],
                "error": response_error,
                "provider": response.get("provider"),
                "finish_reason": finish_reason,
            }

        except Exception as exc:
            result = {
                "id": row["id"],
                "question": question,
                "expected": row["expected"],
                "raw_prediction": None,
                "predicted": "error",
                "correct": False,
                "error": f"{type(exc).__name__}: {exc}",
                "provider": None,
                "finish_reason": None,
            }

        status = "PASS" if result["correct"] else "FAIL"

        print(f"Predicted: {result['predicted']}")
        print(f"Status: {status}")

        if result["error"]:
            print(f"Error: {result['error']}")

        if result["provider"]:
            print(f"Provider: {result['provider']}")

        if result["finish_reason"]:
            print(f"Finish reason: {result['finish_reason']}")

        results.append(result)
        await asyncio.sleep(delay)

    total = len(results)
    correct = sum(item["correct"] for item in results)
    successful = sum(item["error"] is None for item in results)

    return {
        "version": version,
        "total": total,
        "successful_responses": successful,
        "response_errors": total - successful,
        "correct": correct,
        "accuracy_percent": (round(correct / total * 100, 2) if total else 0),
        "results": results,
    }


async def main():
    """Run classifier evaluations for V1, V2, and V3."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--delay", type=float, default=0)
    args = parser.parse_args()

    if args.delay < 0:
        parser.error("--delay must be zero or greater")

    all_rows = load_dataset()
    rows = all_rows[:QUESTIONS_TO_TEST]

    if len(rows) != QUESTIONS_TO_TEST:
        raise ValueError(
            f"Expected {QUESTIONS_TO_TEST} questions, but dataset contains only {len(rows)}."
        )

    versions = VERSIONS_TO_TEST

    print(f"Dataset questions selected: {len(rows)}")
    print(f"Prompt versions: {versions}")

    if args.dry_run:
        for version in versions:
            load_prompt("classify", version)

        print("Dry run passed. No API calls were made.")
        return

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    settings = get_settings()

    if not settings.gemini_api_key and not settings.groq_api_key:
        raise RuntimeError("No Gemini or Groq API key configured in .env")

    gateway = LLMGateway(settings)

    try:
        summaries = []

        for version in versions:
            print(f"\nEvaluating prompt V{version}...")

            summary = await evaluate_version(
                gateway,
                version,
                rows,
                args.delay,
            )

            output_path = RESULTS_DIR / f"classify_v{version}_comparison.json"

            output_path.write_text(
                json.dumps(summary, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

            summaries.append(summary)

            print(f"\nV{version} SUMMARY")
            print(f"Correct: {summary['correct']}/{summary['total']}")
            print(f"Successful responses: {summary['successful_responses']}")
            print(f"Response errors: {summary['response_errors']}")
            print(f"Accuracy: {summary['accuracy_percent']}%")
            print(f"Result saved: {output_path}")

        print("\n" + "=" * 70)
        print("FINAL EVALUATION SUMMARY")
        print("=" * 70)

        for summary in summaries:
            print(
                f"V{summary['version']}: "
                f"{summary['correct']}/{summary['total']} "
                f"({summary['accuracy_percent']}%) | "
                f"Errors: {summary['response_errors']}"
            )

    finally:
        await gateway.close()


if __name__ == "__main__":
    asyncio.run(main())
