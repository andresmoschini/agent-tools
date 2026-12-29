# Contributing to `agent-tools`

Rules live only in `AGENTS.md` and `CONTRIBUTING.md` (if they disagree, `CONTRIBUTING.md` governs
until resolved).

## Prerequisites

- **Python** 3.12+ (currently tested on 3.13) for `tools/gate.py` and the Python CLIs.
- **Git** with POSIX `sh` support for `.githooks/`.
- Optional (only for specific tools):
  - `ebooklib` and `markdown` for `tools/md2epub/`
  - `markdown-it-py`, `pygments`, `PyMuPDF`, and headless Chrome/Edge (plus `SumatraPDF` on Windows)
    for `tools/md2print/`
  - Node.js (planned for pinned `mermaid` dependency; see `ROADMAP.md`)

## Setup

Activate the repository's git hooks (session hooks in `.agents/`, `.claude/`, and `.opencode/` also
do this automatically when starting an agent session):

```sh
git config --local core.hooksPath .githooks
```

## The quality gate

`python -m tools.gate check` is the single definition of green (used by `.githooks/pre-commit`, CI,
and local terminal runs).

| Step      | What it checks                                                                 |
| --------- | ------------------------------------------------------------------------------ |
| `syntax`  | Compiles every `.py` file in memory (no syntax errors).                        |
| `tests`   | Runs `unittest` discovery under `tests/`.                                      |
| `skills`  | Verifies `SKILL.md` frontmatter and every relative `../../tools/` reference.   |
| `secrets` | Scans text files for obvious accidental credentials (private keys, API keys).  |

Run a focused subset while iterating:

```sh
python -m tools.gate check syntax tests
```

`tools/gate.py` uses the Python standard library only. Planned gate expansions are listed in
`ROADMAP.md`.

## Dependency policy

Ask the maintainer before adding any Python or npm dependency. When dependencies are introduced,
pin exact versions with a lockfile.

## The hooks

- `.githooks/pre-commit` — refuses in-progress merge commits on working branches, then runs
  `python -m tools.gate check`.
  - *Known limitation:* checks the working tree rather than the staged snapshot.
- `.githooks/pre-merge-commit` — refuses merge commits on working branches (`main` is exempt).
- `.githooks/commit-msg` — stamps the originating agent session trailer (when available) and checks
  the subject against Conventional Commits (zero Node dependency; `commitlint` is planned in
  `ROADMAP.md`).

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
