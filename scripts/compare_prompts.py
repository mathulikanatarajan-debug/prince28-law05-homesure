"""Compare HomeSure classifier prompt versions against a JSONL testset."""

import argparse
import asyncio
import json
from pathlib import Path

from homesure.config import get_settings
from homesure.llm.gateway import LLMGateway
from homesure.llm.prompts import list_versions, load_prompt

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "eval" / "prompt_testset.jsonl"
CACHE_DIR = ROOT / "eval" / "cache"
RESULTS_DIR = ROOT / "eval" / "results"

LABELS = {"docs", "personal", "off_topic"}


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
    """Evaluate one prompt version against all dataset questions."""
    prompt = load_prompt("classify", version)
    results = []

    for row in rows:
        cache_path = CACHE_DIR / (f"v{version}_question_{row['id']}.json")

        if cache_path.exists():
            result = json.loads(cache_path.read_text(encoding="utf-8"))
            print(f"V{version} Q{row['id']}: cached")

        else:
            messages = [
                {
                    "role": "system",
                    "content": prompt.replace("{question}", row["question"]),
                }
            ]

            try:
                response = await gateway.generate(
                    messages=messages,
                    temperature=0,
                    max_tokens=256,
                    purpose="classify",
                    prompt_version=str(version),
                )

                prediction = response["choices"][0]["message"]["content"]
                prediction = prediction.strip().lower()

                if prediction not in LABELS:
                    prediction = "invalid"

                result = {
                    "id": row["id"],
                    "expected": row["expected"],
                    "predicted": prediction,
                    "correct": prediction == row["expected"],
                    "error": None,
                }

            except Exception as exc:
                result = {
                    "id": row["id"],
                    "expected": row["expected"],
                    "predicted": "error",
                    "correct": False,
                    "error": str(exc),
                }

            # Cache only successful API responses.
            if result["error"] is None:
                cache_path.write_text(
                    json.dumps(result, indent=2),
                    encoding="utf-8",
                )

            print(f"V{version} Q{row['id']}: {result['predicted']}")
            await asyncio.sleep(delay)

        results.append(result)

    correct = sum(item["correct"] for item in results)
    total = len(results)

    return {
        "version": version,
        "total": total,
        "correct": correct,
        "accuracy_percent": (round(correct / total * 100, 2) if total else 0),
        "results": results,
    }


async def main():
    """Run prompt evaluation."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--delay", type=float, default=2.0)
    args = parser.parse_args()

    if args.delay < 0:
        parser.error("--delay must be zero or greater")

    rows = load_dataset()
    versions = list_versions("classify")

    print(f"Dataset questions: {len(rows)}")
    print(f"Prompt versions: {versions}")

    if args.dry_run:
        for version in versions:
            load_prompt("classify", version)

        print("Dry run passed. No API calls were made.")
        return

    if not versions:
        raise RuntimeError("No classifier prompt versions found.")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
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

            summaries.append(summary)

            output_path = RESULTS_DIR / f"classify_v{version}.json"

            output_path.write_text(
                json.dumps(summary, indent=2),
                encoding="utf-8",
            )

            print(
                f"V{version}: {summary['correct']}/"
                f"{summary['total']} "
                f"({summary['accuracy_percent']}%)"
            )

        print("\nFINAL COMPARISON")

        for summary in summaries:
            print(f"V{summary['version']}: {summary['accuracy_percent']}% accuracy")

    finally:
        await gateway.close()


if __name__ == "__main__":
    asyncio.run(main())
