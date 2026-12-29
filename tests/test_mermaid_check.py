"""Unit tests for the decoupled tools/mermaid-check/mermaid.py CLI."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent.parent / "tools" / "mermaid-check" / "mermaid.py"
_SPEC = importlib.util.spec_from_file_location("mermaid_check", MODULE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
mermaid_check = importlib.util.module_from_spec(_SPEC)
sys.modules["mermaid_check"] = mermaid_check
_SPEC.loader.exec_module(mermaid_check)


class MermaidCheckTests(unittest.TestCase):
    def test_source_has_no_invoice_reader_coupling(self) -> None:
        source = MODULE_PATH.read_text(encoding="utf-8").lower()
        self.assertNotIn("invoice_reader", source)
        self.assertNotIn("invoice-reader", source)

    def test_parse_package_specs_valid_and_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packages = mermaid_check.parse_package_specs(["demo=src/demo"], root)
            self.assertEqual(packages, {"demo": root / "src" / "demo"})

            with self.assertRaises(ValueError):
                mermaid_check.parse_package_specs(["missing-equals"], root)

    def test_freshness_checks_configured_package_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "src" / "demo"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "__main__.py").write_text("from demo.core import run\n", encoding="utf-8")
            (pkg / "core.py").write_text("def run():\n    return 1\n", encoding="utf-8")

            doc = root / "arch.md"
            doc.write_text(
                """# Arch

```mermaid
flowchart LR
  M[src/demo/__main__.py] --> C[src/demo/core.py]
```
""",
                encoding="utf-8",
            )

            blocks = mermaid_check.discover(root, ["arch.md"])
            packages = mermaid_check.parse_package_specs(["demo=src/demo"], root)
            self.assertEqual(mermaid_check.freshness_issues(blocks, packages, root), [])

            doc.write_text(
                """# Arch

```mermaid
flowchart LR
  M[src/demo/__main__.py]
```
""",
                encoding="utf-8",
            )
            blocks = mermaid_check.discover(root, ["arch.md"])
            issues = mermaid_check.freshness_issues(blocks, packages, root)
            self.assertTrue(any("core.py" in issue for issue in issues))


if __name__ == "__main__":
    unittest.main()
