---
name: ghost-reaper
description: Detects orphaned source files left behind after AI coding refactors using single-pass import parsing and manifest reference checks (package.json, pyproject.toml, Makefile, Dockerfile).
---

# Ghost-Reaper

Use this skill after multi-step refactors, architecture pivots, or when cleaning up a codebase where generated files may have been abandoned.

## How to Run
```bash
python3 ghost-reaper.py
# Ignore specific paths or directories (repeatable):
python3 ghost-reaper.py --ignore legacy/ --ignore generated
# Strict CI mode (exit 1 if any orphaned files are found):
python3 ghost-reaper.py --strict
# Machine-readable JSON output:
python3 ghost-reaper.py --json
