#!/usr/bin/env python3
"""Render a Markdown file to a GitHub/Typora-styled PDF (default 2-up landscape) and optionally print it.

Uses tools already installed on Windows:
- Python stdlib + markdown-it-py + pygments + PyMuPDF (fitz)
- Headless Chrome/Edge for HTML -> PDF rendering (with optional local Mermaid)
- SumatraPDF for silent direct printing (when --print is passed)
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None  # type: ignore[assignment]

try:
    from markdown_it import MarkdownIt
except ImportError:
    MarkdownIt = None  # type: ignore[assignment,misc]

try:
    from pygments import highlight
    from pygments.formatters import HtmlFormatter
    from pygments.lexers import TextLexer, get_lexer_by_name
    from pygments.util import ClassNotFound
except ImportError:
    highlight = None  # type: ignore[assignment]
    HtmlFormatter = None  # type: ignore[assignment,misc]
    TextLexer = None  # type: ignore[assignment,misc]
    get_lexer_by_name = None  # type: ignore[assignment]
    ClassNotFound = Exception  # type: ignore[assignment,misc]

SCRIPT_DIR = Path(__file__).resolve().parent
CSS_PATH = SCRIPT_DIR / "github-print.css"

PAPER_MM: dict[str, tuple[float, float]] = {
    "a4": (210.0, 297.0),
    "letter": (215.9, 279.4),
}

PT_PER_MM = 72.0 / 25.4
BOX_CHARS_RE = re.compile(r"[\u2500-\u257f\u2580-\u259f\u25a0-\u25ff]")
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)
ALERT_RE = re.compile(
    r"<blockquote>\s*<p>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(?:<br\s*/?>|\r?\n)?\s*",
    re.IGNORECASE,
)
TASK_ITEM_RE = re.compile(
    r"<li>(\s*(?:<p>)?\s*)\[([ xX])\]\s+",
)
MERMAID_BLOCK_RE = re.compile(
    r'<pre><code class="language-mermaid">(.*?)</code></pre>',
    re.DOTALL,
)
IMG_SRC_RE = re.compile(r'(<img\b[^>]*?\bsrc=")([^"]+)(")', re.IGNORECASE)
FIRST_H1_RE = re.compile(r"^#\s+(.+?)\s*#*\s*$", re.MULTILINE)
DEFAULT_CONFIG_PATH = Path.home() / ".md2print.toml"
DEFAULT_PAPER = "a4"
CONFIG_SETTINGS: dict[str, str] = {
    "printer": "MD2PRINT_PRINTER",
    "paper": "MD2PRINT_PAPER",
}


def ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            with contextlib.suppress(Exception):
                stream.reconfigure(encoding="utf-8", errors="replace")


def find_browser() -> Path | None:
    candidates = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / r"Google\Chrome\Application\chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / r"Google\Chrome\Application\chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / r"Microsoft\Edge\Application\msedge.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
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


def find_sumatra() -> Path | None:
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / r"SumatraPDF\SumatraPDF.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / r"SumatraPDF\SumatraPDF.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / r"SumatraPDF\SumatraPDF.exe",
    ]
    for path in candidates:
        if path.is_file():
            return path
    found = shutil.which("SumatraPDF")
    return Path(found) if found else None


_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
from tools._mermaid import find_mermaid_js  # noqa: E402


def typora_open_sans_font_faces() -> str:
    """Reuse Typora's locally installed Open Sans woff2 files when available."""
    base = Path(os.environ.get("APPDATA", "")) / r"Typora\themes\github"
    mapping = [
        ("normal", "400", "open-sans-v17-latin-ext_latin-regular.woff2"),
        ("italic", "400", "open-sans-v17-latin-ext_latin-italic.woff2"),
        ("normal", "700", "open-sans-v17-latin-ext_latin-700.woff2"),
        ("italic", "700", "open-sans-v17-latin-ext_latin-700italic.woff2"),
    ]
    blocks: list[str] = []
    for style, weight, filename in mapping:
        fpath = base / filename
        if fpath.is_file():
            blocks.append(
                "@font-face {"
                " font-family: 'Open Sans';"
                f" font-style: {style};"
                f" font-weight: {weight};"
                f" src: url('{fpath.as_uri()}') format('woff2');"
                " }"
            )
    return "\n".join(blocks)


