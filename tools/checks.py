"""Checks the gate owns because no external tool performs them.

Each check returns the problems it found, one line per problem. An empty list means the check
passed. Nothing here fixes anything except :func:`fix_eol` and :func:`fix_hooks`, which are the
repairs the gate can make without a judgement call.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

HOOKS_DIR = ".githooks"
EXECUTABLE_MODE = "100755"
NORMAL_STAGE = "0"
HOOK_SHEBANG = "#!/bin/sh"
CRLF_EXTENSIONS = (".bat", ".cmd", ".ps1")
IGNORED_DIRS = frozenset({".git", "__pycache__", "node_modules", ".venv"})

SECRET_PATTERNS = (
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),  # cspell:disable-line
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),  # cspell:disable-line
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
)

TEXT_SUFFIXES = frozenset(
    {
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
    },
)

JS_SCRIPT_TYPES = frozenset(
    {
        "",
        "text/javascript",
        "application/javascript",
        "application/ecmascript",
        "text/ecmascript",
        "module",
    },
)

FORBIDDEN_LOCAL_FILES = frozenset({".kindle-send.toml", ".md2print.toml"})


@dataclass(frozen=True)
class HookEntry:
    """One tracked hook file as reported by ``git ls-files --stage``."""

    path: str
    mode: str
    object_id: str
    stage: str = NORMAL_STAGE


class CheckError(RuntimeError):
    """A check could not run, which is different from finding a problem."""


class _InlineScriptExtractor(HTMLParser):
    """Extract inline JavaScript ``<script>`` blocks from an HTML document."""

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


def _is_scannable_text(path: Path) -> bool:
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        return True
    if suffix != "":
        return False
    # Scan extensionless text files (e.g. .githooks/*, LICENSE), skipping binaries.
    try:
        sample = path.read_bytes()[:4096]
    except OSError:
        return False
    return b"\x00" not in sample


def iter_files(root: Path) -> list[Path]:
    """Return every file under ``root``, skipping VCS and generated tool directories."""
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRS for part in path.relative_to(root).parts):
            continue
        files.append(path)
    return sorted(files)


def tracked(root: Path) -> list[str]:
    """Return the paths Git tracks, relative to ``root``."""
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()
        raise CheckError(f"git ls-files failed: {message}")
    return [path for path in result.stdout.decode("utf-8").split("\0") if path]


def check_hygiene(root: Path) -> list[str]:
    """Refuse local secret, environment, and personal config files in the tracked tree."""
    problems: list[str] = []
    for path in tracked(root):
        name = path.rsplit("/", 1)[-1]
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            problems.append(f"{path}: environment files never enter the repository")
        elif name in FORBIDDEN_LOCAL_FILES or name.endswith(".toml.local"):
            problems.append(f"{path}: local configuration files never enter the repository")
    return problems


def eol_records(root: Path) -> list[str]:
    """Return Git's line-ending records for every tracked file."""
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--eol", "-z"],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()
        raise CheckError(f"git ls-files --eol failed: {message}")
    return [record for record in result.stdout.decode("utf-8").split("\0") if record]


def eol_problems(records: Iterable[str]) -> list[str]:
    """Return every text file Git sees with CRLF or mixed endings in the working tree."""
    problems: list[str] = []
    for record in records:
        meta, separator, path = record.partition("\t")
        if not separator or path.endswith(CRLF_EXTENSIONS):
            continue
        fields = dict(part.split("/", 1) for part in meta.split() if "/" in part)
        working = fields.get("w")
        if working in {"crlf", "mixed"}:
            problems.append(
                f"{path}: working tree line endings are {working.upper()}; the repository uses LF",
            )
    return problems


def check_eol(root: Path) -> list[str]:
    """Check that every text file uses the line endings ``.gitattributes`` asks for."""
    return eol_problems(eol_records(root))


def fix_eol(root: Path) -> list[str]:
    """Rewrite CRLF and mixed endings to LF, then return whatever still fails."""
    for record in eol_records(root):
        meta, separator, path = record.partition("\t")
        if not separator or path.endswith(CRLF_EXTENSIONS):
            continue
        fields = dict(part.split("/", 1) for part in meta.split() if "/" in part)
        if fields.get("w") not in {"crlf", "mixed"}:
            continue
        target = root / path
        content = target.read_bytes()
        target.write_bytes(content.replace(b"\r\n", b"\n").replace(b"\r", b"\n"))
    return check_eol(root)


def hook_records(root: Path) -> list[str]:
    """Return Git's index stage records for every tracked file under ``.githooks/``."""
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--stage", "--", HOOKS_DIR],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()
        raise CheckError(f"git ls-files --stage failed: {message}")
    return [record for record in result.stdout.decode("utf-8").split("\0") if record]


