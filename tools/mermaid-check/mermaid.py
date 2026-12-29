"""Validate the Mermaid diagrams in the repository's Markdown.

The syntax check is the real parser: ``tools/mermaid_parse.mjs`` loads ``mermaid`` and ``jsdom``
and parses each fenced block, so a diagram that GitHub would refuse to render fails here too.

The freshness check answers the other half of "correct": a diagram can parse and still describe a
module that was renamed, a dependency that was removed, or a prompt version that no longer exists.
It compares the module-dependency flowchart with the imports in every workspace package and checks
every module path a diagram names against the tree.

Usage::

    uv run --locked python -m tools.mermaid

Exit codes: 0 when every block parses and the diagrams match the code, 1 otherwise.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Sequence

TOOL_DIR = Path(__file__).resolve().parent
ROOT = TOOL_DIR.parent.parent
CORE = ROOT / "packages" / "invoice-reader-core" / "src" / "invoice_reader_core"
PACKAGES: dict[str, Path] = {
    "invoice_reader": ROOT / "src" / "invoice_reader",
    "invoice_reader_core": CORE,
    "invoice_reader_gemini": (
        ROOT / "packages" / "invoice-reader-gemini" / "src" / "invoice_reader_gemini"
    ),
    "invoice_reader_inspect": (
        ROOT / "packages" / "invoice-reader-inspect" / "src" / "invoice_reader_inspect"
    ),
    "invoice_reader_openai": (
        ROOT / "packages" / "invoice-reader-openai" / "src" / "invoice_reader_openai"
    ),
}
PROMPTS = PACKAGES["invoice_reader_gemini"] / "prompts"
HELPER = TOOL_DIR / "mermaid_parse.mjs"

_FENCE_START = "```mermaid"
_FENCE_END = "```"
_NODE_RE = re.compile(
    r'(?P<node>[A-Za-z_]\w*)\s*\[(?P<label>"[^"]*"|[^\]]+)\]',
)
_EDGE_RE = re.compile(
    r"(?P<source>[A-Za-z_]\w*)(?:\s*\[[^\]]*\])?\s*(?:-->|-\.->)\s*"
    r"(?:\|[^|\n]*\|\s*)?(?P<target>[A-Za-z_]\w*)(?:\s*\[[^\]]*\])?",
)
_PARTICIPANT_RE = re.compile(
    r"^\s*(?:participant|actor)\s+\w+\s+as\s+(?P<label>.+?)\s*$",
    re.MULTILINE,
)
_PARENTHESIZED_MODULE_RE = re.compile(r"\(([\w./-]+\.py)\)")
_PROMPT_RE = re.compile(r"\bextraction-v\d+\.txt\b")
_MODULE_PREFIXES: dict[str, str] = {
    "src/invoice_reader/": "invoice_reader/",
    "packages/invoice-reader-core/src/invoice_reader_core/": "invoice_reader_core/",
    "packages/invoice-reader-gemini/src/invoice_reader_gemini/": "invoice_reader_gemini/",
    "packages/invoice-reader-inspect/src/invoice_reader_inspect/": "invoice_reader_inspect/",
    "packages/invoice-reader-openai/src/invoice_reader_openai/": "invoice_reader_openai/",
}


@dataclass(frozen=True)
class Block:
    """One fenced Mermaid block, with the line its fence opens on."""

    path: Path
    line: int
    code: str


def _relative(path: Path) -> str:
    """Return a repository-relative POSIX path for reporting."""
    return path.relative_to(ROOT).as_posix()


def _blocks_in(path: Path) -> list[Block]:
    """Return every Mermaid block in one Markdown file."""
    blocks: list[Block] = []
    start: int | None = None
    code: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if start is None and stripped == _FENCE_START:
            start = number
            code = []
        elif start is not None and stripped == _FENCE_END:
            blocks.append(Block(path=path, line=start, code="\n".join(code)))
            start = None
        elif start is not None:
            code.append(line)
    return blocks


def discover() -> list[Block]:
    """Return every Mermaid block in the tracked Markdown files."""
    completed = subprocess.run(
        ["git", "ls-files", "--", "*.md"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if completed.returncode != 0:
        raise SystemExit(f"git ls-files failed: {completed.stderr.strip()}")
    return [
        block for name in completed.stdout.splitlines() if name for block in _blocks_in(ROOT / name)
    ]


def _modules() -> dict[str, Path]:
    """Return every Python module in every package, keyed by ``package/relative/path.py``."""
    return {
        f"{package}/{path.relative_to(root).as_posix()}": path
        for package, root in PACKAGES.items()
        for path in root.rglob("*.py")
    }


def _normalize_module(candidate: str) -> str:
    """Map a repository, package, or ``src`` path to its ``package/module.py`` key."""
    for prefix, package in _MODULE_PREFIXES.items():
        if candidate.startswith(prefix):
            return f"{package}{candidate.removeprefix(prefix)}"
    return candidate


def _module_from_label(label: str) -> str | None:
    """Return the module a Mermaid node label names, or None when it names none."""
    text = label.strip()
    if text.startswith('"') and text.endswith('"'):
        text = text[1:-1]
    text = text.replace("\\n", "\n")
    first = text.splitlines()[0].strip()
    if first.endswith("/"):
        return _normalize_module(f"{first}__init__.py")
    match = re.search(r"[\w./-]+\.py", first)
    return _normalize_module(match.group(0)) if match is not None else None


class _ImportCollector(ast.NodeVisitor):
    """Collect runtime ``from`` imports, leaving out a ``TYPE_CHECKING`` branch."""

    def __init__(self) -> None:
        self.imports: list[ast.ImportFrom] = []

    def visit_If(self, node: ast.If) -> None:
        """Skip a type-checking branch and visit anything else normally."""
        if isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
            for statement in node.orelse:
                self.visit(statement)
            return
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        """Keep one ``from`` import for the caller to resolve."""
        self.imports.append(node)


def _imports(module: str, modules: dict[str, Path]) -> set[str]:
    """Return the workspace modules one module imports at runtime."""
    tree = ast.parse(modules[module].read_text(encoding="utf-8"))
    collector = _ImportCollector()
    collector.visit(tree)
    found: set[str] = set()
    for node in collector.imports:
        if node.level != 0 or node.module is None:
            continue
        for package in PACKAGES:
            if node.module == package:
                suffix = ""
            elif node.module.startswith(f"{package}."):
                suffix = node.module.removeprefix(f"{package}.")
            else:
                continue
            base = f"{package}/{suffix.replace('.', '/')}" if suffix else package
            for candidate in (f"{base}.py", f"{base}/__init__.py"):
                if candidate in modules:
                    found.add(candidate)
                    break
            break
    return found


def _syntax_issues(blocks: Sequence[Block]) -> list[str]:
    """Parse every block with Mermaid and return the failures."""
    if (
        not (ROOT / "node_modules" / "mermaid").is_dir()
        or not (ROOT / "node_modules" / "jsdom").is_dir()
    ):
        missing = (
            "mermaid and jsdom are not installed; run `uv run --locked python -m tools.gate setup`"
        )
        return [missing]
    node = shutil.which("node")
    if node is None:
        return ["node is not on PATH; run `uv run --locked python -m tools.gate setup`"]

    payload = [
        {"path": _relative(block.path), "line": block.line, "code": block.code} for block in blocks
    ]
    completed = subprocess.run(
        [node, str(HELPER)],
        cwd=ROOT,
        input=json.dumps(payload),
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        return [f"the Mermaid parser failed: {detail}"]

    results = cast("list[dict[str, object]]", json.loads(completed.stdout))
    issues: list[str] = []
    for result in results:
        if result.get("ok") is True:
            continue
        issues.append(f"{result.get('path')}:{result.get('line')}: {result.get('error')}")
    return issues


def _module_graph_issues(block: Block, modules: dict[str, Path]) -> list[str]:
    """Compare one module-dependency flowchart with the package's real imports."""
    location = f"{_relative(block.path)}:{block.line}"
    issues: list[str] = []

    node_modules: dict[str, str] = {}
    for match in _NODE_RE.finditer(block.code):
        candidate = _module_from_label(match.group("label"))
        if candidate is None:
            continue
        if candidate not in modules:
            issues.append(
                f"{location}: node {match.group('node')} names {candidate}, which does not exist",
            )
            continue
        node_modules[match.group("node")] = candidate

    required = sorted(module for module in modules if not module.endswith("__init__.py"))
    diagram_modules = set(node_modules.values())
    issues.extend(
        f"{location}: module {module} is not in the dependency diagram"
        for module in required
        if module not in diagram_modules
    )

    diagram_edges = {
        (node_modules[source], node_modules[target])
        for source, target in _EDGE_RE.findall(block.code)
        if source in node_modules and target in node_modules
    }
    actual_edges = {(module, target) for module in modules for target in _imports(module, modules)}
    for source, target in sorted(actual_edges - diagram_edges):
        issues.append(f"{location}: import {source} -> {target} is missing from the diagram")
    for source, target in sorted(diagram_edges - actual_edges):
        issues.append(f"{location}: diagram edge {source} -> {target} is not an import")
    return issues


