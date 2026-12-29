"""Unit tests for tools/_mermaid.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools._mermaid import LOCAL_MERMAID_REL, find_mermaid_js


class FindMermaidJsTests(unittest.TestCase):
    def _create_file(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("// mermaid stub\n", encoding="utf-8")
        return path

    def test_prefers_md2epub_env_over_md2print_and_local(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            epub_js = self._create_file(root / "epub-mermaid.min.js")
            print_js = self._create_file(root / "print-mermaid.min.js")
            self._create_file(root / LOCAL_MERMAID_REL)

            result = find_mermaid_js(
                env={
                    "MD2EPUB_MERMAID_JS": str(epub_js),
                    "MD2PRINT_MERMAID_JS": str(print_js),
                },
                repo_root=root,
            )

            self.assertEqual(result, epub_js)

    def test_uses_md2print_env_when_md2epub_unset_or_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            print_js = self._create_file(root / "print-mermaid.min.js")
            self._create_file(root / LOCAL_MERMAID_REL)

            result = find_mermaid_js(
                env={
                    "MD2EPUB_MERMAID_JS": str(root / "does-not-exist.js"),
                    "MD2PRINT_MERMAID_JS": str(print_js),
                },
                repo_root=root,
            )

            self.assertEqual(result, print_js)

    def test_falls_back_to_repo_node_modules_when_env_missing_or_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_js = self._create_file(root / LOCAL_MERMAID_REL)
            some_dir = root / "not-a-file"
            some_dir.mkdir()

            result = find_mermaid_js(
                env={
                    "MD2EPUB_MERMAID_JS": str(some_dir),
                    "MD2PRINT_MERMAID_JS": str(root / "missing.js"),
                },
                repo_root=root,
            )

            self.assertEqual(result, local_js)

    def test_returns_none_when_no_bundle_is_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            result = find_mermaid_js(env={}, repo_root=root)

            self.assertIsNone(result)

    def test_local_bundle_path_matches_repo_layout(self) -> None:
        self.assertEqual(
            LOCAL_MERMAID_REL,
            Path("node_modules") / "mermaid" / "dist" / "mermaid.min.js",
        )


if __name__ == "__main__":
    unittest.main()
