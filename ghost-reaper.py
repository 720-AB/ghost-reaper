#!/usr/bin/env python3
"""
ghost-reaper v4.0: Zero-dependency guardrail that detects orphaned source files
left behind after refactors. Single-pass read, comment-aware import parsing,
and manifest reference checks (package.json, pyproject.toml, Makefile, Dockerfile).
"""
import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import Dict, List, Set

VERSION = "4.0.0"
MAX_FILE_BYTES = 1_048_576  # 1 MB cap
CODE_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
MANIFEST_NAMES = {"package.json", "pyproject.toml", "makefile", "dockerfile", "setup.cfg", "cargo.toml"}
IGNORE_DIRS = {
    ".git", "node_modules", "__pycache__", "dist", "build", ".next",
    ".venv", "venv", "coverage", "tests", "__tests__", "scripts", "migrations",
}
ENTRYPOINT_NAMES = {
    "main.py", "app.py", "server.py", "cli.py", "manage.py", "setup.py",
    "__init__.py", "__main__.py", "conftest.py", "wsgi.py", "asgi.py",
    "index.js", "index.ts", "index.jsx", "index.tsx",
    "main.js", "main.ts", "main.jsx", "main.tsx",
    "app.js", "app.ts", "app.jsx", "app.tsx",
    "page.tsx", "page.jsx", "layout.tsx", "layout.jsx", "route.ts", "route.js",
}
CONFIG_PREFIXES = ("vite.config.", "next.config.", "tailwind.config.", "eslint.config.", "postcss.config.", "jest.config.", "vitest.config.", "webpack.config.")

# Match real import/require statements while ignoring simple word prose
JS_IMPORT_RE = re.compile(
    r"""(?:^\s*import\s+(?:[^'"]*?\s+from\s+)?|^\s*export\s+[^'"]*?\s+from\s+|\brequire\s*\(|\bimport\s*\()\s*['"]([^'"]+)['"]""",
    re.MULTILINE,
)
PY_IMPORT_RE = re.compile(
    r"""^\s*(?:from\s+([A-Za-z0-9_.]+)\s+import\b|import\s+([A-Za-z0-9_.,\s]+))""",
    re.MULTILINE,
)
TEST_FILE_RE = re.compile(r"(\.test\.|\.spec\.|_test\.|^test_)", re.IGNORECASE)


@dataclass
class Finding:
    file: str
    line: int
    rule: str
    severity: str
    message: str


def is_binary_or_too_large(filepath: str) -> bool:
    try:
        if os.path.getsize(filepath) > MAX_FILE_BYTES:
            return True
        with open(filepath, "rb") as fh:
            return b"\x00" in fh.read(1024)
    except OSError:
        return True


