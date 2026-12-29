---
name: markdown-to-print
description:
  Convert a Markdown file to a Typora/GitHub-styled A4 PDF laid out 2 pages per sheet (2-up
  landscape) by default, and optionally open or send it straight to the local printer without manual
  dialogs. Use whenever the user asks to print a Markdown file or draft ("imprimir", "imprimime",
  "PDF para imprimir", "2 páginas por hoja", "estilo Typora/GitHub"), wants a paper-friendly copy of
  a spec/report/draft, or needs Mermaid diagrams, tables, task lists, and ASCII diagrams rendered
  cleanly for monochrome laser printing.
---

<!-- cspell:ignore imprimir imprimime páginas hoja estilo -->

# Markdown to Print

Render a Markdown draft to a clean Typora/GitHub-style PDF (2-up A4 landscape by default) using
already-installed local tools — Python (`markdown-it-py`, `pygments`, `PyMuPDF`), headless Chrome,
and `SumatraPDF` for silent printing. Zero extra installs required.

## Run the script

```sh
python <skill>/../../tools/md2print/md2print.py DRAFT.md --verify
python <skill>/../../tools/md2print/md2print.py DRAFT.md --open
python <skill>/../../tools/md2print/md2print.py DRAFT.md --print
```

When the skill is symlinked/junctioned from `agent-tools/skills/markdown-to-print/`, resolve
`<skill>` to its real target first (on Windows, `..` collapses lexically before following a
junction, so resolve `(Get-Item <skill>).Target` / `realpath <skill>` before appending
`/../../tools/md2print/`). If copied elsewhere, set `AGENT_TOOLS_ROOT` to your `agent-tools` clone
and run `$AGENT_TOOLS_ROOT/tools/md2print/md2print.py`.

| Flag                         | Default                                                 | What it does                                                                                                                                                                                                                                                |
| ---------------------------- | ------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `OUTPUT.pdf`                 | `<stem>.2up.pdf` (or `%TEMP%\md2print\` with `--print`) | Optional explicit output path.                                                                                                                                                                                                                              |
| `--nup {1,2}`                | `2`                                                     | `2` imposes two portrait pages side-by-side onto each landscape sheet.                                                                                                                                                                                      |
| `--paper {a4,letter}`        | `a4` (or `~/.md2print.toml` / `MD2PRINT_PAPER`)         | Physical paper size (A4 = 210×297 mm).                                                                                                                                                                                                                      |
| `--font-size PX`             | `17`                                                    | Base CSS font size on each logical A4 page before 2-up scaling (headings keep compact visual size).                                                                                                                                                         |
| `--print`                    | off                                                     | Sends directly to the printer silently via `SumatraPDF.exe` using `TEMP` unless an output path is given.                                                                                                                                                    |
| `--printer NAME`             | OS default (or `~/.md2print.toml` / `MD2PRINT_PRINTER`) | Target printer name; uses SumatraPDF `-print-to-default` when unset.                                                                                                                                                                                        |
| `--config PATH`              | `~/.md2print.toml`                                      | Optional TOML config file supporting `printer` and `paper` keys.                                                                                                                                                                                            |
| `--pages SPEC`               | all                                                     | SumatraPDF page range or `odd` / `even` (handy for manual duplex on simplex printers).                                                                                                                                                                      |
| `--copies N`                 | `1`                                                     | Copy count when printing.                                                                                                                                                                                                                                   |
| `--print-rotate {auto,none}` | `auto`                                                  | For 2-up `--print`, `auto` sends a true-Portrait pre-rotated temp PDF (`/Rotate 0`, 90° CCW) so Windows drivers stuck in Portrait print full-size across the sheet instead of shrinking sideways. The saved PDF stays upright landscape for screen reading. |
| `--open`                     | off                                                     | Opens the generated PDF in SumatraPDF for quick visual inspection.                                                                                                                                                                                          |
| `--keep-1up`                 | off                                                     | Also saves `<stem>.1up.pdf` beside the 2-up output.                                                                                                                                                                                                         |
| `--no-header`                | off                                                     | Omits running title/date/filename/page counter.                                                                                                                                                                                                             |
| `--no-divider`               | off                                                     | Omits the subtle vertical hairline between the 2 pages on each sheet.                                                                                                                                                                                       |
| `--mermaid {auto,off}`       | `auto`                                                  | Renders ` ```mermaid ` fences offline via local `mermaid.min.js` when present.                                                                                                                                                                              |
| `--temp`                     | off                                                     | Writes PDF to `%TEMP%\md2print\` so Git-tracked draft folders stay clean.                                                                                                                                                                                   |
| `--verify`                   | off                                                     | Reports title, language, fonts, Mermaid status, and missing local images.                                                                                                                                                                                   |

## Defaults and gotchas

- **Do not clutter Git repos.** Pass `--temp` when only previewing (`--open`) in repositories that
  do not ignore `*.pdf`; `--print` already defaults to `%TEMP%\md2print\`.
- **Printer configuration.** Precedence is CLI flags (`--printer`, `--paper`) > environment
  variables (`MD2PRINT_PRINTER`, `MD2PRINT_PAPER`) > `~/.md2print.toml` > defaults (`paper = "a4"`,
  OS default printer via `-print-to-default`).
- **Printer paper mismatch.** Some Windows printer drivers default to `Letter` while documents are
  formatted for `A4`. `--print` explicitly sends `paper=A4,portrait,shrink` with a pre-rotated 2-up
  PDF by default (`--print-rotate auto`, or `paper=A4,landscape,shrink` with `--print-rotate none`)
  so pages never clip; pass `--paper letter` if the tray holds Letter paper.
- **Manual duplex on simplex printers.** Run with `--pages odd`, flip the stack, then run with
  `--pages even`.
- **Local fonts & Mermaid.** Reuses Typora's `Open Sans` `.woff2` files from
  `%APPDATA%\Typora\themes\github\` when present, and resolves `mermaid.min.js` from
  `MD2EPUB_MERMAID_JS` / `MD2PRINT_MERMAID_JS` or this repo's
  `node_modules/mermaid/dist/mermaid.min.js`.
- **Wide ASCII diagrams.** Box-drawing `<pre>` blocks auto-shrink down to `6.4px` instead of
  wrapping so terminal diagrams keep their exact alignment.
- **Monochrome friendly.** Light gray headers/code shading and dark `#1f2328` text preserve contrast
  and save toner. GitHub alerts (`> [!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`)
  use distinct border styles (solid, thick, dashed, double) so they read clearly in B&W.
- **Never commit or modify drafts** unless explicitly asked. Confirm with the user before sending
  large documents (`> 10` sheets) straight to `--print`.
