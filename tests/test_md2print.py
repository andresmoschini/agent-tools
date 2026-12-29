"""Unit tests for tools/md2print/md2print.py configuration and print command helpers."""

from __future__ import annotations

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MODULE_PATH = Path(__file__).resolve().parent.parent / "tools" / "md2print" / "md2print.py"
_SPEC = importlib.util.spec_from_file_location("md2print", MODULE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
md2print = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(md2print)


class Md2PrintConfigTests(unittest.TestCase):
    def test_defaults_when_no_file_env_or_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = md2print.resolve_config(
                config_path=Path(tmp) / "missing.toml",
                env={},
            )

        self.assertEqual(cfg, {"printer": None, "paper": "a4"})

    def test_reads_toml_config_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / ".md2print.toml"
            cfg_path.write_text(
                'printer = "Office Laser"\npaper = "Letter"\n',
                encoding="utf-8",
            )

            cfg = md2print.resolve_config(config_path=cfg_path, env={})

        self.assertEqual(cfg, {"printer": "Office Laser", "paper": "letter"})

    def test_env_vars_override_toml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / ".md2print.toml"
            cfg_path.write_text(
                'printer = "File Printer"\npaper = "a4"\n',
                encoding="utf-8",
            )

            cfg = md2print.resolve_config(
                config_path=cfg_path,
                env={
                    "MD2PRINT_PRINTER": "Env Printer",
                    "MD2PRINT_PAPER": "letter",
                },
            )

        self.assertEqual(cfg, {"printer": "Env Printer", "paper": "letter"})

    def test_cli_flags_override_env_and_toml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / ".md2print.toml"
            cfg_path.write_text(
                'printer = "File Printer"\npaper = "a4"\n',
                encoding="utf-8",
            )

            cfg = md2print.resolve_config(
                cli_printer="CLI Printer",
                cli_paper="letter",
                config_path=cfg_path,
                env={
                    "MD2PRINT_PRINTER": "Env Printer",
                    "MD2PRINT_PAPER": "a4",
                },
            )

        self.assertEqual(cfg, {"printer": "CLI Printer", "paper": "letter"})

    def test_invalid_paper_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                md2print.resolve_config(
                    cli_paper="legal",
                    config_path=Path(tmp) / "missing.toml",
                    env={},
                )

    def test_unknown_config_key_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / ".md2print.toml"
            cfg_path.write_text('prntr = "Typo"\n', encoding="utf-8")

            with self.assertRaises(ValueError):
                md2print.load_config(cfg_path)

    def test_non_string_config_value_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / ".md2print.toml"
            cfg_path.write_text("printer = 42\n", encoding="utf-8")

            with self.assertRaises(ValueError):
                md2print.load_config(cfg_path)


class Md2PrintSumatraCommandTests(unittest.TestCase):
    def test_uses_print_to_default_when_printer_is_none(self) -> None:
        cmd, use_prerotated = md2print.build_sumatra_print_cmd(
            Path("SumatraPDF.exe"),
            Path("doc.pdf"),
            printer=None,
            paper="a4",
            nup=2,
            pages="odd",
            copies=2,
            print_rotate="auto",
        )

        self.assertTrue(use_prerotated)
        self.assertIn("-print-to-default", cmd)
        self.assertNotIn("-print-to", cmd)
        self.assertIn("paper=A4,portrait,shrink,2x,odd", cmd)

    def test_uses_print_to_named_printer_when_configured(self) -> None:
        cmd, use_prerotated = md2print.build_sumatra_print_cmd(
            Path("SumatraPDF.exe"),
            Path("doc.pdf"),
            printer="Office Laser",
            paper="letter",
            nup=2,
            pages=None,
            copies=1,
            print_rotate="none",
        )

        self.assertFalse(use_prerotated)
        idx = cmd.index("-print-to")
        self.assertEqual(cmd[idx + 1], "Office Laser")
        self.assertNotIn("-print-to-default", cmd)
        self.assertIn("paper=letter,landscape,shrink", cmd)

    def test_send_to_printer_failure_without_printer_gives_config_hint(self) -> None:
        fake_proc = subprocess.CompletedProcess(
            args=["SumatraPDF.exe"], returncode=1, stdout="", stderr="no default printer"
        )
        with (
            mock.patch.object(md2print, "find_sumatra", return_value=Path("SumatraPDF.exe")),
            mock.patch.object(md2print.subprocess, "run", return_value=fake_proc),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                md2print.send_to_printer(
                    Path("doc.pdf"),
                    printer=None,
                    paper="a4",
                    nup=1,
                    pages=None,
                    copies=1,
                    print_rotate="none",
                )

        self.assertIn("MD2PRINT_PRINTER", str(ctx.exception))
        self.assertIn("~/.md2print.toml", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