def split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            meta[key] = value
    return meta, text[match.end() :]


def guess_lang(text: str) -> str:
    sample = text[:4000].lower()
    es_hits = sum(
        sample.count(tok)
        for tok in (" de ", " que ", " la ", " el ", " en ", " los ", " las ", " para ", " con ")
    )
    en_hits = sum(
        sample.count(tok)
        for tok in (" the ", " and ", " to ", " of ", " in ", " for ", " with ", " that ", " is ")
    )
    return "es" if es_hits >= en_hits else "en"


def extract_title(meta: dict[str, str], body_md: str, fallback: str) -> str:
    if meta.get("title"):
        return meta["title"]
    match = FIRST_H1_RE.search(body_md)
    if match:
        return re.sub(r"`([^`]+)`", r"\1", match.group(1)).strip()
    return fallback


def highlight_code(code: str, lang: str, _attrs: str) -> str:
    if lang.strip().lower() == "mermaid":
        return f'<pre><code class="language-mermaid">{html.escape(code)}</code></pre>'
    clean_lang = lang.strip().split()[0].lower() if lang.strip() else ""
    if not clean_lang or clean_lang in ("text", "txt", "plain", "ascii", "diagram"):
        return f"<pre><code>{html.escape(code)}</code></pre>"
    try:
        lexer = get_lexer_by_name(clean_lang, stripall=False)
    except ClassNotFound:
        lexer = TextLexer(stripall=False)
        return f"<pre><code>{html.escape(code)}</code></pre>"
    formatter = HtmlFormatter(nowrap=True, noclasses=False)
    highlighted = highlight(code, lexer, formatter)
    return f'<pre class="highlight"><code>{highlighted}</code></pre>'


def transform_alerts(rendered_html: str) -> str:
    labels = {
        "NOTE": "Note",
        "TIP": "Tip",
        "IMPORTANT": "Important",
        "WARNING": "Warning",
        "CAUTION": "Caution",
    }

    def repl(match: re.Match[str]) -> str:
        kind = match.group(1).upper()
        cls = kind.lower()
        return (
            f'<div class="markdown-alert markdown-alert-{cls}">'
            f'<p class="markdown-alert-title">{labels[kind]}</p><p>'
        )

    out = rendered_html
    # Convert opening tag and the matching closing </blockquote> for alert blocks.
    pos = 0
    result: list[str] = []
    while True:
        m = ALERT_RE.search(out, pos)
        if not m:
            result.append(out[pos:])
            break
        result.append(out[pos : m.start()])
        result.append(repl(m))
        # Find matching </blockquote> considering nested blockquotes
        depth = 1
        scan = m.end()
        token_re = re.compile(r"</?blockquote\b[^>]*>", re.IGNORECASE)
        close_at = -1
        for tok in token_re.finditer(out, scan):
            if tok.group(0).startswith("</"):
                depth -= 1
                if depth == 0:
                    close_at = tok.start()
                    result.append(out[scan:close_at])
                    result.append("</div>")
                    pos = tok.end()
                    break
            else:
                depth += 1
        if close_at == -1:
            result.append(out[scan:])
            break
    return "".join(result)


def transform_task_lists(rendered_html: str) -> str:
    def repl(match: re.Match[str]) -> str:
        prefix = match.group(1)
        checked = " checked" if match.group(2).lower() == "x" else ""
        return f'<li class="task-list-item">{prefix}<input type="checkbox" disabled{checked} />'

    return TASK_ITEM_RE.sub(repl, rendered_html)


def resolve_images(rendered_html: str, base_dir: Path) -> tuple[str, list[str]]:
    missing: list[str] = []

    def repl(match: re.Match[str]) -> str:
        prefix, src, suffix = match.groups()
        parsed = urlparse(src)
        if parsed.scheme in ("http", "https", "data", "file"):
            return match.group(0)
        rel = unquote(parsed.path)
        candidate = (base_dir / rel).resolve()
        if candidate.is_file():
            return f"{prefix}{candidate.as_uri()}{suffix}"
        missing.append(src)
        return match.group(0)

    return IMG_SRC_RE.sub(repl, rendered_html), missing


