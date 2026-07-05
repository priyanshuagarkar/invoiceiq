"""
Prompt loader — reads versioned prompt files from disk.

Prompts are treated as source code:
  - Version controlled in ai/prompts/
  - Never hardcoded in Python modules
  - Cached per (name, version) pair for the process lifetime

File naming convention: {name}_{version}.md
Example: extraction_v1.md, validation_v1.md
"""

from __future__ import annotations

import functools
from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent


@functools.lru_cache(maxsize=32)
def load_prompt(name: str, version: str = "v1") -> str:
    """
    Load and cache a versioned prompt from disk.

    Args:
        name: Prompt name without version suffix (e.g. "extraction").
        version: Version string (e.g. "v1", "v2").

    Returns:
        The full prompt text as a string.

    Raises:
        FileNotFoundError: If the prompt file does not exist.
    """
    filename = f"{name}_{version}.md"
    path = _PROMPTS_DIR / filename

    if not path.exists():
        raise FileNotFoundError(
            f"Prompt file not found: {path}. "
            f"Expected at: ai/prompts/{filename}"
        )

    return path.read_text(encoding="utf-8")


def reload_prompt(name: str, version: str = "v1") -> str:
    """
    Force a reload from disk, bypassing the LRU cache.
    Useful for hot-reloading during development.
    """
    load_prompt.cache_clear()
    return load_prompt(name, version)
