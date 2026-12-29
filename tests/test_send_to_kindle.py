"""Unit tests for tools/md2epub/send_to_kindle.py."""

from __future__ import annotations

import importlib.util
import unittest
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


if __name__ == "__main__":
    unittest.main()
