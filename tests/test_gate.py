"""Minimal tests for the agent-tools repository gate."""

from __future__ import annotations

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


if __name__ == "__main__":
    unittest.main()