def list_repo_files() -> List[str]:
    res = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if res.returncode != 0:
        print(f"ghost-reaper: git ls-files failed: {res.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    return [p.strip().replace("\\", "/") for p in res.stdout.splitlines() if p.strip()]


def should_skip_candidate(path: str) -> bool:
    parts = set(path.split("/"))
    if parts & IGNORE_DIRS:
        return True
    base = os.path.basename(path)
    low = base.lower()
    if low in ENTRYPOINT_NAMES or base.startswith("."):
        return True
    if low.startswith(CONFIG_PREFIXES):
        return True
    if TEST_FILE_RE.search(low):
        return True
    return False


def normalize_target(specifier: str) -> str:
    """Strip leading relative markers safely without corrupting dotfiles."""
    spec = specifier.strip().replace("\\", "/")
    while spec.startswith("./") or spec.startswith("../"):
        spec = spec.split("/", 1)[1] if "/" in spec else spec
    return spec.rstrip("/")


def find_orphans(files: List[str], ignore_patterns: List[str]) -> List[Finding]:
    code_files = [
        f for f in files
        if os.path.splitext(f)[1].lower() in CODE_EXTS
        and os.path.isfile(f)
        and not is_binary_or_too_large(f)
    ]
    manifest_files = [
        f for f in files
        if os.path.basename(f).lower() in MANIFEST_NAMES
        and os.path.isfile(f)
        and not is_binary_or_too_large(f)
    ]

    # Single-pass read: collect imported stems and normalized module paths per referrer file
    stem_mentions: Dict[str, Set[str]] = {}
    path_mentions: Dict[str, Set[str]] = {}

    for f in code_files:
        try:
            with open(f, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue

        ext = os.path.splitext(f)[1].lower()
        if ext == ".py":
            for m in PY_IMPORT_RE.finditer(text):
                raw_mod = m.group(1) or m.group(2) or ""
                for part in raw_mod.split(","):
                    mod = part.strip().split(" as ")[0].strip().lstrip(".")
                    if not mod:
                        continue
                    rel_path = mod.replace(".", "/")
                    path_mentions.setdefault(rel_path, set()).add(f)
                    stem_mentions.setdefault(rel_path.split("/")[-1], set()).add(f)
        else:
            for m in JS_IMPORT_RE.finditer(text):
                spec = normalize_target(m.group(1))
                if not spec:
                    continue
                no_ext = os.path.splitext(spec)[0]
                path_mentions.setdefault(no_ext, set()).add(f)
                stem_mentions.setdefault(no_ext.split("/")[-1], set()).add(f)

    # Read manifests once to avoid flagging CLI scripts or entrypoints referenced there
    manifest_blob_parts: List[str] = []
    for mf in manifest_files:
        try:
            with open(mf, "r", encoding="utf-8", errors="replace") as fh:
                manifest_blob_parts.append(fh.read())
        except OSError:
            continue
    manifest_blob = "\n".join(manifest_blob_parts)

    findings: List[Finding] = []
    for f in code_files:
        if should_skip_candidate(f):
            continue
        if any(pat in f for pat in ignore_patterns):
            continue

        base = os.path.basename(f)
        stem = os.path.splitext(base)[0]
        rel_no_ext = os.path.splitext(f)[0]

        # Skip if explicitly referenced in package.json, Makefile, Dockerfile, pyproject.toml, etc.
        if base in manifest_blob or rel_no_ext in manifest_blob:
            continue

        referrers = (path_mentions.get(rel_no_ext, set()) | stem_mentions.get(stem, set())) - {f}
        if not referrers:
            findings.append(
                Finding(
                    file=f,
                    line=1,
                    rule="ORPHANED_FILE",
                    severity="MEDIUM",
                    message=f"'{f}' is not imported by any code file or referenced in project manifests.",
                )
            )
    return findings


def run_demo() -> List[Finding]:
    return [
        Finding(
            file="src/utils/old_auth_helper.ts",
            line=1,
            rule="ORPHANED_FILE",
            severity="MEDIUM",
            message="'src/utils/old_auth_helper.ts' is not imported by any code file or referenced in project manifests.",
        )
    ]


def print_findings(findings: List[Finding], as_json: bool) -> None:
    if as_json:
        print(json.dumps([asdict(f) for f in findings], indent=2))
        return
    if not findings:
        print("ghost-reaper: clean — no orphaned files detected.")
        return
    print(f"ghost-reaper: found {len(findings)} potential orphaned file(s):\n")
    for f in findings:
        print(f"[{f.severity}] {f.rule} — {f.file}")
        print(f"  {f.message}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Find orphaned files left behind after refactors.")
    parser.add_argument("--version", action="version", version=f"ghost-reaper {VERSION}")
    parser.add_argument("--demo", action="store_true", help="Run a built-in demo output.")
    parser.add_argument("--ignore", action="append", default=[], help="Path substring to ignore (repeatable).")
    parser.add_argument("--json", action="store_true", help="Output findings as JSON.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any orphaned files are found.")
    args = parser.parse_args()

    if args.demo:
        print_findings(run_demo(), args.json)
        return 0

    findings = find_orphans(list_repo_files(), args.ignore)
    print_findings(findings, args.json)
    return 1 if (args.strict and findings) else 0


if __name__ == "__main__":
    sys.exit(main())
