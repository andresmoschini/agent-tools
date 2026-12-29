# Roadmap

Planned evolution for `agent-tools`, organized by track.

## 1. Public-readiness & cleanup

- [ ] **Strip project-specific data from viewers** before publishing this repo publicly:
  - `viewers/diagram-viewer/visor_de_diagramas_invoice_reader.html` and `index.html` still contain `invoice-reader` titles, references, and assumptions.
  - `viewers/mermaid-viewer/visor_mermaid_invoice_reader.html` still embeds `invoice-reader` / AWS architecture `.mmd` diagrams.
  - Replace embedded diagrams with small generic sample diagrams and rename files to neutral names (`diagram-viewer.html`, `mermaid-viewer.html`).
- [ ] **Manage `mermaid` as a pinned `npm` dependency (high priority)** instead of searching sibling projects in `tools/md2epub/md2epub.py` (`_find_mermaid_js`) and `tools/md2print/md2print.py` (`find_mermaid_js`). Both currently hardcode fallback paths to `projects\invoice-reader\node_modules\...`, `monospace-studio\node_modules\...`, and `monospace-drafts\node_modules\...`, coupling runtime behavior and Mermaid version to unrelated repos and duplicating lookup logic. Add a `package.json` + `package-lock.json` in `agent-tools` with `mermaid` pinned to an exact version, and resolve `mermaid.min.js` directly from the repo's own `node_modules/` (via a shared helper, or auto-downloaded/checked by setup).
- [ ] **Manage Python dependencies with `pyproject.toml` + `uv.lock` (high priority)** instead of unpinned `pip install` instructions in prose. Declare optional dependency groups (`[epub]` for `ebooklib`, `markdown`; `[print]` for `markdown-it-py`, `pygments`, `PyMuPDF`; `[dev]` for `ruff`, `mypy`, `pytest`) alongside `.python-version` and a committed `uv.lock`, while keeping `tools/gate.py` zero-dependency (Python standard library only).
- [ ] **Externalize personal defaults** in `tools/md2print/md2print.py` (`DEFAULT_PRINTER = "Xerox Phaser 3020"`) into an optional local config file (e.g. `~/.md2print.toml`) or OS default printer, and remove personal printer / sibling-repo (`monospace-drafts`) references from `skills/markdown-to-print/SKILL.md`.
- [ ] **Clean up local username paths** in `docs/guia-exportar-e-imprimir-markdown.md` and `viewers/mermaid-viewer/README.md`.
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

## 5. Quality gate & repository automation

Inspired by the conventions already running across all three sibling repos (`invoice-reader`, `monospace`, `monospace-studio`):

- **Shared repo hygiene & CI automation (present in all 3 sibling repos)**:
  - `renovate.json` — automated dependency updates (with release-age / pinning rules matching `.npmrc`).
  - `.github/workflows/audit.yml` — scheduled/PR dependency security audit (`npm audit` / Python audit once dependencies are declared).
  - `.github/workflows/linear-history.yml` — CI enforcement of linear PR history (backs up `.githooks/pre-merge-commit`).
  - `.github/workflows/commitlint.yml` + `commitlint.config.mjs` — CI enforcement of Conventional Commits (backs up `.githooks/commit-msg`).
  - `.nvmrc` + `.npmrc` — pinned Node version and npm settings (exact pinning / minimum release age) once `package.json` is added.
  - `.editorconfig` + `.editorconfig-checker.json` — consistent indentation, charset, and line endings across editors.
  - `.prettierrc.json` + `.prettierignore` — consistent formatting for Markdown, JSON, JS, HTML, and CSS.
  - `.markdownlint-cli2.jsonc` — Markdown linting.
  - `cspell.jsonc` + `project-words.txt` — spell checking.
- **From `invoice-reader`** (`tools/gate.py`, `tools/checks.py`, `pyproject.toml`):
  - Add `ruff` (lint + format check), `mypy` (strict type checking), and `pytest` with coverage (building on the `pyproject.toml` + `uv.lock` setup from Track 1).
  - Add `git ls-files` hygiene checks (no real PII/data files, clean line endings).
  - Keep `tools/gate.py` zero third-party dependencies (stdlib only).
- **From `monospace-studio`** (`tools/gate.mjs`, `tools/checks/`):
  - Add JS/web checks when viewers grow beyond single HTML files: `eslint` and targeted structural/complexity guards (`ast-metrics`, `crap`) or smoke tests once viewer logic is modularized.
- **From `monospace`** (`xtask`, `.github/workflows/`):
  - Add a `verify` mode (`fix` then `check`) for commit/PR boundaries while CI and `pre-commit` run pure `check`.
  - Add a `setup` command to install hooks and verify required local tools.
  - Keep focused subset runs (`python -m tools.gate check syntax tests`).
  - `.github/workflows/pages.yml` — deploy generalized static viewers to GitHub Pages.
  - Consider `.github/workflows/release.yml` when packaging `mermaid-check` or CLIs, and `llms.txt` as a lightweight index for AI tools.
- **Repo-specific checks to add**:
  - HTML/JS syntax check for standalone viewers (e.g. extract inline `<script>` and run `node --check`).
  - Smoke test `md2epub.py` and `md2print.py` on a fixture `.md` file (when optional deps are installed).
