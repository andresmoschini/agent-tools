# AGENTS.md

`AGENTS.md` and `CONTRIBUTING.md` are the only places that hold rules: a rule written anywhere else
is not one. If the two disagree, flag it in the first paragraph and ask which one is right
(`CONTRIBUTING.md` governs meanwhile). Other docs hold reference material and plans:

| When working on                                       | Read                               |
| ----------------------------------------------------- | ---------------------------------- |
| Gate steps, hooks, dependencies, commits, or PRs      | `CONTRIBUTING.md`                  |
| Planned work, public-readiness, and future gate steps | `ROADMAP.md`                       |
| Repository layout and skill-to-tool linking           | `README.md`                        |
| Pull request body                                     | `.github/pull_request_template.md` |

## Gate and verification

- `uv run --locked python -m tools.gate check` is the single definition of green (`pre-commit`, CI,
  terminal). Never add a check outside it, and never commit with `--no-verify`.
- Run focused subsets while iterating: `uv run --locked python -m tools.gate check <step...>` (in
  canonical order; never call a focused run "gate green").
- `tools/gate.py` and `tools/checks.py` have zero third-party imports (Python standard library
  only). Ask before adding any dependency (Python or npm).

## Domain invariants

- **English in the repository.** New and edited code, comments, `README`, `docs/`, skills, commit
  messages, PR bodies, CLI output, and error messages are American English; conversation with the
  maintainer may be in any language. Existing Spanish docs/UI imported during bootstrapping are
  tracked for translation in `ROADMAP.md`.
- **Single source in `tools/`.** Runnable generators live under `tools/`; skills under `skills/`
  invoke them via relative `../../tools/<tool>/` paths rather than duplicating scripts.
- **No secrets, PII, or sibling-repo coupling.** Never commit credentials, real `@kindle.com`
  addresses, local username paths in skills/docs, or hardcoded paths to unrelated local projects.
- **Self-contained viewers.** Standalone viewers under `viewers/` should not require a backend
  server or contain private project diagrams once generalized.

## Session hygiene

- **Flag disagreements first.** If code and a doc disagree, say so in the first paragraph and ask
  which one is right rather than reconciling silently.
- **Measure before claiming.** Observe actual behavior, paths, or command output before stating it.
- **Keep context tight.** Read line ranges instead of whole files; scope git output
  (`git status -s`, `git diff --stat`); delegate broad read-only discovery when available; do not
  poll background tasks.

## Commits and history

- **Atomic commits (Kent Beck order).** Conventional Commits, one unit of behavior per commit, each
  passing `uv run --locked python -m tools.gate check` on its own. Keep preparatory refactors (no
  behavior change) separate from behavior commits with tests. If a subject needs "and", split it.
- **Linear history.** On working branches, never `git merge` or merge-based `git pull`; rebase
  instead and push rewritten branches with `git push --force-with-lease`.
