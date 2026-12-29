#!/usr/bin/env python3
"""Convert a Markdown file to a verified EPUB 3 and send it to Kindle in one command.

Wraps the sibling scripts `md2epub.py` and `send_to_kindle.py` without duplicating their logic:
1. Auto-detects `es` / `en` when `--lang` is omitted.
2. Builds the EPUB in `%TEMP%\\md2kindle\\` (unless `--keep` or `--out` is passed) with `--verify`.
3. Aborts before sending if build or verification fails.
4. Sends via `send_to_kindle.py` (passes through `--dry-run`, `--to`, `--subject`, `--config`).
"""

from __future__ import annotations

import argparse
import contextlib
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
MD2EPUB = SCRIPT_DIR / "md2epub.py"
SEND_TO_KINDLE = SCRIPT_DIR / "send_to_kindle.py"


def ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            with contextlib.suppress(Exception):
                stream.reconfigure(encoding="utf-8", errors="replace")


def guess_lang(md_path: Path) -> str:
    sample = md_path.read_text(encoding="utf-8-sig", errors="replace")[:4000].lower()
    es_hits = sum(
        sample.count(tok)
        for tok in (" de ", " que ", " la ", " el ", " en ", " los ", " las ", " para ", " con ")
    )
    en_hits = sum(
        sample.count(tok)
        for tok in (" the ", " and ", " to ", " of ", " in ", " for ", " with ", " that ", " is ")
    )
    return "es" if es_hits >= en_hits else "en"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="md2kindle",
        description="Convert a Markdown file to a verified EPUB 3 and send it to Kindle in one step.",
    )
    p.add_argument("input", type=Path, help="Path to the input .md file")
    p.add_argument("--out", type=Path, help="Explicit output .epub path")
    p.add_argument(
        "--keep", action="store_true", help="Save .epub next to the input .md instead of TEMP"
    )
    p.add_argument("--lang", help="Language code: es, en, pt… (default: auto-detect es/en)")
    p.add_argument("--title", help="Override book title")
    p.add_argument("--author", help="Book author metadata")
    p.add_argument("--cover", type=Path, help="Cover image (.png or .jpg)")
    p.add_argument("--description", help="Book description metadata")
    p.add_argument("--deep", action="store_true", help="Also run Calibre deep verification")
    p.add_argument("--no-mermaid", action="store_true", help="Keep ```mermaid fences as raw code")
    p.add_argument(
        "--mermaid-max-px", type=int, help="Max long-edge resolution in px for Mermaid PNGs"
    )
    p.add_argument("--to", help="Override @kindle.com recipient")
    p.add_argument("--subject", help="Override email subject")
    p.add_argument("--config", type=Path, help="Override ~/.kindle-send.toml path")
    p.add_argument(
        "--dry-run", action="store_true", help="Build + verify + show send summary without emailing"
    )
    return p


def main() -> int:
    ensure_utf8_stdio()
    args = build_parser().parse_args()

    source: Path = args.input.resolve()
    if not source.is_file():
        print(f"md2kindle: file not found: {source}", file=sys.stderr)
        return 1

    lang = args.lang or guess_lang(source)

    if args.out is not None:
        epub_path = args.out.resolve()
    elif args.keep:
        epub_path = source.with_suffix(".epub")
    else:
        temp_dir = Path(tempfile.gettempdir()) / "md2kindle"
        temp_dir.mkdir(parents=True, exist_ok=True)
        epub_path = temp_dir / f"{source.stem}.epub"

    epub_path.parent.mkdir(parents=True, exist_ok=True)

    build_cmd = [
        sys.executable,
        str(MD2EPUB),
        str(source),
        str(epub_path),
        "--lang",
        lang,
        "--verify",
    ]
    if args.title:
        build_cmd += ["--title", args.title]
    if args.author:
        build_cmd += ["--author", args.author]
    if args.cover:
        build_cmd += ["--cover", str(args.cover.resolve())]
    if args.description:
        build_cmd += ["--description", args.description]
    if args.deep:
        build_cmd.append("--deep")
    if args.no_mermaid:
        build_cmd.append("--no-mermaid")
    if args.mermaid_max_px is not None:
        build_cmd += ["--mermaid-max-px", str(args.mermaid_max_px)]

    build_res = subprocess.run(build_cmd)
    if build_res.returncode != 0:
        print("md2kindle: aborting send because EPUB build/verification failed.", file=sys.stderr)
        return build_res.returncode

    send_cmd = [sys.executable, str(SEND_TO_KINDLE), str(epub_path)]
    if args.to:
        send_cmd += ["--to", args.to]
    if args.subject:
        send_cmd += ["--subject", args.subject]
    if args.config:
        send_cmd += ["--config", str(args.config.resolve())]
    if args.dry_run:
        send_cmd.append("--dry-run")

    print()
    send_res = subprocess.run(send_cmd)
    return send_res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
