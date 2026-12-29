"""Unit tests for the repository quality gate and checks."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import checks, gate


class GateSelectionTests(unittest.TestCase):
    def test_root_has_required_files(self) -> None:
        for name in (
            "AGENTS.md",
            "CONTRIBUTING.md",
            "README.md",
            "ROADMAP.md",
            "LICENSE",
            ".gitignore",
        ):
            self.assertTrue((gate.ROOT / name).is_file(), f"missing {name}")

    def test_select_gate_steps_preserves_canonical_order(self) -> None:
        selection = gate.select_gate_steps(["test", "eol"])

        self.assertEqual([step.name for step in selection.selected], ["eol", "test"])
        self.assertEqual(selection.unknown, ())
        self.assertIn("hygiene", selection.skipped)

    def test_select_gate_steps_reports_unknown_names(self) -> None:
        selection = gate.select_gate_steps(["eol", "nope"])

        self.assertEqual(selection.selected, ())
        self.assertEqual(selection.unknown, ("nope",))

    def test_run_verify_short_circuits_on_failed_preconditions(self) -> None:
        called = False

        def boom() -> int:
            nonlocal called
            called = True
            return 0

        code = gate.run_verify(
            fix_fn=boom,
            check_fn=boom,
            preconditions_fn=lambda: ["missing tool"],
        )

        self.assertEqual(code, 1)
        self.assertFalse(called)


class RepoChecksTests(unittest.TestCase):
    def test_skills_check_passes(self) -> None:
        self.assertEqual(checks.check_skills(gate.ROOT), [])

    def test_tools_directories_exist(self) -> None:
        for subdir in ("md2epub", "md2print", "mermaid-check"):
            path = gate.ROOT / "tools" / subdir
            self.assertTrue(path.is_dir(), f"missing tools/{subdir}")

    def test_eol_problems_skips_windows_scripts_and_flags_crlf(self) -> None:
        records = [
            "i/lf    w/crlf  attr/text eol=lf\tREADME.md",
            "i/crlf  w/crlf  attr/text eol=crlf\tinstall.ps1",
            "i/lf    w/mixed attr/text eol=lf\ttools/a.py",
            "i/lf    w/lf    attr/text eol=lf\ttools/b.py",
        ]

        problems = checks.eol_problems(records)

        self.assertEqual(len(problems), 2)
        self.assertIn("README.md", problems[0])
        self.assertIn("tools/a.py", problems[1])

    def test_check_hygiene_rejects_env_and_local_config_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            for name in (".env", ".env.example", ".kindle-send.toml", "custom.toml.local"):
                (root / name).write_text("k = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)

            problems = checks.check_hygiene(root)

            self.assertEqual(len(problems), 3)
            self.assertTrue(any(".env:" in p for p in problems))
            self.assertTrue(any(".kindle-send.toml" in p for p in problems))
            self.assertTrue(any("custom.toml.local" in p for p in problems))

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

            errors = checks.check_skills(root)

            self.assertEqual(len(errors), 2)
            self.assertTrue(any("missing.py" in e for e in errors))
            self.assertTrue(any("scripts/old.py" in e for e in errors))

    def test_secrets_check_scans_yaml_and_extensionless_hooks(self) -> None:
        fake_aws = "AKIA" + "1234567890ABCDEF"  # cspell:disable-line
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

            errors = checks.check_secrets(root)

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

            self.assertEqual(checks.check_viewer_js(root), [])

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

            errors = checks.check_viewer_js(root)

            self.assertEqual(len(errors), 1)
            self.assertIn("broken.html", errors[0])
            self.assertIn("script #2", errors[0])
            self.assertIn("line 7", errors[0])
            self.assertIn("SyntaxError", errors[0])

    def test_conflicted_hook_problems_reports_nonzero_stages(self) -> None:
        entries = [
            checks.HookEntry(
                path=".githooks/pre-commit", mode="100755", object_id="aaa", stage="2"
            ),
            checks.HookEntry(
                path=".githooks/pre-commit", mode="100755", object_id="bbb", stage="3"
            ),
        ]

        problems = checks.conflicted_hook_problems(entries)

        self.assertEqual(len(problems), 1)
        self.assertIn("stages 2, 3", problems[0])


if __name__ == "__main__":
    unittest.main()
