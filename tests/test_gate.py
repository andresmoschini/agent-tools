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

    def test_skills_check_catches_broken_and_stale_refs_in_references(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill_dir = root / "skills" / "demo"
            refs_dir = skill_dir / "references"
            refs_dir.mkdir(parents=True)
            (root / "tools" / "demo").mkdir(parents=True)
            (root / "tools" / "demo" / "run.py").write_text("pass\n", encoding="utf-8")
            (skill_dir / "SKILL.md").write_text(
                "---\nname: demo\ndescription: Demo skill\n---\n\nRun ../../tools/demo/run.py\n",
                encoding="utf-8",
            )
            (refs_dir / "guide.md").write_text(
                "Broken ../../tools/demo/missing.py and stale scripts/old.py\n",
                encoding="utf-8",
            )

            errors = gate.check_skills(root)

            self.assertEqual(len(errors), 2)
            self.assertTrue(any("missing.py" in e for e in errors))
            self.assertTrue(any("scripts/old.py" in e for e in errors))

    def test_secrets_check_scans_yaml_and_extensionless_hooks(self) -> None:
        fake_aws = "AKIA" + "1234567890ABCDEF"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".github" / "workflows").mkdir(parents=True)
            (root / ".githooks").mkdir()
            (root / ".github" / "workflows" / "ci.yml").write_text(
                f"env:\n  KEY: {fake_aws}\n",
                encoding="utf-8",
            )
            (root / ".githooks" / "pre-commit").write_text(
                f"#!/bin/sh\necho {fake_aws}\n",
                encoding="utf-8",
            )
            (root / "binary").write_bytes(b"\x00\x01\x02" + fake_aws.encode("ascii"))

            errors = gate.check_secrets(root)

            self.assertEqual(len(errors), 2)
            self.assertTrue(any("ci.yml" in e for e in errors))
            self.assertTrue(any("pre-commit" in e for e in errors))

    def test_viewer_js_valid_and_skipped_scripts_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok.html").write_text(
                """<!DOCTYPE html>
<html><head>
<script src="https://example.com/lib.js"></script>
<script type="text/plain" id="mmd">flowchart LR
  A --> B</script>
<script type="application/json">{"not": js}</script>
<script type="module">export const ok = 1 < 2 && 3 > 1;</script>
<script>
const msg = "hello";
if (msg.length > 0 && msg.length < 10) console.log(msg);
</script>
</head></html>
""",
                encoding="utf-8",
            )

            self.assertEqual(gate.check_viewer_js(root), [])

    def test_viewer_js_catches_syntax_error_with_file_and_script_ref(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "broken.html").write_text(
                """<!DOCTYPE html>
<html><body>
<script type="text/plain">this is not js</script>
<script>
const ok = 1;
</script>
<script>
const bad = ;
</script>
</body></html>
""",
                encoding="utf-8",
            )

            errors = gate.check_viewer_js(root)

            self.assertEqual(len(errors), 1)
            self.assertIn("broken.html", errors[0])
            self.assertIn("script #2", errors[0])
            self.assertIn("line 7", errors[0])
            self.assertIn("SyntaxError", errors[0])


if __name__ == "__main__":
    unittest.main()
