"""Minimal tests for the agent-tools repository gate."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools import gate


class GateSmokeTests(unittest.TestCase):
    def test_root_has_required_files(self) -> None:
        for name in ("AGENTS.md", "CONTRIBUTING.md", "README.md", "ROADMAP.md", "LICENSE", ".gitignore"):
            self.assertTrue((gate.ROOT / name).is_file(), f"missing {name}")

    def test_skills_check_passes(self) -> None:
        self.assertEqual(gate.check_skills(), [])

    def test_tools_directories_exist(self) -> None:
        for subdir in ("md2epub", "md2print", "mermaid-check"):
            path = Path(gate.ROOT) / "tools" / subdir
            self.assertTrue(path.is_dir(), f"missing tools/{subdir}")

    def test_syntax_check_catches_errors_without_writing_pycache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok.py").write_text("x = 1\n", encoding="utf-8")
            (root / "bad.py").write_text("def broken(:\n", encoding="utf-8")

            errors = gate.check_syntax(root)

            self.assertEqual(len(errors), 1)
            self.assertIn("bad.py", errors[0])
            self.assertFalse((root / "__pycache__").exists())


if __name__ == "__main__":
    unittest.main()
