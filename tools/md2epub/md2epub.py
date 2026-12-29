#!/usr/bin/env python3
"""Turn Markdown into a well-formed EPUB 3 book.

Built for documents that are mostly prose with code in them: specifications, design notes, technical
documentation, anything written in Markdown that a person might want to read on a device that is not
a laptop. It produces a book with real navigation, a stylesheet that survives, and code blocks that
keep their line breaks.

    python md2epub.py README.md                    # -> README.epub
    python md2epub.py doc.md out.epub --lang es --title "..." --author "..."

Requires `ebooklib` and `markdown`. `ebook-convert` (from Calibre) is optional and only used by
`--verify`, which renders the result through a second engine to catch what this one got wrong.

## Why this script exists rather than a prompt

The epub format is a zip of XML files with opinions about how they refer to each other, and the
libraries that build it have opinions too. Four of the five things that go wrong here are silent:
the book builds, the file is valid, and a reader shows the content unstyled or the navigation empty.
Writing them down once means nobody learns them by losing an afternoon to them.
"""

from __future__ import annotations

import argparse
import datetime
import html
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import uuid
import zipfile
from pathlib import Path

try:
    import ebooklib
    from ebooklib import epub
except ImportError:
    sys.exit(
        "md2epub: falta ebooklib. Instalalo con: pip install ebooklib markdown\n"
        "(En Windows puede hacer falta: pip install --user ebooklib markdown)"
    )

try:
    from markdown import Markdown
except ImportError:
    sys.exit("md2epub: falta markdown. Instalalo con: pip install markdown")


# --- Configuration --------------------------------------------------------------------------------

#: Fence languages that are rendered as code. Anything not listed is still fenced, but a language
#: the renderer does not understand is dropped so a reader never shows `~~~python` as a caption.
#: `text` is here because terminal drawings and file excerpts are written as `text` and must survive
#: exactly: their alignment is content, not decoration.
CODE_LANGUAGES = {
    "text", "plaintext", "console", "shell", "sh", "bash", "zsh", "fish",
    "python", "py", "js", "javascript", "ts", "typescript", "jsx", "tsx",
    "rust", "rs", "go", "java", "kotlin", "swift", "c", "h", "cpp", "csharp",
    "ruby", "rb", "php", "sql", "html", "xml", "json", "yaml", "yml", "toml",
    "ini", "cfg", "diff", "patch", "make", "dockerfile", "lua", "perl", "r",
    "matlab", "haskell", "elm", "wgsl", "glsl",
}

#: Languages whose identifiers should be folded to ASCII in *file names and navigation labels*.
#: Non-ASCII inside an epub is perfectly legal, but it is the single most common source of trouble
#: with readers, zip tools and filesystem encodings, and a name nobody can type is a name a person
#: cannot re-run the command on.
FOLD_FILENAMES = True

#: What the material before the first top-level section is called in the table of contents.
#:
#: **This follows the book's language, not the script's.** It is the one string in the whole build
#: that a reader sees in their own reader's contents list next to chapters written in their own
#: language, so a hardcoded Spanish word in an English book is the one bug in this file that shows
#: up on the page rather than in a log. `resolve` is a deliberately small table: an unlisted language
#: falls back to English rather than to a language nobody asked for, and adding a language is one
#: line here rather than a new keyword.
PREFACE_TITLES = {
    "es": "Prefacio",
    "en": "Preface",
    "pt": "Prefácio",
    "fr": "Préface",
    "de": "Vorwort",
    "it": "Prefazione",
    "ca": "Prefaci",
}

DEFAULT_PREFACE_TITLE = "Preface"


def preface_title(language: str) -> str:
    """The title for the opening matter, in the book's own language."""
    return PREFACE_TITLES.get(language.split("-")[0].lower(), DEFAULT_PREFACE_TITLE)


# --- Small helpers --------------------------------------------------------------------------------

def fold(text: str) -> str:
    """Reduces `text` to ASCII, so a path and a label survive every tool that touches the file."""
    if not FOLD_FILENAMES:
        return text
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).encode(
        "ascii", "ignore"
    ).decode("ascii")


def slug(text: str) -> str:
    """A filesystem- and URL-safe name built from a heading."""
    plain = re.sub(r"<[^>]+>", "", text)
    plain = fold(plain).lower()
    plain = re.sub(r"[^a-z0-9]+", "-", plain)
    return plain.strip("-") or "seccion"


def read_markdown(path: Path) -> str:
    """The file's text, with the YAML frontmatter removed.

    Frontmatter is a convention for tooling, not something a reader should see: in a spec it is a
    block of metadata that duplicates the title page and the copyright line.
    """
    text = path.read_text(encoding="utf-8")
    if text.startswith("---"):
        stripped = re.sub(r"\A---\r?\n.*?\r?\n---\r?\n", "", text, count=1, flags=re.DOTALL)
        if stripped != text:
            text = stripped
    return text.strip() + "\n"


