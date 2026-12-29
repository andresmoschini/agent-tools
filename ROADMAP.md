<!-- cspell:ignore diagramas sincronizar guia exportar imprimir -->

# Roadmap

Planned evolution for `agent-tools`, organized by track.

## 1. Public-readiness & cleanup

- [x] **Strip project-specific data from viewers** before publishing this repo publicly:
  - Renamed `viewers/diagram-viewer/visor_de_diagramas_invoice_reader.html` to
    `viewers/diagram-viewer/diagram-viewer.html` and generalized both it and
    `viewers/diagram-viewer/index.html` (removed `invoice-reader` and hardcoded cloud catalog
    assumptions).
  - Renamed `viewers/mermaid-viewer/visor_mermaid_invoice_reader.html` to
    `viewers/mermaid-viewer/mermaid-viewer.html`, deleted
    `viewers/mermaid-viewer/sincronizar-visor.py`, replaced embedded diagrams with three small
    generic samples, and switched to local-first Mermaid `12.4.1` loading with CDN fallback.
- [x] **Manage `mermaid` as a pinned `npm` dependency (high priority)** — pinned in `package.json` +
      `package-lock.json` (with `.nvmrc` and `.npmrc`), resolved via shared `tools/_mermaid.py`
      (`MD2EPUB_MERMAID_JS` / `MD2PRINT_MERMAID_JS` → repo
      `node_modules/mermaid/dist/mermaid.min.js` → `None`), with sibling-repo and `_npx` fallback
      paths removed from `tools/md2epub/md2epub.py` and `tools/md2print/md2print.py`.
- [x] **Manage Python dependencies with `pyproject.toml` + `uv.lock` (high priority)** — declared
      optional dependency groups (`[epub]` for `ebooklib`, `markdown`; `[print]` for
      `markdown-it-py`, `pygments`, `PyMuPDF`) and dev tooling (`ruff`, `mypy`, `pytest`,
      `pytest-cov`) alongside `.python-version` and a committed `uv.lock`, while keeping
      `tools/gate.py` and `tools/checks.py` zero-dependency (Python standard library only).
- [x] **Externalize personal defaults** in `tools/md2print/md2print.py` — removed
      `DEFAULT_PRINTER = "Xerox Phaser 3020"`, added optional `~/.md2print.toml` + `MD2PRINT_*` env
      var + CLI flag resolution falling back to the OS default printer (`-print-to-default`), and
      removed personal printer / sibling-repo (`monospace-drafts`) references from
      `skills/markdown-to-print/SKILL.md`.
- [x] **Clean up local username paths** in `viewers/mermaid-viewer/README.md` and
      `docs/markdown-export-and-print-guide.md` (formerly
      `docs/guia-exportar-e-imprimir-markdown.md`).
