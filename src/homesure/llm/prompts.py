"""Load versioned LLM prompts from the package prompt directory."""

import re
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent / "prompts"


def list_versions(task: str) -> list[int]:
    """Return available numeric prompt versions in ascending order."""
    pattern = re.compile(rf"^{re.escape(task)}_v(\d+)\.md$")
    versions = []
    for path in PROMPTS_DIR.glob(f"{task}_v*.md"):
        match = pattern.match(path.name)
        if match:
            versions.append(int(match.group(1)))
    return sorted(versions)


def load_prompt(task: str, version: int) -> str:
    """Load a specific versioned prompt."""
    if not re.fullmatch(r"[a-z][a-z0-9_]*", task):
        raise ValueError(f"Invalid prompt task: {task}")
    path = PROMPTS_DIR / f"{task}_v{version}.md"
    if not path.is_file():
        raise FileNotFoundError(f"Prompt not found: {path.name}")
    return path.read_text(encoding="utf-8")