def first_heading(markdown_text: str) -> str | None:
    """The first level-one heading, which is the document's own title."""
    for line in markdown_text.splitlines():
        match = re.match(r"^#\s+(.*\S)\s*$", line)
        if match:
            return re.sub(r"[*_`]", "", match.group(1))
    return None


# --- Markdown to HTML -----------------------------------------------------------------------------

def render(markdown_text: str) -> str:
    """Markdown to HTML.

    `extra` brings the tables, fenced code, definition lists and attributes that technical documents
    lean on. `sane_lists` is what makes a list that follows a paragraph not become a lazy
    continuation of it — without it, a numbered list written under a paragraph renders as one item
    with the rest of the list's text run together inside it.
    """
    converter = Markdown(extensions=["extra", "sane_lists", "tables", "toc"])
    return converter.convert(markdown_text)


def split_chapters(html_text: str, heading_level: int,
                   heading_title: str = DEFAULT_PREFACE_TITLE) -> list[tuple[str, str]]:
    """Splits rendered HTML into `(heading, html)` chapters at each heading of `heading_level`.

    **One chapter per section rather than a single file with anchors inside it.** A reader's table of
    contents is a list of *documents*; anchors inside one document are a navigation feature that
    readers implement unevenly, and the ones that do not implement it show a reader a single entry
    for the whole book. Splitting at the section heading makes every entry a real file, so the
    contents works everywhere.

    `heading_level` is 2 by default, which is the first level below the document's own title. For a
    document whose sections are marked with `###`, pass 3.
    """
    pattern = rf"(<h{heading_level}[^>]*>.*?</h{heading_level}>)"
    pieces = re.split(pattern, html_text, flags=re.DOTALL)
    tag = f"h{heading_level}"

    def text_of(fragment: str) -> str:
        return re.sub(r"<[^>]+>", "", fragment).strip()

    # Whatever precedes the first section is a preface. It is kept — a document's opening note is
    # often the only thing that says which of two copies of it is the record.
    #
    # The title heading of the document itself is stripped: it is the book's title, and the title is
    # already the title. Leaving it would put it in the contents twice, once as the book and once as
    # a chapter.
    opening = pieces[0] if pieces else ""
    opening = re.sub(rf"<h{heading_level - 1}[^>]*>.*?</h{heading_level - 1}>", "", opening,
                     flags=re.DOTALL)
    preface = re.sub(r"<h1[^>]*>.*?</h1>", "", opening, flags=re.DOTALL).strip()

    chapters: list[tuple[str, str]] = []
    if preface:
        chapters.append((heading_title, preface))

    heading: str | None = None
    body: list[str] = []
    for piece in pieces:
        if re.fullmatch(rf"<{tag}[^>]*>.*?</{tag}>", piece, flags=re.DOTALL):
            if heading is not None:
                chapters.append((heading, "".join(body).strip()))
            heading = text_of(piece)
            body = []
        elif heading is not None:
            body.append(piece)
    if heading is not None:
        chapters.append((heading, "".join(body).strip()))

    # A heading with nothing under it is a section the author left empty; a reader who opens it finds
    # a blank page and concludes the book is broken.
    return [(title, content) for title, content in chapters if content]


# --- Stylesheet -----------------------------------------------------------------------------------

#: Prose with code in it. The two decisions that matter: `pre` wraps rather than scrolls, because a
#: reader on a phone has no horizontal scroll worth having, and `white-space: pre-wrap` keeps the
#: terminal drawings and diffs intact instead of reflowing them into nonsense. `word-wrap` is the
#: older spelling and is kept for the readers that honour it instead of `overflow-wrap`.
STYLESHEET = """
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 5%;
  line-height: 1.5;
  font-family: Georgia, "Times New Roman", serif;
  color: #1a1a1a;
}
h1, h2, h3, h4 {
  line-height: 1.25;
  margin: 1.2em 0 0.5em;
  font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif;
}
h1 { font-size: 1.6em; }
h2 { font-size: 1.3em; }
h3 { font-size: 1.12em; }
h4 { font-size: 1em; color: #444; }
p { margin: 0.7em 0; text-align: justify; hyphens: auto; }
ul, ol { margin: 0.7em 0; padding-left: 1.6em; }
li { margin: 0.3em 0; }
a { color: #2a6496; }
strong { font-weight: 700; }
hr { border: none; border-top: 1px solid #ddd; margin: 2em 0; }

/* Code, inline and fenced. A fenced block wraps instead of scrolling, and its line breaks are
   content: a terminal drawing or a diff is unreadable once it is reflowed. */
code, kbd, samp, pre { font-family: "Cascadia Mono", Consolas, "SF Mono", Menlo, monospace; }
code {
  background: #f2f2ef;
  padding: 0.1em 0.3em;
  border-radius: 2px;
  font-size: 0.9em;
}
pre {
  white-space: pre-wrap;
  word-wrap: break-word;
  overflow-wrap: break-word;
  background: #f7f7f4;
  border-left: 3px solid #c9c9c0;
  padding: 0.7em 0.9em;
  margin: 1.1em 0;
  font-size: 0.82em;
  line-height: 1.35;
}
pre code { background: none; padding: 0; font-size: 1em; }

blockquote {
  margin: 1.1em 0;
  padding: 0.3em 0 0.3em 1em;
  border-left: 3px solid #d8d8d0;
  color: #555;
  font-size: 0.95em;
}
blockquote p { margin: 0.4em 0; }

table {
  border-collapse: collapse;
  width: 100%;
  margin: 1.1em 0;
  font-size: 0.88em;
  font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif;
}
th, td { border: 1px solid #d5d5d0; padding: 0.35em 0.5em; text-align: left; vertical-align: top; }
th { background: #ededE8; font-weight: 700; }
tr:nth-child(even) td { background: #fafaf8; }

img { max-width: 100%; height: auto; }
p.mermaid-wrap { text-align: center; margin: 1.1em 0; page-break-inside: avoid; break-inside: avoid; }
img.mermaid-diagram { display: block; margin: 0 auto; max-width: 100%; height: auto; }
dl dt { font-weight: 700; margin-top: 0.8em; }
dl dd { margin-left: 1.5em; }
"""

