# Contributing to `agent-tools`

Rules live only in `AGENTS.md` and `CONTRIBUTING.md` (if they disagree, `CONTRIBUTING.md` governs
until resolved).

## Prerequisites

- **Python** 3.12+ (pinned to `3.13` in `.python-version`) and **`uv`** for `tools/gate.py` and the
  Python CLIs.
- **Node.js** 22.12+ (pinned to `24` in `.nvmrc`) and `npm` for Node gate tooling (`prettier`,
  `markdownlint-cli2`, `editorconfig-checker`, `cspell`, `commitlint`), the `viewer_js` check
  (`node --check`), and the pinned `mermaid` bundle (`package.json` + `package-lock.json`).
- **Git** with POSIX `sh` support for `.githooks/`.
- Optional (only for specific tools):
  - `epub` extra (`ebooklib`, `markdown`) for `tools/md2epub/`
  - `print` extra (`markdown-it-py`, `pygments`, `PyMuPDF`) for `tools/md2print/` (and Mermaid PNG
    rendering in `tools/md2epub/`)
  - Headless Chrome/Edge (plus `SumatraPDF` on Windows for `--print` / `--open`).

## Setup

Activate the repository's git hooks (session hooks in `.agents/`, `.claude/`, and `.opencode/` also
do this automatically when starting an agent session):

```sh
git config --local core.hooksPath .githooks
```

Install the locked Python and Node tooling in one step:

```sh
uv run --locked python -m tools.gate setup
```

`setup` runs `uv sync --locked --all-extras` and `npm ci --no-audit --no-fund`, then writes a
`package-lock.json` fingerprint under `node_modules/` so stale installs are caught before checks
run.

## The quality gate

`uv run --locked python -m tools.gate check` is the single definition of green (used by
`.githooks/pre-commit`, CI, and local terminal runs).

| Step           | What it checks                                                                 |
| -------------- | ------------------------------------------------------------------------------ |
| `lock`         | Confirms `uv.lock` matches `pyproject.toml` (`uv lock --check`).               |
| `eol`          | Checks working-tree LF endings (except `.bat`, `.cmd`, `.ps1` CRLF scripts).   |
| `hooks`        | Verifies `.githooks/*` are executable POSIX `sh` scripts with no conflicts.    |
| `hygiene`      | Refuses tracked `.env` and personal/local config files.                        |
| `skills`       | Verifies `SKILL.md` frontmatter and every relative `../../tools/` reference.   |
| `secrets`      | Scans text files for obvious accidental credentials (private keys, API keys).  |
| `viewer_js`    | Checks inline JavaScript `<script>` blocks in HTML files with `node --check`.  |
| `fmt`          | Checks Python formatting with `ruff format --check`.                           |
| `lint`         | Lints Python files with `ruff check`.                                          |
| `types`        | Type-checks Python files with `mypy`.                                          |
| `prettier`     | Checks formatting for Markdown, HTML, CSS, JS, JSON, and YAML with `prettier`. |
| `markdownlint` | Lints Markdown structure with `markdownlint-cli2`.                             |
| `editorconfig` | Checks `.editorconfig` rules across files with `editorconfig-checker`.         |
| `cspell`       | Checks American English spelling with `cspell`.                                |
| `test`         | Runs `pytest` with branch coverage reporting.                                  |

Other gate commands:

```sh
# Run a focused subset while iterating (does not replace the full gate)
uv run --locked python -m tools.gate check eol fmt lint test

# Apply automatic fixes in order
uv run --locked python -m tools.gate fix

# Apply fixes, then run the full check
uv run --locked python -m tools.gate verify
```

`tools/gate.py` and `tools/checks.py` use the Python standard library only. Planned gate expansions
are listed in `ROADMAP.md`.

## Dependency policy

Ask the maintainer before adding any Python or npm dependency. When dependencies are introduced, pin
exact versions with a lockfile. Updates follow Renovate's 7-day `minimumReleaseAge` policy.

## The hooks

- `.githooks/pre-commit` — refuses in-progress merge commits on working branches, then runs
  `uv run --locked python -m tools.gate check`.
  - _Known limitation:_ checks the working tree rather than the staged snapshot.
- `.githooks/pre-merge-commit` — refuses merge commits on working branches (`main` is exempt).
- `.githooks/commit-msg` — stamps the originating agent session trailer (when available) and checks
  the message with `commitlint` using `commitlint.config.mjs`.

Session startup hooks live in:

- `.agents/hooks.json` (Antigravity)
- `.claude/settings.json` (Claude Code)
- `.opencode/plugins/install-git-hooks.js` and `.opencode/plugins/session-trailer.js` (OpenCode)

Never bypass hooks with `--no-verify`. CI is the boundary that holds for everyone.

## Commits and pull requests

- Use **Conventional Commits** (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`, `ci:`,
  `style:`, `perf:`, `build:`, `revert:`), optional `(scope)`, optional `!` for breaking changes.
- Keep commits atomic: separate preparatory refactors from behavior changes and include tests with
  behavior commits.
- Keep branch history linear: rebase instead of merging on working branches.
- Follow `.github/pull_request_template.md` when opening a pull request.
