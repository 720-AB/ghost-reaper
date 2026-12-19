### `ghost-reaper/README.md`
```markdown
# ghost-reaper

![ghost-reaper banner](ghost-reaper.jpg)

**Sweeps up the dead files your AI forgot to delete.**

Zero-dependency Python CLI and `SKILL.md` guardrail that scans tracked and untracked source files to flag orphaned modules left behind after refactors.

Part of the **Reaper Suite** ([`bloat-reaper`](https://github.com/720-ab/bloat-reaper), `mock-reaper`, `secret-reaper`, `ghost-reaper`, `dep-reaper`).

## What It Checks
- **Single-pass import parsing:** Scans `.py`, `.js`, `.jsx`, `.ts`, `.tsx`, `.mjs`, and `.cjs` files using real import/export/require patterns (not loose substring matching).
- **Manifest-aware:** Cross-checks `package.json`, `pyproject.toml`, `Makefile`, `Dockerfile`, `setup.cfg`, and `Cargo.toml` so CLI scripts and build entrypoints aren't falsely flagged.
- **Safe defaults:** Automatically skips tests, config files, dotfiles, binaries, and files over 1 MB.

## Quick Start
```bash
python3 ghost-reaper.py                    # scan repo for orphaned files
python3 ghost-reaper.py --ignore legacy/   # skip specific path substrings
python3 ghost-reaper.py --strict           # exit 1 if orphans are found
python3 ghost-reaper.py --json             # JSON output for CI or agents
python3 ghost-reaper.py --demo             # preview sample output
