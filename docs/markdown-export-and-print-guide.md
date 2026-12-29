<!-- cspell:ignore Prefacio -->

# Quick Guide: Export and Print Markdown (PDF / EPUB / Kindle)

Reference guide for the two Markdown publishing tools in this repository (`tools/md2print/` and
`tools/md2epub/`) and their companion skills (`skills/markdown-to-print/` and
`skills/markdown-to-epub/`):

- **`markdown-to-print`**: converts a `.md` file into a Typora/GitHub-styled PDF (2 pages per sheet
  in A4 landscape by default), opens it for preview, or sends it straight to a printer without a
  dialog.
- **`markdown-to-epub`**: converts a `.md` file into an EPUB 3 book (with navigation, stylesheet,
  and preserved code blocks and diagrams) and optionally emails it to a Kindle device.

## Which tool to use

| Goal                                                | Tool                         | Default output                                           |
| --------------------------------------------------- | ---------------------------- | -------------------------------------------------------- |
| Read on paper (2 pages per sheet, monochrome laser) | `tools/md2print/md2print.py` | `<stem>.2up.pdf` (or temp dir with `--print` / `--temp`) |
| Read on Kindle, phone, or tablet                    | `tools/md2epub/md2epub.py`   | `<stem>.epub`                                            |
| Convert, verify, and send directly to Kindle        | `tools/md2epub/md2kindle.py` | Temp `.epub` sent via SMTP STARTTLS/SSL                  |