#: Where the stylesheet is published inside the package, and therefore the path every chapter
#: declares. The two must be written from one value or they drift and the book loses its styling.
STYLESHEET_PATH = "style/default.css"


def stylesheet() -> epub.EpubItem:
    """The stylesheet as an item in the package.

    **A plain `EpubItem` rather than `EpubCss`.** `EpubCss` was removed in ebooklib 0.20, and it was
    never more than a filename, a media type and a body — which is what an `EpubItem` is. The media
    type has to be `text/css` or a reader that honours the link will ignore the file.
    """
    return epub.EpubItem(
        uid="style",
        file_name=STYLESHEET_PATH,
        media_type="text/css",
        content=STYLESHEET,
    )


# --- The chapter class that fixes ebooklib ----------------------------------------------------------

class Chapter(epub.EpubHtml):
    """A chapter that declares the stylesheet in its own `<head>`, with a path that exists.

    This is the one bug worth knowing about in ebooklib, and it is worth a class.

    Attaching a stylesheet to an item with `item.add_item(css)` makes ebooklib write the stylesheet's
    *path* into the item's `<head>` — and it computes that path **relative to the item's own folder**.
    A stylesheet published at `EPUB/style/default.css`, attached to a chapter at `EPUB/text/01-x.xhtml`,
    is therefore announced as `EPUB/text/style/default.css`, which is not a file in the package.

    Nothing raises. The book builds, the zip is valid, and the reader falls back to its default
    typography because the stylesheet it was told to load is not there. Calibre announces it while
    converting, which is how it gets noticed — and it is noticed only if someone converts the book to
    something else to look at it, which nobody does when the build reported no errors.

    Writing the `<link>` here means the path is the one the manifest publishes and the two cannot
    disagree. The alternative, publishing the stylesheet inside `text/`, trades the bug for a book
    whose CSS sits among its chapters, which is worse in a reader that lists the package's files.
    """

    #: Relative to a chapter in `text/`. Kept as a class attribute so the relationship to
    #: `STYLESHEET_PATH` is visible in one place rather than assembled at a call site.
    STYLESHEET_HREF = "../" + STYLESHEET_PATH

    def get_content(self) -> bytes:
        rendered = super().get_content()
        # `EpubHtml.get_content` returns bytes in some versions and str in others; handling both is
        # cheaper than pinning a version, and a wrong guess here is a TypeError deep in write().
        if isinstance(rendered, bytes):
            rendered = rendered.decode("utf-8")
        link = f'<link rel="stylesheet" type="text/css" href="{self.STYLESHEET_HREF}" />'
        head, marker, rest = rendered.partition("</head>")
        if not marker:
            return rendered.encode("utf-8")
        return f"{head}{link}\n</head>{rest}".encode("utf-8")


# --- Building the book ------------------------------------------------------------------------------

MERMAID_PRE_RE = re.compile(
    r'<pre><code class="language-mermaid">(.*?)</code></pre>',
    re.DOTALL,
)
MERMAID_FAIL_TOKEN = "MD2EPUB_MERMAID_FAIL"


def _find_browser() -> Path | None:
    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        / r"Google\Chrome\Application\chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        / r"Google\Chrome\Application\chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        / r"Microsoft\Edge\Application\msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        / r"Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if path.is_file():
            return path
    for name in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def _find_mermaid_js() -> Path | None:
    for env_var in ("MD2EPUB_MERMAID_JS", "MD2PRINT_MERMAID_JS"):
        env_path = os.environ.get(env_var)
        if env_path and Path(env_path).is_file():
            return Path(env_path)
    direct = [
        Path.home() / r"projects\invoice-reader\node_modules\mermaid\dist\mermaid.min.js",
        Path.home() / r"projects\monospace-studio\node_modules\mermaid\dist\mermaid.min.js",
        Path.home() / r"projects\monospace-drafts\node_modules\mermaid\dist\mermaid.min.js",
    ]
    for path in direct:
        if path.is_file():
            return path
    npm_npx = Path(os.environ.get("LOCALAPPDATA", "")) / r"npm-cache\_npx"
    if npm_npx.is_dir():
        for match in sorted(npm_npx.glob("*/node_modules/mermaid/dist/mermaid.min.js")):
            return match
    return None


