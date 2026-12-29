# Roadmap

Planned evolution for `agent-tools`, organized by track.

## 1. Public-readiness & cleanup

- [ ] **Strip project-specific data from viewers** before publishing this repo publicly:
  - `viewers/diagram-viewer/visor_de_diagramas_invoice_reader.html` and `index.html` still contain `invoice-reader` titles, references, and assumptions.
  - `viewers/mermaid-viewer/visor_mermaid_invoice_reader.html` still embeds `invoice-reader` / AWS architecture `.mmd` diagrams.
  - Replace embedded diagrams with small generic sample diagrams and rename files to neutral names (`diagram-viewer.html`, `mermaid-viewer.html`).
- [ ] **Manage `mermaid` as a pinned `npm` dependency (high priority)** instead of searching sibling projects in `tools/md2epub/md2epub.py` (`_find_mermaid_js`) and `tools/md2print/md2print.py` (`find_mermaid_js`). Both currently hardcode fallback paths to `projects\invoice-reader\node_modules\...`, `monospace-studio\node_modules\...`, and `monospace-drafts\node_modules\...`, coupling runtime behavior and Mermaid version to unrelated repos and duplicating lookup logic. Add a `package.json` + `package-lock.json` in `agent-tools` with `mermaid` pinned to an exact version, and resolve `mermaid.min.js` directly from the repo's own `node_modules/` (via a shared helper, or auto-downloaded/checked by setup).
- [ ] **Externalize personal defaults** in `tools/md2print/md2print.py` (`DEFAULT_PRINTER = "Xerox Phaser 3020"`) into an optional local config file (e.g. `~/.md2print.toml`) or OS default printer.
- [ ] **Clean up local username paths** in `docs/guia-exportar-e-imprimir-markdown.md`.
- [ ] **Translate legacy Spanish docs and UI strings** to American English (`docs/guia-exportar-e-imprimir-markdown.md`, `viewers/`, `tools/md2epub/send_to_kindle.py` user-facing messages, `viewers/mermaid-viewer/README.md`) to match the repository language rule in `AGENTS.md`.

## 2. Viewers: generalization & new features

- [ ] **Drag-and-drop & file picker** for loading local `.svg`, `.mmd`, and `.html` files without editing the viewer HTML.
- [ ] **Open a `.md` file with Mermaid diagrams** and browse each fenced ```` ```mermaid ```` block comfortably (sidebar list with heading/context, prev/next keyboard shortcuts, zoom/pan, fit-to-screen, copy source, export SVG/PNG).
- [ ] **URL loading (`?src=...`) & shareable state** for static hosting.
- [ ] **Publish static viewers online** (GitHub Pages or Cloudflare Pages) with zero backend.

## 3. `mermaid-check` maturation

- [ ] Decouple `tools/mermaid-check/mermaid.py` from `invoice-reader` package paths (`packages/invoice-reader-*`).
- [ ] Accept a configurable list of Markdown files / directories and diagram specs via CLI flags or a config file.
- [ ] Package/publish the standalone version so `invoice-reader` (and other repos) can consume it instead of maintaining a local copy.

## 4. Skills integration & ergonomics

- [ ] Add an `install.ps1` / `install.sh` helper to create symlinks/junctions from `~/.agents/skills/` into `skills/` and verify they resolve `../../tools/`.
- [ ] Standardize skill invocation helpers so agents do not have to guess absolute paths on Windows/macOS/Linux.
- [ ] Consider thin CLI entrypoints (`pyproject.toml` with `uv` or `pipx`) if `md2epub` / `md2print` are reused heavily outside agent skills.

## 5. Quality gate improvements

Inspired by the quality gates already running in the sibling repos:

- **From `invoice-reader`** (`tools/gate.py`, `tools/checks.py`, `pyproject.toml`):
  - Add pinned Python toolchain (`.python-version` + `uv` lockfile).
  - Add `ruff` (lint + format check), `mypy` (strict type checking), and `pytest` with coverage.
  - Add `git ls-files` hygiene checks (no real PII/data files, clean line endings).
  - Add pre-commit hook (`.githooks/pre-commit`) and GitHub Actions CI running the exact same `python -m tools.gate check`.
  - Keep `tools/gate.py` zero third-party dependencies (stdlib only).
- **From `monospace-studio`** (`tools/gate.mjs`, `tools/checks/`):
  - Add JS/web checks when viewers grow beyond single HTML files: `eslint`, `prettier`, `cspell` (spell check with `project-words.txt`), `markdownlint-cli2`.
  - Add `commitlint` (Conventional Commits) and `editorconfig` / `editorconfig-checker`.
  - Consider structural/complexity guards (`ast-metrics`, `crap`) or targeted smoke tests once viewer logic is modularized.
- **From `monospace`** (`xtask`):
  - Add a `verify` mode (`fix` then `check`) for commit/PR boundaries while CI and `pre-commit` run pure `check`.
  - Add a `setup` command to install hooks and verify required local tools.
  - Keep focused subset runs (`python -m tools.gate check syntax tests`).
- **Repo-specific checks to add**:
  - HTML/JS syntax check for standalone viewers (e.g. extract inline `<script>` and run `node --check`).
  - Smoke test `md2epub.py` and `md2print.py` on a fixture `.md` file (when optional deps are installed).
  - Validate `SKILL.md` frontmatter (`name`, `description`) and verify every relative `../../tools/...` link exists.