def parse_hook_record(record: str) -> HookEntry:
    """Parse one ``git ls-files --stage`` record into a :class:`HookEntry`."""
    meta, separator, path = record.partition("\t")
    if not separator or not path:
        raise CheckError(f"git ls-files --stage record has no path: {record!r}")
    parts = meta.split()
    min_meta_parts = 3
    if len(parts) < min_meta_parts:
        raise CheckError(f"git ls-files --stage record has malformed metadata: {record!r}")
    return HookEntry(path=path, mode=parts[0], object_id=parts[1], stage=parts[2])


def conflicted_hook_problems(entries: Iterable[HookEntry]) -> list[str]:
    """Report tracked hooks with non-zero Git index stages (merge or rebase conflicts)."""
    stages_by_path: dict[str, list[str]] = {}
    for entry in entries:
        if entry.stage != NORMAL_STAGE:
            stages_by_path.setdefault(entry.path, []).append(entry.stage)
    problems: list[str] = []
    for path, stages in sorted(stages_by_path.items()):
        ordered = sorted(stages)
        label = f"stage {ordered[0]}" if len(ordered) == 1 else f"stages {', '.join(ordered)}"
        problems.append(
            f"{path}: unresolved index conflict ({label}); resolve and stage the hook before "
            "running check or fix",
        )
    return problems


def hook_problem(entry: HookEntry, root: Path) -> str | None:
    """Return what stops Git from running ``entry``, or ``None`` when it is runnable."""
    if entry.mode != EXECUTABLE_MODE:
        return (
            f"{entry.path}: index mode is {entry.mode}; expected {EXECUTABLE_MODE} "
            "so Git runs the hook"
        )
    try:
        text = (root / entry.path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return f"{entry.path}: tracked hook could not be read: {error}"
    first_line = text.split("\n", 1)[0].rstrip("\r")
    if first_line != HOOK_SHEBANG:
        return f"{entry.path}: first line is {first_line!r}; expected `{HOOK_SHEBANG}`"
    return None


def check_hooks(root: Path) -> list[str]:
    """Check that every tracked hook under ``.githooks/`` is executable POSIX ``sh``."""
    entries = sorted(
        (parse_hook_record(record) for record in hook_records(root)),
        key=lambda entry: (entry.path, entry.stage),
    )
    if not entries:
        return [f"no hooks are tracked under {HOOKS_DIR}/"]
    if conflicts := conflicted_hook_problems(entries):
        return conflicts

    problems = [problem for entry in entries if (problem := hook_problem(entry, root)) is not None]
    if not problems:
        print(f"{len(entries)} hook(s) checked, all executable POSIX sh")
    return problems


def fix_hooks(root: Path) -> list[str]:
    """Set mode ``100755`` in the index and working tree on tracked hooks, then re-verify."""
    entries = sorted(
        (parse_hook_record(record) for record in hook_records(root)),
        key=lambda entry: (entry.path, entry.stage),
    )
    if not entries:
        return [f"no hooks are tracked under {HOOKS_DIR}/"]
    if conflicts := conflicted_hook_problems(entries):
        return conflicts

    problems: list[str] = []
    for entry in entries:
        if entry.mode == EXECUTABLE_MODE:
            continue
        cacheinfo = f"{EXECUTABLE_MODE},{entry.object_id},{entry.path}"
        result = subprocess.run(
            ["git", "-C", str(root), "update-index", "--cacheinfo", cacheinfo],
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            message = result.stderr.decode("utf-8", "replace").strip()
            problems.append(f"{entry.path}: could not set mode {EXECUTABLE_MODE}: {message}")
            continue
        try:
            (root / entry.path).chmod(0o755)
        except OSError as error:
            problems.append(f"{entry.path}: could not chmod working tree copy: {error}")

    if problems:
        return problems
    return check_hooks(root)


def check_skills(root: Path) -> list[str]:
    """Verify ``SKILL.md`` frontmatter and relative ``../../tools/`` references."""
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


def check_secrets(root: Path) -> list[str]:
    """Scan repository text files for obvious accidental credentials."""
    errors: list[str] = []
    self_path = Path(__file__).resolve()
    for path in iter_files(root):
        if not _is_scannable_text(path):
            continue
        if path.resolve() == self_path:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(root)
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"{rel}: matched secret pattern '{name}'")
    return errors


def check_viewer_js(root: Path) -> list[str]:
    """Check inline JavaScript syntax in HTML files with ``node --check``."""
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
            "node executable not found on PATH (required for viewer_js; see .nvmrc and "
            "package.json)",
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