def _freshness_issues(blocks: Sequence[Block], modules: dict[str, Path]) -> list[str]:
    """Return the paths and edges a diagram names that the tree no longer has."""
    issues: list[str] = []
    module_blocks = [
        block for block in blocks if "flowchart" in block.code and "__main__.py" in block.code
    ]
    if not module_blocks:
        issues.append(
            "no module dependency diagram found (expected a flowchart naming __main__.py)"
        )

    for block in blocks:
        location = f"{_relative(block.path)}:{block.line}"
        for match in _PARENTHESIZED_MODULE_RE.finditer(block.code):
            candidate = _normalize_module(match.group(1))
            if candidate not in modules:
                issues.append(
                    f"{location}: diagram names {match.group(1)}, which does not exist",
                )
        issues.extend(
            f"{location}: diagram names {match.group(0)}, which does not exist"
            for match in _PROMPT_RE.finditer(block.code)
            if not (PROMPTS / match.group(0)).is_file()
        )
        for match in _PARTICIPANT_RE.finditer(block.code):
            participant_module = _module_from_label(match.group("label"))
            if participant_module is not None and participant_module not in modules:
                issues.append(
                    f"{location}: participant names {match.group('label').strip()}, "
                    "which does not exist",
                )

    for block in module_blocks:
        issues.extend(_module_graph_issues(block, modules))
    return issues


def main(argv: Sequence[str] | None = None) -> int:
    """Check every diagram and report the failures."""
    del argv
    blocks = discover()
    if not blocks:
        print("No Mermaid diagrams found.")
        return 0

    modules = _modules()
    issues = [*_syntax_issues(blocks), *_freshness_issues(blocks, modules)]
    if issues:
        print(f"{len(blocks)} Mermaid diagrams checked; {len(issues)} issue(s):")
        for issue in issues:
            print(f"  - {issue}")
        return 1

    print(f"{len(blocks)} Mermaid diagrams parse and match the code.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
