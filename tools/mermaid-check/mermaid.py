"""Validate fenced Mermaid diagrams in Markdown files.

Syntax checks run ``mermaid_parse.mjs`` with Node (requires ``mermaid`` and ``jsdom`` installed
in ``node_modules``). Optional module-graph freshness checks compare a flowchart naming
``__main__.py`` against Python imports in packages supplied via ``--package NAME=PATH``.

Usage::

    python tools/mermaid-check/mermaid.py [PATH ...]
    python tools/mermaid-check/mermaid.py --package my_pkg=src/my_pkg docs/architecture.md

Exit codes: 0 when every checked diagram passes, 1 when any issue is found, 2 on bad CLI usage.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

TOOL_DIR = Path(__file__).resolve().parent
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


@dataclass(frozen=True)
class Block:
    """One fenced Mermaid block, with the line its fence opens on."""

    path: Path
    line: int
    code: str


def _relative(path: Path, root: Path) -> str:
    """Return a repository-relative POSIX path when possible."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def blocks_in(path: Path) -> list[Block]:
    """Return every fenced Mermaid block in one Markdown file."""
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


def discover(root: Path, paths: Sequence[str] = ()) -> list[Block]:
    """Return Mermaid blocks from explicit paths or tracked Markdown files under ``root``."""
    markdown_files: list[Path] = []
    if paths:
        for raw in paths:
            candidate = Path(raw)
            resolved = candidate if candidate.is_absolute() else root / candidate
            if resolved.is_dir():
                markdown_files.extend(sorted(resolved.rglob("*.md")))
            elif resolved.is_file():
                markdown_files.append(resolved)
    else:
        completed = subprocess.run(
            ["git", "ls-files", "--", "*.md"],
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        if completed.returncode != 0:
            raise SystemExit(f"git ls-files failed: {completed.stderr.strip()}")
        markdown_files = [root / name for name in completed.stdout.splitlines() if name]

    return [block for md in markdown_files for block in blocks_in(md)]


def parse_package_specs(specs: Sequence[str], root: Path) -> dict[str, Path]:
    """Parse repeatable ``NAME=PATH`` arguments into resolved package roots."""
    packages: dict[str, Path] = {}
    for spec in specs:
        name, sep, raw_path = spec.partition("=")
        name = name.strip()
        raw_path = raw_path.strip()
        if not sep or not name or not raw_path:
            raise ValueError(f"invalid --package value {spec!r}; expected NAME=PATH")
        path = Path(raw_path)
        packages[name] = path if path.is_absolute() else root / path
    return packages


def _module_prefixes(packages: Mapping[str, Path], root: Path) -> dict[str, str]:
    """Map relative package directory paths to their ``package/`` key prefixes."""
    prefixes: dict[str, str] = {}
    for package, pkg_root in packages.items():
        try:
            rel = pkg_root.resolve().relative_to(root.resolve()).as_posix().rstrip("/")
        except ValueError:
            continue
        if rel:
            prefixes[f"{rel}/"] = f"{package}/"
    return prefixes


def _modules(packages: Mapping[str, Path]) -> dict[str, Path]:
    """Return every Python module in every package, keyed by ``package/relative/path.py``."""
    return {
        f"{package}/{path.relative_to(pkg_root).as_posix()}": path
        for package, pkg_root in packages.items()
        if pkg_root.is_dir()
        for path in sorted(pkg_root.rglob("*.py"))
    }


def _normalize_module(candidate: str, prefixes: Mapping[str, str]) -> str:
    """Map a repository, package, or ``src`` path to its ``package/module.py`` key."""
    for prefix, package in prefixes.items():
        if candidate.startswith(prefix):
            return f"{package}{candidate.removeprefix(prefix)}"
    return candidate


def _module_from_label(label: str, prefixes: Mapping[str, str]) -> str | None:
    """Return the module a Mermaid node label names, or ``None`` when it names none."""
    text = label.strip()
    if text.startswith('"') and text.endswith('"'):
        text = text[1:-1]
    text = text.replace("\\n", "\n")
    first = text.splitlines()[0].strip()
    if first.endswith("/"):
        return _normalize_module(f"{first}__init__.py", prefixes)
    match = re.search(r"[\w./-]+\.py", first)
    return _normalize_module(match.group(0), prefixes) if match is not None else None


class _ImportCollector(ast.NodeVisitor):
    """Collect runtime ``from`` imports, leaving out ``TYPE_CHECKING`` branches."""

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


def _imports(module: str, modules: Mapping[str, Path], packages: Mapping[str, Path]) -> set[str]:
    """Return the configured package modules that ``module`` imports at runtime."""
    tree = ast.parse(modules[module].read_text(encoding="utf-8"))
    collector = _ImportCollector()
    collector.visit(tree)
    found: set[str] = set()
    for node in collector.imports:
        if node.level != 0 or node.module is None:
            continue
        for package in packages:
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


def syntax_issues(blocks: Sequence[Block], root: Path) -> list[str]:
    """Parse every block with Mermaid via Node and return any failures."""
    if (
        not (root / "node_modules" / "mermaid").is_dir()
        or not (root / "node_modules" / "jsdom").is_dir()
    ):
        return ["mermaid and jsdom are required in node_modules for syntax checking"]
    node = shutil.which("node")
    if node is None:
        return ["node executable not found on PATH"]

    payload = [
        {"path": _relative(block.path, root), "line": block.line, "code": block.code}
        for block in blocks
    ]
    completed = subprocess.run(
        [node, str(HELPER)],
        cwd=root,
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


def module_graph_issues(
    block: Block,
    modules: Mapping[str, Path],
    packages: Mapping[str, Path],
    root: Path,
) -> list[str]:
    """Compare one module-dependency flowchart with the packages' real imports."""
    prefixes = _module_prefixes(packages, root)
    location = f"{_relative(block.path, root)}:{block.line}"
    issues: list[str] = []

    node_modules: dict[str, str] = {}
    for match in _NODE_RE.finditer(block.code):
        candidate = _module_from_label(match.group("label"), prefixes)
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
    actual_edges = {
        (module, target) for module in modules for target in _imports(module, modules, packages)
    }
    for source, target in sorted(actual_edges - diagram_edges):
        issues.append(f"{location}: import {source} -> {target} is missing from the diagram")
    for source, target in sorted(diagram_edges - actual_edges):
        issues.append(f"{location}: diagram edge {source} -> {target} is not an import")
    return issues


def freshness_issues(
    blocks: Sequence[Block],
    packages: Mapping[str, Path],
    root: Path,
) -> list[str]:
    """Return paths and edges a diagram names that the configured packages no longer have."""
    modules = _modules(packages)
    prefixes = _module_prefixes(packages, root)
    issues: list[str] = []
    module_blocks = [
        block for block in blocks if "flowchart" in block.code and "__main__.py" in block.code
    ]
    if not module_blocks:
        issues.append(
            "no module dependency diagram found (expected a flowchart naming __main__.py)",
        )

    for block in blocks:
        location = f"{_relative(block.path, root)}:{block.line}"
        for match in _PARENTHESIZED_MODULE_RE.finditer(block.code):
            candidate = _normalize_module(match.group(1), prefixes)
            if candidate not in modules:
                issues.append(
                    f"{location}: diagram names {match.group(1)}, which does not exist",
                )
        for match in _PARTICIPANT_RE.finditer(block.code):
            participant_module = _module_from_label(match.group("label"), prefixes)
            if participant_module is not None and participant_module not in modules:
                issues.append(
                    f"{location}: participant names {match.group('label').strip()}, "
                    "which does not exist",
                )

    for block in module_blocks:
        issues.extend(module_graph_issues(block, modules, packages, root))
    return issues


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(description="Validate Mermaid diagrams in Markdown files.")
    parser.add_argument(
        "paths",
        nargs="*",
        help="Markdown files or directories to scan (default: tracked *.md files).",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Repository root used for relative paths and git discovery (default: cwd).",
    )
    parser.add_argument(
        "--package",
        action="append",
        default=[],
        metavar="NAME=PATH",
        help="Enable module freshness checks for a Python package (repeatable).",
    )
    parser.add_argument(
        "--no-syntax",
        action="store_true",
        help="Skip Node/Mermaid syntax parsing and run only configured freshness checks.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Check discovered Mermaid diagrams and report any issues."""
    args = build_parser().parse_args(argv)
    root = args.root.resolve()
    try:
        packages = parse_package_specs(args.package, root)
    except ValueError as error:
        print(f"ERROR: {error}")
        return 2

    blocks = discover(root, args.paths)
    if not blocks:
        print("No Mermaid diagrams found.")
        return 0

    issues: list[str] = []
    if not args.no_syntax:
        issues.extend(syntax_issues(blocks, root))
    if packages:
        issues.extend(freshness_issues(blocks, packages, root))

    if issues:
        print(f"{len(blocks)} Mermaid diagram(s) checked; {len(issues)} issue(s):")
        for issue in issues:
            print(f"  - {issue}")
        return 1

    print(f"{len(blocks)} Mermaid diagram(s) passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