> **Keep Git repositories clean:** Pass `--temp` when previewing PDFs inside repositories that do
> not ignore `*.pdf`. Both `md2print.py --print` and `md2kindle.py` already write intermediate
> artifacts to the OS temp directory (`%TEMP%\md2print\` or `%TEMP%\md2kindle\` on Windows).

---

## Setup

Install optional dependencies from the repository lockfiles (the core quality gate stays zero
dependency):

```sh
# Install Python extras for one or both tools
uv sync --locked --extra epub
uv sync --locked --extra print
uv sync --locked --all-extras

# Install the pinned mermaid.min.js bundle for offline diagram rendering
npm ci
```

See [CONTRIBUTING.md](../CONTRIBUTING.md) for details and `pip`-only alternatives.

---

## 1. Print or generate a PDF (`md2print`)

Location: `tools/md2print/`

- Main CLI: `tools/md2print/md2print.py`
- Stylesheet: `tools/md2print/github-print.css`
- Skill: `skills/markdown-to-print/SKILL.md`

### Common commands

```sh
# Generate a 2-up PDF beside the .md file with a verification summary
python tools/md2print/md2print.py path/to/doc.md --verify

# Preview in the PDF viewer without cluttering the source directory
python tools/md2print/md2print.py path/to/doc.md --temp --open

# Print directly (2 pages per sheet, A4 landscape, silent) to the default or configured printer
python tools/md2print/md2print.py path/to/doc.md --print

# Print to an explicit printer and paper size
python tools/md2print/md2print.py path/to/doc.md --print --printer "Office Laser" --paper letter

# Write to an explicit path and keep the intermediate 1-up portrait PDF
python tools/md2print/md2print.py path/to/doc.md out.2up.pdf --keep-1up --verify

# Generate a regular 1-up portrait PDF
python tools/md2print/md2print.py path/to/doc.md --nup 1 --verify
```

### Manual duplex on simplex printers

```sh
# 1. Print odd sheets
python tools/md2print/md2print.py path/to/doc.md --print --pages odd

# 2. Flip the stack in the tray, then print even sheets
python tools/md2print/md2print.py path/to/doc.md --print --pages even
```

### Optional configuration (`~/.md2print.toml`)

Configure default printer and paper size without passing flags every time:

```toml
printer = "Office Laser"
paper = "a4"
```

Precedence order:

1. CLI flags (`--printer`, `--paper`)
2. Environment variables (`MD2PRINT_PRINTER`, `MD2PRINT_PAPER`)
3. Config file (`~/.md2print.toml`, or `--config PATH`)
4. Built-in defaults (`paper = "a4"`, OS default printer via SumatraPDF `-print-to-default`)

### Available flags

| Flag                         | Default                                                  | Description                                                                                                                                        |
| ---------------------------- | -------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `OUTPUT.pdf`                 | `<stem>.2up.pdf` (or temp dir with `--print` / `--temp`) | Explicit output PDF path.                                                                                                                          |
| `--nup {1,2}`                | `2`                                                      | `2` imposes two portrait pages side-by-side onto each landscape sheet.                                                                             |
| `--paper {a4,letter}`        | `a4` (or config/env)                                     | Physical paper size (`a4` = 210×297 mm).                                                                                                           |
| `--font-size PX`             | `17`                                                     | Base CSS font size on each logical page before 2-up scaling.                                                                                       |
| `--title TITLE`              | First `#` or filename                                    | Override the running header title.                                                                                                                 |
| `--lang LANG`                | Auto-detected (`es` / `en`)                              | Set the HTML `lang` attribute.                                                                                                                     |
| `--no-header`                | off                                                      | Omit running header and footer (title, date, filename, `X / N`).                                                                                   |
| `--no-divider`               | off                                                      | Omit the subtle vertical hairline between the two 2-up pages.                                                                                      |
| `--keep-1up`                 | off                                                      | Save `<stem>.1up.pdf` alongside the 2-up PDF.                                                                                                      |
| `--mermaid {auto,off}`       | `auto`                                                   | Render ` ```mermaid ` fences offline using local `mermaid.min.js`.                                                                                 |
| `--print`                    | off                                                      | Send the PDF silently to the printer via `SumatraPDF.exe`.                                                                                         |
| `--printer NAME`             | OS default (or config/env)                               | Printer name; uses `-print-to-default` when unset.                                                                                                 |
| `--config PATH`              | `~/.md2print.toml`                                       | Optional TOML config file path.                                                                                                                    |
| `--pages SPEC`               | all                                                      | SumatraPDF page range or `odd` / `even` (e.g. `1-4`, `odd`, `even`).                                                                               |
| `--copies N`                 | `1`                                                      | Copy count when printing.                                                                                                                          |
| `--print-rotate {auto,none}` | `auto`                                                   | For 2-up `--print`, `auto` spools a pre-rotated Portrait PDF (90° CCW) so drivers stuck in Portrait print full-size instead of shrinking sideways. |
| `--temp`                     | off                                                      | Write the PDF to the OS temp directory instead of next to the `.md` file.                                                                          |
| `--open`                     | off                                                      | Open the generated PDF in the system viewer (or SumatraPDF).                                                                                       |
| `--verify`                   | off                                                      | Print title, language, font, Mermaid, and missing-image diagnostics.                                                                               |

### How it works

- **Python (`[print]` extra)**: `markdown-it-py` (tables, strikethrough), `pygments` (B&W-friendly
  syntax highlighting), and `PyMuPDF` (`fitz`, 2-up imposition and pre-rotation).
- **Headless Chrome or Edge**: exports HTML to PDF honoring `@page` headers/footers and repeating
  `thead` rows across pages.
- **SumatraPDF (Windows)**: preview (`--open`) and silent printing (`--print`).
- **Fonts**: reuses Typora's local `Open Sans` `.woff2` files from `%APPDATA%\Typora\themes\github\`
  when present, falling back to system sans-serif fonts.
- **Offline Mermaid**: resolves `mermaid.min.js` via `tools/_mermaid.py` in order:
  `MD2EPUB_MERMAID_JS` → `MD2PRINT_MERMAID_JS` → this repo's
  `node_modules/mermaid/dist/mermaid.min.js`.

### Built-in print safeguards

- **Driver paper mismatches:** Many Windows printer drivers default to `Letter` while documents are
  laid out for `A4`. `--print` explicitly passes `paper=A4` (or `paper=letter` with
  `--paper letter`) to SumatraPDF so pages do not clip.
- **Wide ASCII diagrams:** Detects box-drawing characters and scales font size down (to `6.4px`)
  instead of wrapping so alignment stays intact.
- **Clean Mermaid rendering:** Uses `.md2print-mermaid`, waits for `document.fonts.ready`, and sets
  `htmlLabels: false` to avoid premature double-rendering and clipped labels.
- **Monochrome contrast:** Dark text (`#1f2328`), light gray shading (`#f6f8fa`), and distinct
  border styles for GitHub alerts (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`)
  read clearly in black and white.
- **Frontmatter, task lists, and local images:** Renders task lists as vector checkboxes, displays
  key YAML metadata (`author`, `date`, `status`, `version`, `project`), and resolves relative image
  paths to `file:///` URIs.

> Before sending large documents (`> 10` sheets) straight to `--print`, preview them first with
> `--temp --open`.

---

## 2. Export to EPUB 3 and Send to Kindle (`md2epub`)

Location: `tools/md2epub/`

- EPUB builder: `tools/md2epub/md2epub.py`
- Kindle sender: `tools/md2epub/send_to_kindle.py`
- Combined wrapper: `tools/md2epub/md2kindle.py`
- SMTP diagnostics: `tools/md2epub/check_credential.py`
- Skill: `skills/markdown-to-epub/SKILL.md`

### Requirements

Install the `[epub]` extra (`ebooklib` and `markdown`). Add `--extra print` as well if you want
offline Mermaid diagram rendering to high-resolution grayscale PNGs (which also uses headless
Chrome/Edge and `node_modules/mermaid/dist/mermaid.min.js`).

Calibre (`ebook-convert` on `PATH`) is optional and only used by `--deep`.

### 2.0 Build, verify, and send in one command (`md2kindle.py`)

Builds `.md` → `.epub` with `--verify` inside the OS temp directory, auto-detects `es` / `en`, and
sends it via `send_to_kindle.py`. Aborts before emailing if build or verification fails.

```sh
# Validate everything without sending an email
python tools/md2epub/md2kindle.py path/to/doc.md --dry-run

# Build, verify, and send in one step
python tools/md2epub/md2kindle.py path/to/doc.md

# Also save the .epub beside the .md file
python tools/md2epub/md2kindle.py path/to/doc.md --keep
```

Supports `--out`, `--keep`, `--lang`, `--title`, `--author`, `--cover`, `--description`, `--deep`,
`--no-mermaid`, `--mermaid-max-px`, `--to`, `--subject`, `--config`, and `--dry-run`.

### 2.1 Build an EPUB (`md2epub.py`)

```sh
# Basic build -> creates NOTES.epub
python tools/md2epub/md2epub.py NOTES.md --verify

# With metadata, cover image, and deep verification via Calibre
python tools/md2epub/md2epub.py doc.md out.epub \
    --lang en --author "Author Name" --title "Book Title" --cover cover.png \
    --verify --deep
```

| Flag               | Description                                                                                                                             |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------- |
| `--lang`           | `es`, `en`, `pt`, etc. Sets package language (hyphenation/fonts) and opening chapter title (`Prefacio` / `Preface`).                    |
| `--title`          | Defaults to the document's first `#` heading.                                                                                           |
| `--author`         | Stored in book metadata so readers do not display it as anonymous.                                                                      |
| `--cover`          | `.png` or `.jpg` image published as the package cover (`create_page=False`).                                                            |
| `--description`    | Short book description metadata.                                                                                                        |
| `--verify`         | **Always pass this.** Catches silent EPUB bugs: broken CSS paths, missing TOC entries, lost code blocks, or missing cover declarations. |
| `--deep`           | Runs a round trip through Calibre (`ebook-convert`) as an independent second check.                                                     |
| `--no-mermaid`     | Leave ` ```mermaid ` fences as raw code instead of rendering PNG diagrams.                                                              |
| `--mermaid-max-px` | Max long-edge resolution in px for rendered Mermaid PNGs (default: `4000`).                                                             |

#### How chapters are split

- Splits at each `##` heading by default, producing one XHTML file per chapter so every reader shows
  a working table of contents.
- Documents without `##` headings become a single chapter (`Preface` / `Prefacio`).

#### Silent EPUB bugs already prevented

- **One file per chapter** instead of internal anchors that some readers collapse into one TOC
  entry.
- **Explicit stylesheet `<link>`** in `Chapter.get_content()` to avoid `ebooklib`'s broken relative
  path bug.
- **Both NCX (EPUB 2) and `nav` (EPUB 3)** documents published for broad reader compatibility.
- **`book.toc` built from item objects**, not `(text, item, anchor)` tuples that fail NCX export.
- **Plain `EpubItem`** for CSS (`EpubCss` was removed in `ebooklib 0.20`).
- **`white-space: pre-wrap`** on `<pre>` blocks so code and ASCII drawings survive small screens.
- **UTF-8 console reporting on Windows** so accented titles display cleanly.
- **`set_cover(..., create_page=False)`** to avoid `lxml.etree.ParserError: Document is empty` in
  `ebooklib 0.20`.

### 2.2 Send to Kindle (`send_to_kindle.py`)

#### One-time setup

```sh
python tools/md2epub/send_to_kindle.py --write-config
```

Edit `~/.kindle-send.toml`:

```toml
smtp_host = "smtp.gmail.com"
smtp_port = 587
smtp_user = "you@gmail.com"             # sender address, NOT your Kindle address
smtp_password = "16-char-app-password"
kindle_address = "reader123@kindle.com"
```

- **Never use your account password** or pass credentials on the command line. Use an **app
  password** (on Gmail: _Security → 2-Step Verification → App passwords_).
- Any field can be overridden via environment variables (`KINDLE_SMTP_PASSWORD`, etc.) for a single
  run without editing the file.

#### Test and send

```sh
# 1. Validate everything without sending email
python tools/md2epub/send_to_kindle.py book.epub --dry-run

# 2. Send
python tools/md2epub/send_to_kindle.py book.epub
```

#### Diagnose SMTP credentials

```sh
python tools/md2epub/check_credential.py
```

Connects, upgrades to TLS, authenticates, and prints each server response without sending mail.

#### Amazon Send to Kindle limits and silent failures

- **Approved sender list:** `smtp_user` must be listed under _Manage Your Content & Devices →
  Preferences → Personal Document Settings → Approved Personal Document Email List_. Unlisted
  senders are silently discarded without a bounce.
- **Email size limit:** **50 MB** (web upload supports 200 MB) and up to 25 attachments.
- **Valid zip check:** Rejects `.epub` files that do not start as a valid zip archive.
- **Direct `smtplib`:** Keeps passwords in-process over STARTTLS (port 587) or implicit SSL
  (port 465) instead of passing credentials to subprocess arguments.

---

## 3. Using the skills from an agent

After installing the skills into `~/.agents/skills/` (see [README.md](../README.md)), you can ask an
agent directly:

- _"Generate a 2-up PDF of `path/to/doc.md` and open it from temp for review."_
- _"Print `path/to/doc.md` 2 pages per sheet on A4."_
- _"Convert `path/to/doc.md` to an English EPUB with `--verify`."_
- _"Send `path/to/doc.epub` to my Kindle, running `--dry-run` first."_
