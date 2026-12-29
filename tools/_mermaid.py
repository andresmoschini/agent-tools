"""Shared resolver for the repository's local mermaid.min.js bundle."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_VARS = ("MD2EPUB_MERMAID_JS", "MD2PRINT_MERMAID_JS")
LOCAL_MERMAID_REL = Path("node_modules") / "mermaid" / "dist" / "mermaid.min.js"


def find_mermaid_js(
    *,
    env: Mapping[str, str] | None = None,
    repo_root: Path | None = None,
) -> Path | None:
    """Locate ``mermaid.min.js`` without coupling to sibling repositories.

    Resolution order:
    1. ``MD2EPUB_MERMAID_JS`` environment variable (if it points to an existing file).
    2. ``MD2PRINT_MERMAID_JS`` environment variable (if it points to an existing file).
    3. ``<repo_root>/node_modules/mermaid/dist/mermaid.min.js``.
    4. ``None``.
    """
    environ = os.environ if env is None else env
    for var in ENV_VARS:
        raw = environ.get(var)
        if raw:
            candidate = Path(raw)
            if candidate.is_file():
                return candidate

    root = REPO_ROOT if repo_root is None else repo_root
    local = root / LOCAL_MERMAID_REL
    if local.is_file():
        return local

    return None
