"""Repository automation for agent-tools.

This is the single entry point for the quality gate. ``.githooks/pre-commit`` and
``.github/workflows/ci.yml`` invoke ``uv run --locked python -m tools.gate check`` and nothing
else, so there is exactly one definition of what "green" means.

# Design notes

**No third-party imports.** Orchestrating subprocesses and propagating exit codes is what the
standard library is for, and a tool that guards the dependency policy should not be the first thing
to bend it. ``tools/checks.py`` is the same: it reads the tree with ``git`` and ``pathlib`` and
nothing else.

**Every step runs even after one fails.** A gate that stops at the first problem turns one broken
commit into several round trips, and the steps are cheap enough that finishing is free.

**The Node tooling is checked by content, not by timestamp.** Editing ``package.json`` or the
lockfile means running ``setup`` again even when the files on disk look unchanged, and a stale
``node_modules`` is refused rather than trusted.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from tools import checks

ROOT = Path(__file__).resolve().parent.parent
STAMP = ROOT / "node_modules" / ".agent-tools-tooling"
NODE_MAJOR = (ROOT / ".nvmrc").read_text(encoding="utf-8").strip().lstrip("v").split(".")[0]
PYTHON_SERIES = tuple(
    int(part) for part in (ROOT / ".python-version").read_text(encoding="utf-8").split(".")[:2]
)

Action = Callable[[], list[str]]


@dataclass(frozen=True)
class Step:
    """One step of the gate: a label to report it by, and what implements it."""

    name: str
    action: Action
    uses_node: bool = False


@dataclass(frozen=True)
class StepSelection:
    """Result of resolving requested CLI step names against ``GATE``."""

    selected: tuple[Step, ...]
    skipped: tuple[str, ...]
    unknown: tuple[str, ...]


def spawn(command: list[str]) -> Action:
    """Return an action that runs ``command`` from the repository root."""

    def run() -> list[str]:
        try:
            completed = subprocess.run(command, cwd=ROOT, check=False)
        except OSError as error:
            return [f"could not run `{command[0]}`: {error}"]
        if completed.returncode == 0:
            return []
        return [f"`{' '.join(command)}` exited with status {completed.returncode}"]

    return run


def here(function: Callable[[Path], list[str]]) -> Action:
    """Return an action that runs one of this repository's own checks."""

    def run() -> list[str]:
        return function(ROOT)

    return run


def python_tool(name: str, *arguments: str) -> Action:
    """Return an action that runs a console script from the project environment."""

    def run() -> list[str]:
        suffix = ".exe" if os.name == "nt" else ""
        executable = Path(sys.executable).with_name(f"{name}{suffix}")
        if not executable.is_file():
            found = shutil.which(name)
            if found is None:
                return [f"`{name}` is not installed; run `uv sync --locked --all-extras`"]
            executable = Path(found)
        return spawn([str(executable), *arguments])()

    return run


def node_tool(package: str, *arguments: str) -> Action:
    """Return an action that runs an npm tool through its own JavaScript entry point.

    Going through ``node`` rather than ``node_modules/.bin`` is what makes the gate work on
    Windows: the shim there is a ``.cmd`` file, and a subprocess started without a shell cannot run
    it. The entry point is read from the package's own manifest so no filename is guessed.
    """

    def run() -> list[str]:
        if (node := shutil.which("node")) is None:
            return ["`node` was not found on PATH"]

        manifest_path = ROOT / "node_modules" / package / "package.json"
        if not manifest_path.is_file():
            return [
                f"`{package}` is not installed; run `uv run --locked python -m tools.gate setup`"
            ]

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entry = manifest.get("bin")
        if isinstance(entry, dict):
            entry = next(iter(entry.values()), None)
        if not isinstance(entry, str):
            return [f"`{package}` declares no `bin` entry"]

        return spawn([node, str(manifest_path.parent / entry), *arguments])()

    return run


# Every step of the quality gate. Order is presentation only: all of them run on every invocation.
GATE: tuple[Step, ...] = (
    Step("lock", spawn(["uv", "lock", "--check"])),
    Step("eol", here(checks.check_eol)),
    Step("hooks", here(checks.check_hooks)),
    Step("hygiene", here(checks.check_hygiene)),
    Step("skills", here(checks.check_skills)),
    Step("secrets", here(checks.check_secrets)),
    Step("viewer_js", here(checks.check_viewer_js), uses_node=True),
    Step("fmt", python_tool("ruff", "format", "--check", ".")),
    Step("lint", python_tool("ruff", "check", "--output-format=concise", ".")),
    Step("types", python_tool("mypy")),
    Step("prettier", node_tool("prettier", "--check", "--ignore-unknown", "."), uses_node=True),
    Step("markdownlint", node_tool("markdownlint-cli2"), uses_node=True),
    Step("editorconfig", node_tool("editorconfig-checker"), uses_node=True),
    Step(
        "cspell",
        node_tool("cspell", "--no-progress", "--gitignore", "--cache", "**"),
        uses_node=True,
    ),
    Step("test", python_tool("pytest")),
)