def render_frontmatter_bar(meta: dict[str, str]) -> str:
    if not meta:
        return ""
    keys = [k for k in ("author", "date", "status", "version", "project") if k in meta]
    if not keys:
        return ""
    parts = [
        f"<span><strong>{html.escape(k)}:</strong> {html.escape(meta[k])}</span>" for k in keys
    ]
    return '<div class="doc-frontmatter">' + " &nbsp;&middot;&nbsp; ".join(parts) + "</div>"


def build_html(
    md_path: Path,
    *,
    title_override: str | None,
    lang_override: str | None,
    paper: str,
    font_size_px: float,
    show_header: bool,
    mermaid_mode: str,
) -> tuple[str, dict[str, Any]]:
    raw = md_path.read_text(encoding="utf-8-sig")
    meta, body_md = split_frontmatter(raw)
    title = title_override or extract_title(meta, body_md, md_path.stem)
    lang = lang_override or guess_lang(body_md)
    today = dt.date.today().isoformat()

    md = MarkdownIt(
        "commonmark",
        {
            "html": True,
            "highlight": highlight_code,
        },
    ).enable(["table", "strikethrough"])
    rendered = md.render(body_md)
    rendered = transform_alerts(rendered)
    rendered = transform_task_lists(rendered)
    rendered, missing_images = resolve_images(rendered, md_path.parent)

    mermaid_count = len(MERMAID_BLOCK_RE.findall(rendered))
    mermaid_js: Path | None = None
    mermaid_active = False
    if mermaid_mode == "auto" and mermaid_count > 0:
        mermaid_js = find_mermaid_js()
        if mermaid_js is not None:
            mermaid_active = True
            rendered = MERMAID_BLOCK_RE.sub(
                lambda m: (
                    f'<div class="mermaid-wrap"><div class="md2print-mermaid">{m.group(1)}</div></div>'
                ),
                rendered,
            )

    page_w_mm, page_h_mm = PAPER_MM[paper]
    safe_title_css = title.replace("\\", "\\\\").replace('"', '\\"')
    safe_file_css = md_path.name.replace("\\", "\\\\").replace('"', '\\"')

    if show_header:
        page_css = f"""
@page {{
  size: {page_w_mm}mm {page_h_mm}mm;
  margin: 10mm 9mm 10mm 9mm;
  @top-left {{
    content: "{safe_title_css}";
    font-family: "Open Sans", "Segoe UI", Arial, sans-serif;
    font-size: 7.5pt;
    color: #6e7781;
    border-bottom: 0.5pt solid #e5e8ec;
    padding-bottom: 1.2mm;
    margin-bottom: 2mm;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  @top-center {{
    content: "";
    border-bottom: 0.5pt solid #e5e8ec;
    padding-bottom: 1.2mm;
    margin-bottom: 2mm;
  }}
  @top-right {{
    content: "{today}";
    font-family: "Open Sans", "Segoe UI", Arial, sans-serif;
    font-size: 7.5pt;
    color: #6e7781;
    border-bottom: 0.5pt solid #e5e8ec;
    padding-bottom: 1.2mm;
    margin-bottom: 2mm;
  }}
  @bottom-left {{
    content: "{safe_file_css}";
    font-family: "Open Sans", "Segoe UI", Arial, sans-serif;
    font-size: 7.2pt;
    color: #8c959f;
    white-space: nowrap;
    border-top: 0.5pt solid #e5e8ec;
    padding-top: 1.2mm;
    margin-top: 1.5mm;
  }}
  @bottom-center {{
    content: "";
    border-top: 0.5pt solid #e5e8ec;
    padding-top: 1.2mm;
    margin-top: 1.5mm;
  }}
  @bottom-right {{
    content: counter(page) " / " counter(pages);
    font-family: "Open Sans", "Segoe UI", Arial, sans-serif;
    font-size: 7.5pt;
    color: #57606a;
    border-top: 0.5pt solid #e5e8ec;
    padding-top: 1.2mm;
    margin-top: 1.5mm;
  }}
}}
@page :first {{
  @top-left {{ content: none; border-bottom: none; }}
  @top-center {{ content: none; border-bottom: none; }}
  @top-right {{ content: none; border-bottom: none; }}
}}
"""
    else:
        page_css = f"""
@page {{
  size: {page_w_mm}mm {page_h_mm}mm;
  margin: 8mm 9mm 8mm 9mm;
}}
"""

    css_text = CSS_PATH.read_text(encoding="utf-8")
    font_faces = typora_open_sans_font_faces()
    fm_bar = render_frontmatter_bar(meta)

    mermaid_script_tag = ""
    mermaid_init_js = "async function renderMermaid() { return 0; }"
    if mermaid_active and mermaid_js is not None:
        mermaid_script_tag = f'<script src="{mermaid_js.as_uri()}"></script>'
        mermaid_init_js = """
async function renderMermaid() {
  if (!window.mermaid) return 0;
  window.mermaid.initialize({
    startOnLoad: false,
    theme: 'neutral',
    securityLevel: 'loose',
    fontFamily: '"Open Sans", "Segoe UI", Helvetica, Arial, sans-serif',
    themeVariables: {
      fontFamily: '"Open Sans", "Segoe UI", Helvetica, Arial, sans-serif',
      fontSize: '13px'
    },
    flowchart: { htmlLabels: false, useMaxWidth: true, padding: 16, wrappingWidth: 220 },
    sequence: { useMaxWidth: true },
    gantt: { useMaxWidth: true }
  });
  let rendered = 0;
  const nodes = Array.from(document.querySelectorAll('.md2print-mermaid'));
  for (let i = 0; i < nodes.length; i++) {
    const el = nodes[i];
    const src = el.textContent || '';
    try {
      const { svg } = await window.mermaid.render('mmd-svg-' + i, src);
      el.innerHTML = svg;
      const svgEl = el.querySelector('svg');
      if (svgEl) {
        svgEl.style.maxWidth = '100%';
        svgEl.style.height = 'auto';
        svgEl.removeAttribute('height');
      }
      rendered++;
    } catch (err) {
      const pre = document.createElement('pre');
      pre.className = 'mermaid-fallback md2print-wrap';
      pre.textContent = src;
      el.replaceWith(pre);
    }
  }
  return rendered;
}
"""

    # Inline JS: render mermaid (if enabled), shrink wide ASCII/code <pre> blocks, mark tall pre/tables
    helper_js = f"""
{mermaid_init_js}
function isBoxDiagram(text) {{
  return /[\\u2500-\\u257f\\u2580-\\u259f\\u25a0-\\u25ff]/.test(text);
}}
function tuneLayout() {{
  const maxWidth = document.getElementById('write').clientWidth;
  document.querySelectorAll('table').forEach((tbl) => {{
    const rows = tbl.querySelectorAll('tr').length;
    if (rows <= 8 && tbl.getBoundingClientRect().height < 260) {{
      tbl.classList.add('md2print-compact-table');
    }}
  }});
  document.querySelectorAll('pre').forEach((pre) => {{
    if (pre.classList.contains('mermaid-fallback')) return;
    const text = pre.textContent || '';
    const lines = text.split('\\n').length;
    if (lines > 28 || pre.getBoundingClientRect().height > 420) {{
      pre.classList.add('md2print-long');
    }}
    const style = window.getComputedStyle(pre);
    const padX = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight) + 2;
    const available = maxWidth - padX;
    let size = parseFloat(style.fontSize);
    const minSize = isBoxDiagram(text) ? 6.4 : 9.8;
    // Measure natural scrollWidth with nowrap-ish white-space: pre
    while (pre.scrollWidth > pre.clientWidth + 1 && size > minSize) {{
      size = Math.max(minSize, size - 0.35);
      pre.style.fontSize = size.toFixed(2) + 'px';
    }}
    if (pre.scrollWidth > available + padX && !isBoxDiagram(text)) {{
      pre.classList.add('md2print-wrap');
    }}
  }});
}}
window.addEventListener('DOMContentLoaded', async () => {{
  if (document.fonts && document.fonts.ready) {{
    await document.fonts.ready;
  }}
  await renderMermaid();
  tuneLayout();
  document.documentElement.dataset.md2printReady = '1';
}});
"""

    doc_html = f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(title)}</title>
  <style>
{font_faces}
{page_css}
:root {{ --base-font-size: {font_size_px:g}px; }}
{css_text}
  </style>
  {mermaid_script_tag}
