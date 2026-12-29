"""Minimal standard-library-only quality gate for agent-tools.

Usage:
    python -m tools.gate check [step...]

Steps (canonical order):
    syntax     Compile all Python files in memory (no syntax errors).
    viewer_js  Check inline JavaScript syntax in HTML files with node --check.
    tests      Run unittest discovery under tests/.
    skills     Verify SKILL.md frontmatter and relative ../../tools/ references.
    secrets    Scan text files for obvious accidental credentials.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IGNORED_DIRS = {".git", "__pycache__", "node_modules", ".venv"}

SECRET_PATTERNS = (
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
)

TEXT_SUFFIXES = {
    ".bat",
    ".cfg",
    ".cmd",
    ".css",
    ".env",
    ".html",
    ".ini",
    ".js",
    ".json",
    ".jsonc",
    ".md",
    ".mjs",
    ".mmd",
    ".ps1",
    ".py",
    ".sh",
    ".svg",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}


def _is_scannable_text(path: Path) -> bool:
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        return True
    if suffix != "":
        return False
    # Scan extensionless text files (e.g. .githooks/*, LICENSE, Makefile), skipping binaries.
    try:
        sample = path.read_bytes()[:4096]
    except OSError:
        return False
    return b"\x00" not in sample


def iter_files(root: Path = ROOT) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRS for part in path.relative_to(root).parts):
            continue
        files.append(path)
    return sorted(files)


JS_SCRIPT_TYPES = {
    "",
    "text/javascript",
    "application/javascript",
    "application/ecmascript",
    "text/ecmascript",
    "module",
}


class _InlineScriptExtractor(HTMLParser):
    """Extract inline JavaScript <script> blocks from an HTML document."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.scripts: list[tuple[int, bool, str]] = []
        self._in_script = False
        self._start_line = 0
        self._is_module = False
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "script":
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if "src" in attr_map:
            return
        script_type = attr_map.get("type", "").split(";", 1)[0].strip().lower()
        if script_type not in JS_SCRIPT_TYPES:
            return
        self._in_script = True
        self._start_line = self.getpos()[0]
        self._is_module = script_type == "module"
        self._chunks = []

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._in_script and tag.lower() == "script":
            code = "".join(self._chunks)
            if code.strip():
                self.scripts.append((self._start_line, self._is_module, code))
            self._in_script = False
            self._chunks = []


def check_syntax(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for path in iter_files(root):
        if path.suffix != ".py":
            continue
        rel = path.relative_to(root)
        try:
            source = path.read_text(encoding="utf-8")
            compile(source, str(rel), "exec")
        except (SyntaxError, UnicodeDecodeError) as exc:
            errors.append(f"{rel}: {exc}")
    return errors


def check_viewer_js(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    targets: list[tuple[Path, int, int, bool, str]] = []
    for path in iter_files(root):
        if path.suffix.lower() not in {".html", ".htm"}:
            continue
        rel = path.relative_to(root)
        try:
            source = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"{rel}: {exc}")
            continue
        parser = _InlineScriptExtractor()
        parser.feed(source)
        parser.close()
        for idx, (start_line, is_module, code) in enumerate(parser.scripts, start=1):
            targets.append((rel, idx, start_line, is_module, code))

    if not targets:
        return errors

    node = shutil.which("node")
    if node is None:
        errors.append(
            "node executable not found on PATH (required for viewer_js; see .nvmrc and package.json)"
        )
        return errors

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for rel, idx, start_line, is_module, code in targets:
            suffix = ".mjs" if is_module else ".js"
            tmp_file = tmp_dir / f"script_{idx}{suffix}"
            tmp_file.write_text(code, encoding="utf-8")
            proc = subprocess.run(
                [node, "--check", str(tmp_file)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if proc.returncode != 0:
                raw_err = (proc.stderr or proc.stdout).strip().replace(str(tmp_file), str(rel))
                detail = next(
                    (line.strip() for line in raw_err.splitlines() if "SyntaxError" in line),
                    raw_err.splitlines()[0] if raw_err else f"exit code {proc.returncode}",
                )
                errors.append(f"{rel} (script #{idx}, line {start_line}): {detail}")
    return errors


def check_tests(root: Path = ROOT) -> list[str]:
    tests_dir = root / "tests"
    if not tests_dir.is_dir():
        return ["missing tests/ directory"]
    suite = unittest.defaultTestLoader.discover(str(tests_dir))
    runner = unittest.TextTestRunner(verbosity=1)
    result = runner.run(suite)
    if not result.wasSuccessful():
        return [f"tests failed: {len(result.failures)} failures, {len(result.errors)} errors"]
    return []


def check_skills(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        return ["missing skills/ directory"]
    ref_re = re.compile(r"\.\./\.\./tools/[A-Za-z0-9_./-]+")
    stale_script_re = re.compile(r"(?<![A-Za-z0-9_/-])scripts/[A-Za-z0-9_.-]+\.py\b")
    for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
        skill_dir = skill_md.parent
        rel = skill_md.relative_to(root)
        text = skill_md.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            errors.append(f"{rel}: missing YAML frontmatter")
            continue
        end = text.find("\n---", 4)
        frontmatter = text[4:end] if end != -1 else ""
        if "name:" not in frontmatter or "description:" not in frontmatter:
            errors.append(f"{rel}: frontmatter must include name and description")

        docs_to_check = [skill_md, *sorted((skill_dir / "references").glob("*.md"))]
        for doc in docs_to_check:
            doc_rel = doc.relative_to(root)
            doc_text = text if doc == skill_md else doc.read_text(encoding="utf-8")
            for match in ref_re.findall(doc_text):
                if match.endswith("..."):
                    continue
                target = (skill_dir / match).resolve()
                if not target.exists():
                    errors.append(f"{doc_rel}: broken tool reference {match}")
            for match in stale_script_re.findall(doc_text):
                if not (skill_dir / match).exists():
                    errors.append(f"{doc_rel}: stale script reference {match}")
    return errors


def check_secrets(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for path in iter_files(root):
        if not _is_scannable_text(path):
            continue
        if path == Path(__file__).resolve():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(root)
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"{rel}: matched secret pattern '{name}'")
    return errors


STEPS = {
    "syntax": check_syntax,
    "viewer_js": check_viewer_js,
    "tests": check_tests,
    "skills": check_skills,
    "secrets": check_secrets,
}


def run_check(selected: list[str]) -> int:
    unknown = [s for s in selected if s not in STEPS]
    if unknown:
        print(f"ERROR: unknown step(s): {', '.join(unknown)}", file=sys.stderr)
        print(f"Available: {', '.join(STEPS)}", file=sys.stderr)
        return 2

    order = [name for name in STEPS if not selected or name in selected]
    failed = False
    for name in order:
        errors = STEPS[name]()
        if errors:
            failed = True
            print(f"[FAIL] {name}")
            for err in errors:
                print(f"  - {err}")
        else:
            print(f"[ OK ] {name}")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] != "check":
        print("Usage: python -m tools.gate check [step...]", file=sys.stderr)
        return 2
    return run_check(argv[2:])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