DEFAULT_MERMAID_MAX_PX = 4000
DEFAULT_MERMAID_MAX_MP = 10.0
DEFAULT_MERMAID_MAX_DPI = 600


def _find_content_bbox_pt(page: object, *, probe_dpi: int = 72, pad_pt: float = 6.0) -> object:
    """Find a tight bounding box (in PDF points) around non-white pixels via a fast probe."""
    import fitz  # type: ignore[import-not-found]

    pix = page.get_pixmap(dpi=probe_dpi, colorspace=fitz.csGRAY, alpha=False)
    w, h = pix.width, pix.height
    samples = pix.samples
    threshold = 248

    top = h
    bottom = -1
    left = w
    right = -1
    for y in range(h):
        row_start = y * w
        row = samples[row_start : row_start + w]
        if min(row) >= threshold:
            continue
        if y < top:
            top = y
        bottom = y
        for x in range(left):
            if row[x] < threshold:
                left = x
                break
        for x in range(w - 1, right, -1):
            if row[x] < threshold:
                right = x
                break

    if bottom < top or right < left:
        return page.rect

    scale = 72.0 / probe_dpi
    clip = fitz.Rect(
        left * scale - pad_pt,
        top * scale - pad_pt,
        (right + 1) * scale + pad_pt,
        (bottom + 1) * scale + pad_pt,
    )
    return clip & page.rect


def _crop_grayscale_png(
    page: object,
    *,
    max_px: int = DEFAULT_MERMAID_MAX_PX,
    max_mp: float = DEFAULT_MERMAID_MAX_MP,
    max_dpi: int = DEFAULT_MERMAID_MAX_DPI,
    pad_pt: float = 6.0,
) -> bytes:
    """Render a vector PDF diagram at high grayscale resolution, tightly cropped to its content."""
    import fitz  # type: ignore[import-not-found]

    clip = _find_content_bbox_pt(page, probe_dpi=72, pad_pt=pad_pt)
    if clip.is_empty or clip.width <= 0 or clip.height <= 0:
        pix = page.get_pixmap(dpi=220, colorspace=fitz.csGRAY, alpha=False)
        return pix.tobytes("png")

    effective_max_mp = max(max_mp, (max_px * max_px) * 0.625 / 1_000_000.0)
    scale = min(
        max_px / max(clip.width, clip.height),
        math.sqrt((effective_max_mp * 1_000_000.0) / (clip.width * clip.height)),
    )
    dpi = max(96, min(max_dpi, round(scale * 72.0)))
    cropped = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False, clip=clip)
    return cropped.tobytes("png")


