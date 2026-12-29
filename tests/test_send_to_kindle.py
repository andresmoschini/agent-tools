"""Unit tests for tools/md2epub/send_to_kindle.py."""

from __future__ import annotations

import importlib.util
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

MODULE_PATH = Path(__file__).resolve().parent.parent / "tools" / "md2epub" / "send_to_kindle.py"
_SPEC = importlib.util.spec_from_file_location("send_to_kindle", MODULE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
send_to_kindle = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(send_to_kindle)


class SendToKindleTransportTests(unittest.TestCase):
    def test_port_465_uses_smtp_ssl_directly(self) -> None:
        msg = EmailMessage()
        msg["From"] = "sender@example.com"
        msg["To"] = "reader@kindle.com"
        msg.set_content("test")

        ssl_server = mock.MagicMock()
        ssl_server.send_message.return_value = {}
        ssl_cm = mock.MagicMock()
        ssl_cm.__enter__.return_value = ssl_server

        with (
            mock.patch.object(send_to_kindle.smtplib, "SMTP") as plain_smtp,
            mock.patch.object(send_to_kindle.smtplib, "SMTP_SSL", return_value=ssl_cm) as ssl_smtp,
        ):
            rc = send_to_kindle.send(msg, "smtp.example.com", 465, "sender@example.com", "secret")

        self.assertEqual(rc, 0)
        plain_smtp.assert_not_called()
        ssl_smtp.assert_called_once()
        ssl_server.ehlo.assert_called_once()
        ssl_server.starttls.assert_not_called()
        ssl_server.login.assert_called_once_with("sender@example.com", "secret")
        ssl_server.send_message.assert_called_once_with(msg)
        ssl_cm.__exit__.assert_called_once()

    def test_main_dry_run_works_with_env_vars_without_config_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            epub = tmp_dir / "sample.epub"
            epub.write_bytes(b"PK\x03\x04dummy-epub-content")
            missing_config = tmp_dir / "nonexistent.toml"

            env = {
                "KINDLE_SMTP_HOST": "smtp.example.com",
                "KINDLE_SMTP_PORT": "587",
                "KINDLE_SMTP_USER": "sender@example.com",
                "KINDLE_SMTP_PASSWORD": "abcd1234efgh5678",  # cspell:disable-line
                "KINDLE_ADDRESS": "reader@kindle.com",
            }
            argv = [
                "send_to_kindle.py",
                str(epub),
                "--config",
                str(missing_config),
                "--dry-run",
            ]
            buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, env, clear=False),
                mock.patch.object(sys, "argv", argv),
                redirect_stdout(buf),
            ):
                rc = send_to_kindle.main()

        self.assertEqual(rc, 0)
        self.assertIn("reader@kindle.com", buf.getvalue())
        self.assertIn("--dry-run", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