- [x] **Translate legacy Spanish docs and UI strings** to American English to match the repository
      language rule in `AGENTS.md` (`docs/markdown-export-and-print-guide.md`, `viewers/`,
      `viewers/mermaid-viewer/README.md`, and `tools/md2epub/` CLIs all translated and removed from
      `cspell.jsonc`'s ignore list).

## 2. Viewers: generalization & new features

- [ ] **Drag-and-drop & file picker** for loading local `.svg`, `.mmd`, and `.html` files without
      editing the viewer HTML (`.svg`, `.mmd`, `.md`/`.markdown`, and `.txt` done; `.html` loading
      not implemented yet).
- [x] **Open a `.md` file with Mermaid diagrams** and browse each fenced ` ```mermaid ` block
      comfortably (sidebar list with heading/context, prev/next buttons and keyboard shortcuts,
      zoom/pan, fit-to-screen, copy source, export SVG/PNG).
- [ ] **URL loading (`?src=...`) & shareable state** for static hosting.
- [ ] **Publish static viewers online** (GitHub Pages or Cloudflare Pages) with zero backend.

## 3. `mermaid-check` maturation

- [x] Decouple `tools/mermaid-check/mermaid.py` from `invoice-reader` package paths
      (`packages/invoice-reader-*`).
- [x] Accept a configurable list of Markdown files / directories and package specs via CLI flags
      (`--root`, `--package NAME=PATH`, `--no-syntax`).
- [ ] Package/publish the standalone version so `invoice-reader` (and other repos) can consume it
      instead of maintaining a local copy.

## 4. Skills integration & ergonomics

- [x] Add an `install.ps1` / `install.sh` helper to create symlinks/junctions from
      `~/.agents/skills/` into `skills/` and verify they resolve `../../tools/`.
- [ ] Standardize skill invocation helpers so agents do not have to guess absolute paths on
      Windows/macOS/Linux.
- [ ] Consider thin CLI entrypoints (`pyproject.toml` with `uv` or `pipx`) if `md2epub` / `md2print`
      are reused heavily outside agent skills.

## 5. Quality gate & repository automation

Inspired by the conventions already running across all three sibling repos (`invoice-reader`,
`monospace`, `monospace-studio`):

- **Shared repo hygiene & CI automation (present in all 3 sibling repos)**:
  - [x] `renovate.json` — automated dependency updates (with 7-day `minimumReleaseAge` and pinning
        rules matching `.npmrc`).
  - [x] `.github/workflows/audit.yml` — weekly dependency security audit (`pip-audit` +
        `npm audit`).
  - [x] `.github/workflows/linear-history.yml` — CI enforcement of linear PR history (backs up
        `.githooks/pre-merge-commit`).
  - [x] `.github/workflows/commitlint.yml` + `commitlint.config.mjs` — CI enforcement of
        Conventional Commits (backs up `.githooks/commit-msg`).
  - [x] `.nvmrc` + `.npmrc` — pinned Node version and npm settings (exact pinning, `engine-strict`,
        `ignore-scripts`).
  - [x] `.editorconfig` + `.editorconfig-checker.json` — consistent indentation, charset, and line
        endings across editors.
  - [x] `.prettierrc.json` + `.prettierignore` — consistent formatting for Markdown, JSON, JS, HTML,
        and CSS.
  - [x] `.markdownlint-cli2.jsonc` — Markdown linting.
  - [x] `cspell.jsonc` + `project-words.txt` — spell checking.
- **From `invoice-reader`** (`tools/gate.py`, `tools/checks.py`, `pyproject.toml`):
  - [x] Add `ruff` (lint + format check), `mypy`, and `pytest` with coverage reporting (building on
        `pyproject.toml` + `uv.lock`).
  - [x] Add `git ls-files` hygiene checks (`eol`, `hooks`, `hygiene` for `.env` and local configs).
  - [x] Keep `tools/gate.py` and `tools/checks.py` zero third-party dependencies (stdlib only).
- **From `monospace-studio`** (`tools/gate.mjs`, `tools/checks/`):
  - [ ] Add JS/web checks when viewers grow beyond single HTML files: `eslint` and targeted
        structural/complexity guards (`ast-metrics`, `crap`) or smoke tests once viewer logic is
        modularized.
- **From `monospace`** (`xtask`, `.github/workflows/`):
  - [x] Add a `verify` mode (`fix` then `check`) for commit/PR boundaries while CI and `pre-commit`
        run pure `check`.
  - [x] Add a `setup` command to install locked Python/Node tooling and fingerprint
        `package-lock.json`.
  - [x] Keep focused subset runs (`uv run --locked python -m tools.gate check eol fmt lint test`).
  - [ ] `.github/workflows/pages.yml` — deploy generalized static viewers to GitHub Pages.
  - [ ] Consider `.github/workflows/release.yml` when packaging `mermaid-check` or CLIs, and
        `llms.txt` as a lightweight index for AI tools.
- **Repo-specific checks to add**:
  - [x] HTML/JS syntax check for standalone viewers (`viewer_js` extracts inline `<script>` blocks
        and runs `node --check`).
  - [ ] Smoke test `md2epub.py` and `md2print.py` on a fixture `.md` file (when optional deps are
        installed).

## 6. `md2epub` enhancements

- [ ] **Build a single EPUB from a folder of Markdown files** — accept a directory path in
      `tools/md2epub/md2epub.py` (and expose it in `skills/markdown-to-epub/SKILL.md`), combine its
      `.md` files in a deterministic order (e.g., numeric/alphabetic sort, optional
      ordering/metadata or `README`/`index` handling), preserve intra-chapter links/headings in the
      TOC, and resolve relative image paths per source file.