</head>
<body>
  <main id="write">
    {fm_bar}
    {rendered}
  </main>
  <script>
{helper_js}
  </script>
</body>
</html>
"""

    info: dict[str, Any] = {
        "title": title,
        "lang": lang,
        "mermaid_blocks": mermaid_count,
        "mermaid_rendered_js": mermaid_active,
        "mermaid_js_path": str(mermaid_js) if mermaid_js else None,
        "missing_images": missing_images,
        "font_faces_found": bool(font_faces),
    }
    return doc_html, info


def render_html_to_pdf(
    browser: Path, html_path: Path, pdf_path: Path, *, has_mermaid: bool
) -> None:
    budget_ms = 12000 if has_mermaid else 4000
    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--disable-extensions",
        "--no-first-run",
        "--no-default-browser-check",
        "--no-pdf-header-footer",
        f"--virtual-time-budget={budget_ms}",
        "--run-all-compositor-stages-before-draw",
        f"--print-to-pdf={pdf_path}",
        html_path.as_uri(),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        raise RuntimeError(
            f"Chrome PDF export failed (exit {proc.returncode}).\n"
            f"stdout: {proc.stdout}\nstderr: {proc.stderr}"
        )


def impose_2up(
    src_pdf: Path,
    dst_pdf: Path,
    *,
    paper: str,
    divider: bool = True,
    sheet_margin_mm: float = 1.5,
    gutter_mm: float = 1.5,
) -> tuple[int, int]:
    """Place two portrait pages side-by-side onto each landscape sheet."""
    w_mm, h_mm = PAPER_MM[paper]
    sheet_w = h_mm * PT_PER_MM  # landscape width
    sheet_h = w_mm * PT_PER_MM  # landscape height
    margin = sheet_margin_mm * PT_PER_MM
    gutter = gutter_mm * PT_PER_MM
    slot_w = (sheet_w - 2 * margin - gutter) / 2.0
    slot_h = sheet_h - 2 * margin

    src = fitz.open(src_pdf)
    out = fitz.open()
    total_src = len(src)

    for i in range(0, total_src, 2):
        page = out.new_page(width=sheet_w, height=sheet_h)
        left_rect = fitz.Rect(margin, margin, margin + slot_w, margin + slot_h)
        page.show_pdf_page(left_rect, src, i, keep_proportion=True)
        if i + 1 < total_src:
            right_x = margin + slot_w + gutter
            right_rect = fitz.Rect(right_x, margin, right_x + slot_w, margin + slot_h)
            page.show_pdf_page(right_rect, src, i + 1, keep_proportion=True)
        if divider:
            mid_x = sheet_w / 2.0
            page.draw_line(
                fitz.Point(mid_x, margin + 6),
                fitz.Point(mid_x, sheet_h - margin - 6),
                color=(0.82, 0.84, 0.87),
                width=0.5,
            )

    out.set_metadata({"creator": "md2print", "producer": "md2print (Chrome + PyMuPDF)"})
    out.save(dst_pdf, garbage=3, deflate=True)
    total_out = len(out)
    src.close()
    out.close()
    return total_src, total_out


def make_portrait_print_pdf(src_pdf: Path, dst_pdf: Path, *, paper: str) -> None:
    """Emit a true-Portrait (/Rotate 0) copy of a landscape 2-up PDF for stubborn printer drivers.

    Rotating 90 deg CCW places page 1 on the bottom and page 2 on top, so turning the printed
    sheet 90 deg CW reads normally: page 1 on the left, page 2 on the right, full sheet width.
    """
    w_mm, h_mm = PAPER_MM[paper]
    port_w = w_mm * PT_PER_MM
    port_h = h_mm * PT_PER_MM
    src = fitz.open(src_pdf)
    out = fitz.open()
    target = fitz.Rect(0, 0, port_w, port_h)
    for i in range(len(src)):
        page = out.new_page(width=port_w, height=port_h)
        page.show_pdf_page(target, src, i, rotate=90, keep_proportion=True)
    out.set_metadata({"creator": "md2print", "producer": "md2print (portrait print copy)"})
    out.save(dst_pdf, garbage=3, deflate=True)
    src.close()
    out.close()


def load_config(path: Path) -> dict[str, str]:
    """Load optional settings from a TOML config file."""
    if not path.is_file():
        return {}
    import tomllib

    try:
        with path.open("rb") as handle:
            parsed = tomllib.load(handle)
    except Exception as exc:
        raise ValueError(f"failed to parse config file {path}: {exc}") from exc

    unknown = sorted(set(parsed) - set(CONFIG_SETTINGS))
    if unknown:
        keys = ", ".join(unknown)
        raise ValueError(f"unknown key(s) in {path}: {keys}")

    values: dict[str, str] = {}
    for key in CONFIG_SETTINGS:
        if key not in parsed:
            continue
        raw = parsed[key]
        if not isinstance(raw, str):
            raise ValueError(f"{path}: `{key}` must be a string, got {type(raw).__name__}")
        stripped = raw.strip()
        if stripped:
            values[key] = stripped
    return values


def resolve_config(
    *,
    cli_printer: str | None = None,
    cli_paper: str | None = None,
    config_path: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, str | None]:
    """Resolve printer and paper settings with CLI > env > TOML > defaults precedence."""
    cfg_path = DEFAULT_CONFIG_PATH if config_path is None else config_path
    environ = os.environ if env is None else env
    file_cfg = load_config(cfg_path)

    printer = file_cfg.get("printer")
    paper = file_cfg.get("paper", DEFAULT_PAPER)

    env_printer = environ.get(CONFIG_SETTINGS["printer"])
    if env_printer and env_printer.strip():
        printer = env_printer.strip()

    env_paper = environ.get(CONFIG_SETTINGS["paper"])
    if env_paper and env_paper.strip():
        paper = env_paper.strip()

    if cli_printer is not None:
        printer = cli_printer.strip() or None
    if cli_paper is not None:
        paper = cli_paper.strip()

    paper = paper.lower()
    if paper not in PAPER_MM:
        allowed = ", ".join(sorted(PAPER_MM))
        raise ValueError(f"invalid paper size '{paper}' (expected one of: {allowed})")

    return {"printer": printer, "paper": paper}


def build_sumatra_print_cmd(
    sumatra: Path,
    pdf_path: Path,
    *,
    printer: str | None,
    paper: str,
    nup: int,
    pages: str | None,
    copies: int,
    print_rotate: str,
) -> tuple[list[str], bool]:
    """Build the SumatraPDF CLI command. Returns ``(cmd, use_prerotated)``."""
    paper_tok = "A4" if paper == "a4" else "letter"
    use_prerotated = nup == 2 and print_rotate == "auto"
    orientation = "portrait" if use_prerotated else ("landscape" if nup == 2 else "portrait")

    settings = [f"paper={paper_tok}", orientation, "shrink"]
    if copies > 1:
        settings.append(f"{copies}x")
    if pages:
        settings.append(pages)

    target_args = ["-print-to", printer] if printer else ["-print-to-default"]
    cmd = [
        str(sumatra),
        *target_args,
        "-print-settings",
        ",".join(settings),
        "-silent",
        str(pdf_path),
    ]
    return cmd, use_prerotated


def send_to_printer(
    pdf_path: Path,
    *,
    printer: str | None,
    paper: str,
    nup: int,
    pages: str | None,
    copies: int,
    print_rotate: str,
) -> None:
    sumatra = find_sumatra()
    if sumatra is None:
        raise RuntimeError("SumatraPDF.exe not found; cannot send directly to printer.")

    use_prerotated = nup == 2 and print_rotate == "auto"

    with tempfile.TemporaryDirectory(prefix="md2print-spool-") as spool_tmp:
        spool_pdf = pdf_path
        if use_prerotated:
            spool_pdf = Path(spool_tmp) / f"{pdf_path.stem}.portrait.pdf"
            make_portrait_print_pdf(pdf_path, spool_pdf, paper=paper)

        cmd, _ = build_sumatra_print_cmd(
            sumatra,
            spool_pdf,
            printer=printer,
            paper=paper,
            nup=nup,
            pages=pages,
            copies=copies,
            print_rotate=print_rotate,
        )
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        if proc.returncode != 0:
            hint = (
                "\nNo printer was configured; specify --printer, set MD2PRINT_PRINTER, "
                'or set `printer = "..."` in ~/.md2print.toml.'
                if not printer
                else ""
            )
            raise RuntimeError(
                f"SumatraPDF print failed (exit {proc.returncode}).{hint}\n"
                f"stdout: {proc.stdout}\nstderr: {proc.stderr}"
            )


def open_pdf(pdf_path: Path) -> None:
    sumatra = find_sumatra()
    if sumatra is not None:
        subprocess.Popen([str(sumatra), str(pdf_path)])
        return
    if hasattr(os, "startfile"):
        os.startfile(str(pdf_path))  # type: ignore[attr-defined]
        return
    opener = shutil.which("open") if sys.platform == "darwin" else shutil.which("xdg-open")
    if opener is None:
        raise RuntimeError(
            "No PDF viewer found (install SumatraPDF or ensure open/xdg-open is on PATH)."
        )
    subprocess.Popen([opener, str(pdf_path)])


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="md2print",
        description="Render a Markdown file to a Typora/GitHub-style PDF (2-up by default) and optionally print it.",
    )
    p.add_argument("input", type=Path, help="Path to the input .md file")
    p.add_argument("output", type=Path, nargs="?", help="Optional output .pdf path")
    p.add_argument(
        "--nup", type=int, choices=(1, 2), default=2, help="Pages per sheet (default: 2)"
    )
    p.add_argument(
        "--paper",
        choices=("a4", "letter"),
        default=None,
        help="Physical paper size (default: a4, or MD2PRINT_PAPER / ~/.md2print.toml)",
    )
    p.add_argument(
        "--font-size", type=float, default=17.0, help="Base CSS font size in px (default: 17)"
    )
    p.add_argument("--title", help="Override running header title")
    p.add_argument("--lang", help="HTML language attribute (default: auto-detect es/en)")
    p.add_argument("--no-header", action="store_true", help="Omit running header and footer")
    p.add_argument(
        "--no-divider", action="store_true", help="Omit subtle vertical line between 2-up pages"
    )
    p.add_argument(
        "--keep-1up", action="store_true", help="Keep intermediate 1-up PDF beside output"
    )
    p.add_argument(
        "--mermaid",
        choices=("auto", "off"),
        default="auto",
        help="Mermaid rendering (default: auto)",
    )
    p.add_argument(
        "--print", dest="do_print", action="store_true", help="Send PDF silently to printer"
    )
    p.add_argument(
        "--printer",
        default=None,
        help="Printer name (default: MD2PRINT_PRINTER, ~/.md2print.toml, or OS default printer)",
    )
    p.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Optional TOML config file path (default: ~/.md2print.toml)",
    )
    p.add_argument(
        "--pages", help="Optional page range or odd/even for SumatraPDF (e.g. 1-4, odd, even)"
    )
    p.add_argument(
        "--copies", type=int, default=1, help="Number of copies when printing (default: 1)"
    )
    p.add_argument(
        "--print-rotate",
        choices=("auto", "none"),
        default="auto",
        help="For 2-up --print: auto sends a pre-rotated Portrait PDF so drivers never shrink it (default: auto)",
    )
    p.add_argument(
        "--temp", action="store_true", help="Write PDF to TEMP instead of next to the Markdown file"
    )
    p.add_argument("--open", action="store_true", help="Open generated PDF in SumatraPDF")
    p.add_argument("--verify", action="store_true", help="Print diagnostic verification summary")
    return p


def ensure_dependencies() -> None:
    missing: list[str] = []
    if fitz is None:
        missing.append("PyMuPDF")
    if MarkdownIt is None:
        missing.append("markdown-it-py")
    if highlight is None:
        missing.append("pygments")
    if missing:
        names = ", ".join(missing)
        sys.exit(
            f"md2print: missing {names}. Install optional dependencies with: uv sync --extra print"
        )


def main() -> int:
    ensure_utf8_stdio()
    args = build_parser().parse_args()
    ensure_dependencies()

    try:
        config = resolve_config(
            cli_printer=args.printer,
            cli_paper=args.paper,
            config_path=args.config,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    paper = str(config["paper"])
    printer = config["printer"]

    md_path: Path = args.input.resolve()
    if not md_path.is_file():
        print(f"error: file not found: {md_path}", file=sys.stderr)
        return 1

    browser = find_browser()
    if browser is None:
        print("error: neither Google Chrome nor Microsoft Edge was found.", file=sys.stderr)
        return 1

    use_temp = args.temp or (args.do_print and args.output is None)
    if args.output is not None:
        out_pdf = args.output.resolve()
    else:
        suffix = ".2up.pdf" if args.nup == 2 else ".pdf"
        out_dir = Path(tempfile.gettempdir()) / "md2print" if use_temp else md_path.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        out_pdf = out_dir / f"{md_path.stem}{suffix}"

    out_pdf.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="md2print-") as tmp:
        tmp_dir = Path(tmp)
        html_path = tmp_dir / "doc.html"
        one_up_pdf = tmp_dir / "oneup.pdf"

        doc_html, info = build_html(
            md_path,
            title_override=args.title,
            lang_override=args.lang,
            paper=paper,
            font_size_px=args.font_size,
            show_header=not args.no_header,
            mermaid_mode=args.mermaid,
        )
        html_path.write_text(doc_html, encoding="utf-8")

        render_html_to_pdf(
            browser,
            html_path,
            one_up_pdf,
            has_mermaid=bool(info["mermaid_rendered_js"]),
        )

        if args.nup == 2:
            src_pages, out_pages = impose_2up(
                one_up_pdf,
                out_pdf,
                paper=paper,
                divider=not args.no_divider,
            )
            if args.keep_1up:
                keep_path = out_pdf.with_name(f"{md_path.stem}.1up.pdf")
                shutil.copy2(one_up_pdf, keep_path)
        else:
            shutil.copy2(one_up_pdf, out_pdf)
            doc = fitz.open(out_pdf)
            src_pages = out_pages = len(doc)
            doc.close()

    doc_check = fitz.open(out_pdf)
    rect = doc_check[0].rect
    doc_check.close()
    size_kb = out_pdf.stat().st_size / 1024.0
    w_mm = rect.width / PT_PER_MM
    h_mm = rect.height / PT_PER_MM

    print(f"PDF: {out_pdf}")
    print(
        f"Pages: {src_pages} logical -> {out_pages} sheet(s) "
        f"({w_mm:.0f}x{h_mm:.0f} mm, {args.nup}-up, {size_kb:.1f} KB)"
    )

    if args.verify:
        print(f"Title: {info['title']} | lang: {info['lang']}")
        print(
            f"Fonts: {'Typora Open Sans' if info['font_faces_found'] else 'system sans fallback'}"
        )
        if info["mermaid_blocks"]:
            status = (
                f"rendered via local {info['mermaid_js_path']}"
                if info["mermaid_rendered_js"]
                else "NOT rendered (mermaid.min.js missing or --mermaid off)"
            )
            print(f"Mermaid: {info['mermaid_blocks']} block(s) — {status}")
        if info["missing_images"]:
            print(f"WARNING missing images: {', '.join(info['missing_images'])}")
        else:
            print("Images: ok")

    if args.do_print:
        send_to_printer(
            out_pdf,
            printer=printer,
            paper=paper,
            nup=args.nup,
            pages=args.pages,
            copies=args.copies,
            print_rotate=args.print_rotate,
        )
        mode_note = (
            "portrait-prerotated"
            if (args.nup == 2 and args.print_rotate == "auto")
            else f"{args.nup}-up"
        )
        target_label = printer or "OS default printer"
        print(f"Sent to printer: {target_label} ({paper.upper()}, {mode_note})")

    if args.open:
        open_pdf(out_pdf)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