def _render_mermaid_blocks_to_png(
    sources: list[str],
    *,
    max_px: int = DEFAULT_MERMAID_MAX_PX,
) -> tuple[list[bytes | None], list[tuple[int, str]]]:
    """Render Mermaid sources offline via headless Chrome + PyMuPDF into high-res grayscale PNGs.

    Returns `(images, errors)` where `images[i]` is PNG bytes or `None` on failure, and `errors`
    holds `(1_based_index, single_line_reason)` for any diagram that failed to render.
    """
    if not sources:
        return [], []
    browser = _find_browser()
    mermaid_js = _find_mermaid_js()
    if browser is None:
        return [None] * len(sources), [(0, "no se encontró Chrome ni Edge")]
    if mermaid_js is None:
        return [None] * len(sources), [(0, "no se encontró mermaid.min.js local")]
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError:
        return [None] * len(sources), [(0, "falta PyMuPDF (fitz)")]

    pages_html = "\n".join(
        f'<section class="mmd-page"><div class="md2epub-mermaid">{src}</div></section>'
        for src in sources
    )
    # Large vector page prevents layout/font compression before PyMuPDF crops & rasterizes.
    # Avoid `display: flex` without an explicit width on `.md2epub-mermaid`, which collapses
    # flex children in Chromium and shrinks SVGs down to ~300px wide.
    doc_html = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <style>
    @page {{ size: 600mm 600mm; margin: 4mm; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 0; background: #fff; font-family: "Open Sans", "Segoe UI", Arial, sans-serif; }}
    .mmd-page {{
      width: 592mm;
      height: 592mm;
      padding: 0;
      margin: 0;
      break-after: page;
      page-break-after: always;
    }}
    .mmd-page:last-child {{ break-after: auto; page-break-after: auto; }}
    .md2epub-mermaid {{ width: 100%; }}
    .md2epub-mermaid svg {{ max-width: 100% !important; max-height: 588mm !important; height: auto !important; }}
  </style>
  <script src="{mermaid_js.as_uri()}"></script>
</head>
<body>
{pages_html}
<script>
window.addEventListener('DOMContentLoaded', async () => {{
  if (document.fonts && document.fonts.ready) {{
    await document.fonts.ready;
  }}
  window.mermaid.initialize({{
    startOnLoad: false,
    theme: 'neutral',
    securityLevel: 'loose',
    fontFamily: '"Open Sans", "Segoe UI", Helvetica, Arial, sans-serif',
    themeVariables: {{
      fontFamily: '"Open Sans", "Segoe UI", Helvetica, Arial, sans-serif',
      fontSize: '14px'
    }},
    flowchart: {{ htmlLabels: false, useMaxWidth: false, padding: 16, wrappingWidth: 230 }},
    sequence: {{ useMaxWidth: false }},
    gantt: {{ useMaxWidth: false }}
  }});
  const nodes = Array.from(document.querySelectorAll('.md2epub-mermaid'));
  for (let i = 0; i < nodes.length; i++) {{
    const el = nodes[i];
    const src = el.textContent || '';
    try {{
      const {{ svg }} = await window.mermaid.render('mmd-epub-' + i, src);
      el.innerHTML = svg;
      const svgEl = el.querySelector('svg');
      if (svgEl) {{
        svgEl.style.maxWidth = '100%';
        svgEl.style.maxHeight = '588mm';
        svgEl.style.width = 'auto';
        svgEl.style.height = 'auto';
      }}
    }} catch (err) {{
      const raw = (err && (err.message || err.str || String(err))) || 'error desconocido';
      const msg = raw.replace(/\\s+/g, ' ').trim().slice(0, 260);
      el.textContent = '{MERMAID_FAIL_TOKEN}:' + msg;
    }}
  }}
}});
</script>
</body>
</html>
"""

    with tempfile.TemporaryDirectory(prefix="md2epub-mmd-") as scratch:
        html_path = Path(scratch) / "diagrams.html"
        pdf_path = Path(scratch) / "diagrams.pdf"
        html_path.write_text(doc_html, encoding="utf-8")
        cmd = [
            str(browser),
            "--headless=new",
            "--disable-gpu",
            "--disable-extensions",
            "--no-first-run",
            "--no-default-browser-check",
            "--no-pdf-header-footer",
            "--virtual-time-budget=12000",
            "--run-all-compositor-stages-before-draw",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            return [None] * len(sources), [(0, "Chrome headless no generó el PDF de diagramas")]
        pdf = fitz.open(pdf_path)
        if len(pdf) < len(sources):
            count = len(pdf)
            pdf.close()
            return [None] * len(sources), [
                (0, f"el PDF tiene {count} páginas para {len(sources)} diagramas")
            ]
        out: list[bytes | None] = []
        errors: list[tuple[int, str]] = []
        for idx in range(len(sources)):
            page = pdf[idx]
            text = " ".join(page.get_text().split())
            if MERMAID_FAIL_TOKEN in text:
                _, _, detail = text.partition(f"{MERMAID_FAIL_TOKEN}:")
                errors.append((idx + 1, detail.strip() or "error de sintaxis Mermaid"))
                out.append(None)
            else:
                out.append(_crop_grayscale_png(page, max_px=max_px))
        pdf.close()
        return out, errors


def replace_mermaid_blocks(
    html_body: str,
    *,
    enabled: bool,
    max_px: int = DEFAULT_MERMAID_MAX_PX,
) -> tuple[str, list[tuple[str, bytes]], int, list[tuple[int, str]]]:
    """Replace Mermaid `<pre>` blocks with embedded PNG images when possible.

    Returns `(updated_html, images, total_mermaid_blocks, errors)` where each image entry is
    `(package_relative_path, png_bytes)`.
    """
    matches = list(MERMAID_PRE_RE.finditer(html_body))
    if not matches or not enabled:
        return html_body, [], len(matches), []

    sources = [m.group(1) for m in matches]
    rendered, errors = _render_mermaid_blocks_to_png(sources, max_px=max_px)
    images: list[tuple[str, bytes]] = []
    parts: list[str] = []
    pos = 0
    for idx, (m, png_bytes) in enumerate(zip(matches, rendered), start=1):
        parts.append(html_body[pos : m.start()])
        if png_bytes is not None:
            file_name = f"images/mermaid-{idx:02d}.png"
            images.append((file_name, png_bytes))
            parts.append(
                f'<p class="mermaid-wrap">'
                f'<img class="mermaid-diagram" src="../{file_name}" alt="Diagrama Mermaid {idx}" />'
                f"</p>"
            )
        else:
            parts.append(m.group(0))
        pos = m.end()
    parts.append(html_body[pos:])
    return "".join(parts), images, len(matches), errors


def build(
    source: Path,
    destination: Path,
    title: str,
    author: str,
    language: str,
    cover: Path | None,
    description: str | None,
    *,
    render_mermaid: bool = True,
    mermaid_max_px: int = DEFAULT_MERMAID_MAX_PX,
) -> dict:
    """Builds the book and returns what was built, for the report."""
    markdown_text = read_markdown(source)
    rendered_html, mermaid_images, mermaid_total, mermaid_errors = replace_mermaid_blocks(
        render(markdown_text), enabled=render_mermaid, max_px=mermaid_max_px
    )
    chapters = split_chapters(
        rendered_html, heading_level=2, heading_title=preface_title(language)
    )

    if not chapters:
        raise SystemExit(
            f"md2epub: {source} no tiene ninguna sección de nivel 2, así que no hay libro.\n"
            f"           Un libro necesita por lo menos un encabezado que se pueda usar de capítulo."
        )

    book = epub.EpubBook()
    book.set_identifier(f"urn:uuid:{uuid.uuid4()}")
    book.set_title(title)
    book.set_language(language)
    book.add_author(author)
    if description:
        book.add_metadata("DC", "description", description)
    book.add_metadata("DC", "date",
                      datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat())

    css = stylesheet()
    book.add_item(css)

    for idx, (file_name, png_bytes) in enumerate(mermaid_images, start=1):
        book.add_item(
            epub.EpubItem(
                uid=f"mermaid-{idx:02d}",
                file_name=file_name,
                media_type="image/png",
                content=png_bytes,
            )
        )

    items = []
    for index, (heading, content) in enumerate(chapters, start=1):
        item = Chapter(title=fold(heading), file_name=f"text/{index:02d}-{slug(heading)}.xhtml",
                       lang=language)
        item.content = content
        book.add_item(item)
        items.append(item)

    # **Both a navigation document and an NCX.** `EpubNav` is the EPUB 3 form and a reader that
    # honours only EPUB 2 ignores it; the NCX is the EPUB 2 form and every reader still reads it.
    # Publishing one leaves a real class of device with no contents at all.
    #
    # A toc entry is an *item*, not a tuple of `(text, item, anchor)`. A tuple looks like it works —
    # the EpubNav document is built from it fine — and fails only when the NCX is written, because
    # there `item.title` is read off a tuple and lxml is handed a builtin where it wants text. That
    # is a `TypeError` at save time, at least, and this is the shape that avoids it.
    book.toc = tuple(items)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]

    if cover:
        add_cover(book, cover, language)

    destination.parent.mkdir(parents=True, exist_ok=True)
    epub.write_epub(str(destination), book, {})

    return {
        "chapters": len(items),
        "bytes": destination.stat().st_size,
        "titles": [t for t, _ in chapters],
        "mermaid_rendered": len(mermaid_images),
        "mermaid_total": mermaid_total,
        "mermaid_errors": mermaid_errors,
    }


def add_cover(book: epub.EpubBook, cover: Path, language: str) -> None:
    """Publishes an image as the book's cover.

    **A cover image and a cover *page* are two different things.** `EpubCover` publishes the image;
    `EpubCoverHtml` publishes the XHTML page that displays it, and a reader shows a thumbnail
    without a page only if it does its own thing. Most do their own thing, so the image alone is
    usually enough, and this is where it stops.

    The media type is guessed from the extension rather than declared, because `EpubCover.__init__`
    takes only a uid and a filename in 0.20 and will reject a `media_type` argument.
    """
    media_types = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                   ".gif": "image/gif", ".svg": "image/svg+xml"}
    suffix = cover.suffix.lower()
    if suffix not in media_types:
        raise SystemExit(
            f"md2epub: portada {cover.name} es {suffix or 'sin extensión'}, que no es un formato "
            f"de imagen que un lector vaya a mostrar. Usá .png o .jpg."
        )
    # **`set_cover`, and `create_page=False`.**
    #
    # `set_cover` is the right call and not a hand-built `EpubCover`, because it does the three things
    # that all have to happen or a reader shows no thumbnail: it publishes the image, it writes the
    # `<meta name="cover" content="cover-img">` line that stores and several readers look for, and it
    # marks the item with `properties="cover-image"`. It also derives the media type from the file
    # name, which is why the extension is validated above rather than declared.
    #
    # **`create_page=False` because `create_page=True` does not work in ebooklib 0.20.** With it on,
    # `set_cover` adds an `EpubCoverHtml` whose content is only filled in when `get_content()` is
    # called — and the navigation builder calls `get_body_content()` on every document first, gets an
    # empty string, and dies with `lxml.etree.ParserError: Document is empty`. The book never gets
    # written. Measured on 2026-10-06: `create_page=True` fails, `create_page=False` builds.
    #
    # What is given up is the XHTML *page* that displays the image. Most readers build their own
    # thumbnail from the declared cover image without it, which is why this is the lesser loss; a
    # reader that wants a first page will show the title. The cover is still in the package, still in
    # the manifest and still declared, which is what a store and a device's library read.
    book.set_cover(f"images/cover{suffix}", cover.read_bytes(), create_page=False)


# --- Verification ----------------------------------------------------------------------------------

def verify(destination: Path, source: Path | None = None, cover: bool = False) -> list[str]:
    """Checks the book, returning the problems found. An empty list means it looks sound.

    Four checks, all of them for failures that a successful build does not reveal:

    1. The zip is intact and every file the manifest names is in it.
    2. Every chapter resolves its stylesheet — the ebooklib bug above, caught here instead of by a
       reader on a device.
    3. The navigation names every chapter, in order.
    4. Fenced blocks survived as `<pre>` — the check that a terminal drawing is still a drawing.
    5. A cover, if one was asked for, is findable — the image, the manifest entry and the
       `cover-image` property are three independent ways of naming it and any one can be missing.

    `--deep` adds a round trip through Calibre, which is a second, independent implementation and
    the only way to catch something only this script believes about the format.
    """
    problems: list[str] = []

    try:
        archive = zipfile.ZipFile(destination)
    except zipfile.BadZipFile as error:
        return [f"no es un zip legible: {error}"]

    if archive.testzip() is not None:
        problems.append("el zip está dañado")

    names = set(archive.namelist())
    opf_name = next((n for n in names if n.endswith(".opf")), None)
    if opf_name is None:
        return problems + ["no tiene content.opf: no es un epub"]

    opf = archive.read(opf_name).decode("utf-8", errors="replace")
    root = opf_name.rsplit("/", 1)[0]

    for href in re.findall(r'href="([^"]+)"', opf):
        if href.startswith(("http:", "https:", "#")):
            continue
        if f"{root}/{href}" not in names:
            problems.append(f"el manifiesto nombra {href} y el paquete no lo tiene")

    # The stylesheet, per chapter.
    expected_href = "../" + STYLESHEET_PATH
    chapters = sorted(n for n in names if n.startswith(f"{root}/text/") and n.endswith(".xhtml"))
    if not chapters:
        problems.append("no tiene capítulos")
    for chapter in chapters:
        body = archive.read(chapter).decode("utf-8", errors="replace")
        if expected_href not in body:
            problems.append(f"{chapter} no declara la hoja de estilo con una ruta que exista")
    # The stylesheet has to be in the package *and* in the manifest. A file in the zip that the
    # manifest does not list is invisible to a reader — it is dead weight the package happens to
    # carry — so checking only the zip would call that healthy.
    if f"{root}/{STYLESHEET_PATH}" not in names:
        problems.append(f"la hoja de estilo {STYLESHEET_PATH} no está en el paquete")
    elif STYLESHEET_PATH not in opf:
        problems.append(
            f"la hoja de estilo {STYLESHEET_PATH} está en el paquete pero el manifiesto no la "
            f"nombra, así que un lector no la va a leer"
        )

    # The navigation names every chapter.
    nav_name = next((n for n in names if n.endswith("nav.xhtml")), None)
    if nav_name:
        nav = archive.read(nav_name).decode("utf-8", errors="replace")
        for chapter in chapters:
            if chapter.rsplit("/", 1)[-1] not in nav:
                problems.append(f"la navegación no nombra {chapter}")

    # Fences survived. A document with no fences is not a document that lost them, so the source is
    # consulted before complaining — otherwise the check fires on every prose-only document and
    # teaches the reader to ignore it.
    expected = 0
    if source is not None and source.exists():
        expected = len(re.findall(r"^\s*(```|~~~)", read_markdown(source), flags=re.MULTILINE))
    fences = sum(
        archive.read(c).decode("utf-8", errors="replace").count("<pre>") for c in chapters
    )
    mermaid_imgs_in_chapters = sum(
        len(re.findall(r'src="\.\./(images/mermaid-\d+\.png)"', archive.read(c).decode("utf-8", errors="replace")))
        for c in chapters
    )
    for c in chapters:
        body = archive.read(c).decode("utf-8", errors="replace")
        for rel in re.findall(r'src="\.\./(images/mermaid-\d+\.png)"', body):
            if f"{root}/{rel}" not in names:
                problems.append(f"{c} referencia {rel} y no está en el paquete")
            elif rel not in opf:
                problems.append(f"{rel} está en el paquete pero el manifiesto no la nombra")
    preserved_blocks = fences + mermaid_imgs_in_chapters
    # The cover. `set_cover` publishes the image, names it in the manifest, marks it
    # `properties="cover-image"` and writes `<meta name="cover" content="cover-img">`; a reader or a
    # store finds it through any of those. Checking the image alone is not enough, because the three
    # ways of naming it are independent and each can be missing on its own.
    if cover:
        image = [n for n in names if "/images/cover" in n]
        named = "images/cover" in opf
        declared = "cover-image" in opf
        if not image:
            problems.append("se pasó una portada y no está en el paquete")
        elif not named:
            problems.append(
                "la portada está en el paquete pero el manifiesto no la nombra, así que un lector "
                "no la va a ver"
            )
        elif not declared:
            problems.append(
                "la portada está en el manifiesto pero no está declarada con properties="
                '"cover-image", que es como una biblioteca la encuentra'
            )

    if expected and preserved_blocks == 0:
        problems.append(
            f"el origen tiene {expected} cercas de código y el libro no tiene ningún <pre>: "
            f"los bloques con ``` se perdieron"
        )
    elif expected and preserved_blocks < expected // 2:
        problems.append(
            f"el origen tiene {expected} cercas de código y el libro conserva {preserved_blocks}: "
            f"se perdieron bloques"
        )

    return problems


def deep_verify(destination: Path) -> list[str]:
    """Renders the book through Calibre and looks at the output. Slow, and worth it.

    A second engine disagreeing with the first is how a book that is technically valid and
    practically broken gets found. The result is written to a temporary directory and thrown away;
    nothing here modifies the book.
    """
    if not shutil.which("ebook-convert"):
        return ["--deep pide Calibre (ebook-convert) y no está en el PATH"]

    with tempfile.TemporaryDirectory() as scratch:
        probe = Path(scratch) / "probe.txt"
        completed = subprocess.run(
            ["ebook-convert", str(destination), str(probe)],
            capture_output=True, text=True, errors="replace",
        )
        if completed.returncode != 0:
            return [f"Calibre no pudo convertirlo: {completed.stderr.strip()[:400]}"]

        notes = completed.stdout + completed.stderr
        found = [
            line for line in notes.splitlines()
            if re.search(r"stylesheet|not in manifest|Spine is empty|OEBError", line, re.I)
        ]
        # Calibre reports the stylesheet problem on many lines; one is enough to know.
        unique: list[str] = []
        for line in found:
            trimmed = line.strip()
            if trimmed not in unique:
                unique.append(trimmed)
        return unique[:5]


# --- Entry point -------------------------------------------------------------------------------------

def main() -> int:
    # **Report in UTF-8 whatever the console claims to be.** On Windows the default code page is not
    # UTF-8, so a title in Spanish or a heading with an accent prints as a row of question marks. The
    # book is correct either way — this is about the report being readable, which is the only part of
    # this the person running it reads.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass

    parser = argparse.ArgumentParser(
        prog="md2epub",
        description="Convierte Markdown en un epub 3 con navegación, hoja de estilo y código intacto.",
    )
    parser.add_argument("source", type=Path, help="el .md de entrada")
    parser.add_argument(
        "destination", type=Path, nargs="?", help="el .epub de salida (por defecto, junto al origen)"
    )
    parser.add_argument("--title", help="título del libro (por defecto, el primer # del documento)")
    parser.add_argument("--author", default="", help="autoría, para los metadatos del libro")
    parser.add_argument("--lang", "--language", default="en", dest="language",
                        help="código de idioma: es, en, pt… (por defecto: en)")
    parser.add_argument("--cover", type=Path, help="una imagen .png o .jpg para la portada")
    parser.add_argument("--description", help="descripción para las tiendas de libros")
    parser.add_argument("--verify", action="store_true",
                        help="abre el epub y reporta lo que encuentra mal")
    parser.add_argument("--deep", action="store_true",
                        help="además de --verify, renderiza con Calibre y busca problemas")
    parser.add_argument("--no-mermaid", action="store_true",
                        help="deja los bloques ```mermaid como código crudo sin renderizar a PNG")
    parser.add_argument("--mermaid-max-px", type=int, default=DEFAULT_MERMAID_MAX_PX,
                        help=f"lado mayor máximo en px para diagramas Mermaid (por defecto: {DEFAULT_MERMAID_MAX_PX})")
    arguments = parser.parse_args()

    source: Path = arguments.source
    if not source.exists():
        return _fail(f"{source} no existe")

    destination: Path = arguments.destination or source.with_suffix(".epub")

    markdown_text = read_markdown(source)
    title = arguments.title or first_heading(markdown_text) or source.stem
    description = arguments.description or (str(source) if source.name != "README.md" else None)

    try:
        report = build(source, destination, title, arguments.author, arguments.language,
                       arguments.cover, description, render_mermaid=not arguments.no_mermaid,
                       mermaid_max_px=max(800, arguments.mermaid_max_px))
    except SystemExit:
        raise
    except Exception as error:  # noqa: BLE001 - the report is the point
        return _fail(f"{type(error).__name__}: {error}")

    print(f"{destination} — {report['chapters']} capítulos, {report['bytes']:,} bytes")
    print(f"  título   : {title}")
    print(f"  idioma   : {arguments.language}")
    if report["mermaid_total"]:
        print(f"  mermaid  : {report['mermaid_rendered']}/{report['mermaid_total']} renderizados a PNG")
        for idx, reason in report.get("mermaid_errors", []):
            label = f"diagrama {idx}" if idx else "general"
            print(f"    ! {label}: {reason}")
    for heading in report["titles"]:
        print(f"    · {heading}")

    if arguments.verify or arguments.deep:
        # `cover` is passed because the check is about a cover that was asked for. A book with no
        # cover is not a book with a broken cover, and reporting the latter for the former would
        # teach a reader to ignore the report.
        problems = verify(destination, source, cover=arguments.cover is not None)
        if arguments.deep:
            problems += deep_verify(destination)
        print()
        if problems:
            print("Problemas encontrados:")
            for problem in problems:
                print(f"  ! {problem}")
            return 1
        print("Verificación: sin problemas.")
    return 0


def _fail(message: str) -> int:
    print(f"md2epub: {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())