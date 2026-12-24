"""Checks on build configuration that no running container can show.

Run from anywhere: python .github/workflows/ci/check_build_config.py
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def unpinned_requirements() -> list:
    """Every Python requirement must be an exact version, or builds are not repeatable."""
    lines = (ROOT / "backend/src/requirements.txt").read_text(encoding="utf-8").splitlines()
    requirements = [line.split("#")[0].strip() for line in lines]
    pinned = re.compile(r"^[A-Za-z0-9._\[\]-]+==[A-Za-z0-9.!+]+(\s*;.*)?$")
    return [r for r in requirements if r and not pinned.match(r)]


def main() -> int:
    problems = [f"unpinned requirement: {r}" for r in unpinned_requirements()]
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problem(s) found")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