# The steps that can fix what they find, in the order they must run.
FIX: tuple[Step, ...] = (
    Step("lint", python_tool("ruff", "check", "--fix", "--output-format=concise", ".")),
    Step("fmt", python_tool("ruff", "format", ".")),
    Step("prettier", node_tool("prettier", "--write", "--ignore-unknown", "."), uses_node=True),
    Step("markdownlint", node_tool("markdownlint-cli2", "--fix"), uses_node=True),
    Step("editorconfig", node_tool("editorconfig-checker", "-fix"), uses_node=True),
    Step("eol", here(checks.fix_eol)),
    Step("hooks", here(checks.fix_hooks)),
)


def select_gate_steps(requested: Sequence[str]) -> StepSelection:
    """Resolve requested step names against ``GATE`` in canonical order."""
    if not requested:
        return StepSelection(selected=GATE, skipped=(), unknown=())

    known = {step.name for step in GATE}
    unknown = tuple(dict.fromkeys(name for name in requested if name not in known))
    if unknown:
        return StepSelection(selected=(), skipped=(), unknown=unknown)

    wanted = set(requested)
    selected = tuple(step for step in GATE if step.name in wanted)
    skipped = tuple(step.name for step in GATE if step.name not in wanted)
    return StepSelection(selected=selected, skipped=skipped, unknown=())


def uses_node_tooling(steps: Sequence[Step]) -> bool:
    """Return whether any step in ``steps`` relies on the Node toolchain."""
    return any(step.uses_node for step in steps)


def has_unexpected_args(command: str, extra_args: Sequence[str]) -> bool:
    """Refuse extra positional arguments on commands that accept none."""
    if not extra_args:
        return False

    print(
        f"gate: `{command}` takes no arguments (got: {', '.join(extra_args)})\n"
        "Only `check` accepts step names. Run `uv run --locked python -m tools.gate help` "
        "for usage.",
        file=sys.stderr,
    )
    return True


def preconditions(*, check_node: bool = True) -> list[str]:
    """Return what makes the gate refuse to start, before it checks anything."""
    problems: list[str] = []

    if sys.version_info[:2] != PYTHON_SERIES:
        expected = ".".join(str(part) for part in PYTHON_SERIES)
        problems.append(f"Python {expected} is required; this is {sys.version.split()[0]}")
    if shutil.which("uv") is None:
        problems.append("`uv` was not found on PATH")

    if not check_node:
        return problems

    node = shutil.which("node")
    if node is None:
        problems.append("`node` was not found on PATH")
    else:
        version = subprocess.run([node, "--version"], capture_output=True, text=True, check=False)
        found = version.stdout.strip().lstrip("v").split(".")[0]
        if found != NODE_MAJOR:
            problems.append(f"Node {NODE_MAJOR} is required; this is {version.stdout.strip()}")

    lockfile = ROOT / "package-lock.json"
    expected = "missing"
    if lockfile.is_file():
        expected = hashlib.sha256(lockfile.read_bytes()).hexdigest()
    installed = STAMP.read_text(encoding="utf-8").strip() if STAMP.is_file() else "missing"
    if expected != installed:
        problems.append(
            "the Node tooling is missing or out of date; run "
            "`uv run --locked python -m tools.gate setup`",
        )

    return problems


def run_gate(requested_steps: Sequence[str] = ()) -> int:
    """Run every step of the gate (or a validated subset) and report which ones failed."""
    selection = select_gate_steps(requested_steps)
    if selection.unknown:
        print(
            f"gate: unknown check step(s): {', '.join(selection.unknown)}\n"
            f"Available steps: {', '.join(step.name for step in GATE)}",
            file=sys.stderr,
        )
        return 1

    selected = selection.selected
    skipped = selection.skipped

    if problems := preconditions(check_node=uses_node_tooling(selected)):
        print("The gate refuses to start:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(
            "\nRun `uv run --locked python -m tools.gate setup` and try again. "
            "Nothing was checked.",
            file=sys.stderr,
        )
        return 1

    failed: list[str] = []

    for step in selected:
        print(f"\n--- {step.name} ---", flush=True)
        problems = step.action()
        if problems:
            failed.append(step.name)
            print("\n".join(problems), file=sys.stderr)

    if not failed:
        if not skipped:
            print(f"\nall {len(selected)} checks passed")
        else:
            print(f"\n{len(selected)} selected check(s) passed")
            print(f"skipped ({len(skipped)}): {', '.join(skipped)}")
            print(
                "warning: partial run — this does not replace the full "
                "`uv run --locked python -m tools.gate check` gate",
            )
        return 0

    if not skipped:
        print(
            f"\n{len(failed)} of {len(selected)} checks failed: {', '.join(failed)}",
            file=sys.stderr,
        )
    else:
        print(
            f"\n{len(failed)} of {len(selected)} selected check(s) failed: {', '.join(failed)}",
            file=sys.stderr,
        )
        print(f"skipped ({len(skipped)}): {', '.join(skipped)}", file=sys.stderr)
        print(
            "warning: partial run — this does not replace the full "
            "`uv run --locked python -m tools.gate check` gate",
            file=sys.stderr,
        )
    return 1


def run_fix() -> int:
    """Run every fixer in order and report what is still left by hand."""
    if problems := preconditions():
        print("The gate refuses to fix:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(
            "\nRun `uv run --locked python -m tools.gate setup` and try again.",
            file=sys.stderr,
        )
        return 1

    remaining: list[str] = []

    for step in FIX:
        print(f"\n--- {step.name} ---", flush=True)
        problems = step.action()
        if problems:
            remaining.append(step.name)
            print("\n".join(problems), file=sys.stderr)

    if not remaining:
        print(f"\nall {len(FIX)} fixers ran clean")
        return 0

    print(
        f"\n{len(remaining)} of {len(FIX)} fixers still have something to fix by hand: "
        f"{', '.join(remaining)}",
        file=sys.stderr,
    )
    return 1


def run_verify(
    fix_fn: Callable[[], int] = run_fix,
    check_fn: Callable[[], int] = run_gate,
    preconditions_fn: Callable[[], list[str]] = preconditions,
) -> int:
    """Run ``fix`` followed by ``check``, returning non-zero if either fails."""
    if problems := preconditions_fn():
        print("The gate refuses to verify:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(
            "\nRun `uv run --locked python -m tools.gate setup` and try again. "
            "Nothing was verified.",
            file=sys.stderr,
        )
        return 1

    fix_code = fix_fn()
    check_code = check_fn()
    return check_code or fix_code


def run_setup() -> int:
    """Install the Python and Node tooling the gate needs."""
    steps: tuple[tuple[str, list[str]], ...] = (
        ("python", ["uv", "sync", "--locked", "--all-extras"]),
        ("node", ["npm", "ci", "--no-audit", "--no-fund"]),
    )

    for name, command in steps:
        print(f"\n--- setup: {name} ---")
        executable = shutil.which(command[0])
        if executable is None:
            print(f"`{command[0]}` was not found on PATH", file=sys.stderr)
            return 1
        completed = subprocess.run([executable, *command[1:]], cwd=ROOT, check=False)
        if completed.returncode != 0:
            return completed.returncode

    STAMP.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256((ROOT / "package-lock.json").read_bytes()).hexdigest()
    STAMP.write_text(f"{digest}\n", encoding="utf-8")
    print("\ntooling installed")
    return 0


def print_usage() -> None:
    """Print the command list."""
    steps = ", ".join(step.name for step in GATE)
    print(
        "Usage: uv run --locked python -m tools.gate <command>\n"
        "\n"
        "Commands:\n"
        "  setup            install the Python and Node tooling the gate needs\n"
        "  fix              apply every automatic fix the gate knows about\n"
        "  check [step...]  run every step of the quality gate (or only the named steps)\n"
        "  verify           run fix followed by check (local/agent shortcut)\n"
        "  help             print this message\n"
        "\n"
        f"Steps: {steps}",
    )


def main(argv: Sequence[str]) -> int:
    """Dispatch one command and return the process exit code."""
    command = argv[0] if argv else "help"
    extra_args = argv[1:]

    if command == "check":
        return run_gate(extra_args)
    if command == "fix":
        return 1 if has_unexpected_args("fix", extra_args) else run_fix()
    if command == "verify":
        return 1 if has_unexpected_args("verify", extra_args) else run_verify()
    if command == "setup":
        return 1 if has_unexpected_args("setup", extra_args) else run_setup()
    if command in {"help", "--help", "-h"}:
        print_usage()
        return 0

    print(f"gate: unknown command `{command}`\n", file=sys.stderr)
    print_usage()
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
