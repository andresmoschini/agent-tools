#!/usr/bin/env python3
"""Test the SMTP credential directly against the server, without the rest of the script.

**Why this exists:** when a send fails, there are two questions and only one answer: *is the
password wrong, or is the program wrong?*. An error coming from `calibre-smtp` mixes the two
because the message is produced by a third-party tool. This check speaks SMTP directly and prints
the server's verbatim reply, which for Gmail is the decisive fact.

    python check_credential.py

Exits 0 if the credential works, 1 if the server rejects it.
"""

from __future__ import annotations

import contextlib
import smtplib
import ssl
import sys
from pathlib import Path


def fail(message: str) -> int:
    print(f"\n{message}")
    return 1


def main() -> int:
    config = Path.home() / ".kindle-send.toml"
    if not config.exists():
        print(f"{config} does not exist.", file=sys.stderr)
        return 1

    import tomllib

    with config.open("rb") as handle:
        settings = tomllib.load(handle)

    host = settings.get("smtp_host", "smtp.gmail.com")
    port = int(settings.get("smtp_port", 587))
    user = settings.get("smtp_user", "")
    password = settings.get("smtp_password", "")

    print(f"server   : {host}:{port}")
    print(f"user     : {user}")
    print(
        f"password : {len(password)} characters, "
        f"{password.count(' ')} spaces, leading underscore: {password.startswith('_')}"
    )

    print("\n1. Connecting and greeting (no credentials)...")
    try:
        server = smtplib.SMTP(host, port, timeout=30)
    except Exception as error:
        return fail(
            f"   Could not connect: {type(error).__name__}: {error}\n"
            f"   This is a network or host issue, not a password issue. Check smtp_host and smtp_port."
        )

    with server:
        server.ehlo()
        # Gmail advertises STARTTLS on 587. Without it the password would travel in the clear and
        # the server would reject it — with the same 530 code, for a completely different reason.
        if server.has_extn("starttls"):
            print("   STARTTLS available: upgrading to TLS...")
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
        else:
            return fail(
                "   The server did not offer STARTTLS. Without TLS the password would travel in\n"
                "   the clear and Gmail rejects it: 587 is the right port and should offer it. If\n"
                "   you see this, the port is probably 465."
            )

        capabilities = sorted(c for c in server.esmtp_features if c.islower())
        print(f"   capabilities: {', '.join(capabilities) or '(none)'}")

        print("\n2. Authenticating...")
        try:
            server.login(user, password)
        except smtplib.SMTPAuthenticationError as error:
            code, text = error.smtp_code, error.smtp_error
            print(f"   REJECTED — {code} {text.decode('utf-8', 'replace')}")
            return explain_rejection(code, user, password)
        except smtplib.SMTPException as error:
            return fail(f"   Authentication failed: {type(error).__name__}: {error}")

    print("\n   ACCEPTED. The credential works and the server is reachable.")
    print("   If sending via send_to_kindle.py still fails, the problem is in the script.")
    return 0


def explain_rejection(code: int, user: str, password: str) -> int:
    """Explain what this SMTP status code means and what to check."""
    print("\nWhat this means:")
    if code in (530, 535, 534):
        print("   The server rejected the credential. The host and port already succeeded above,")
        print("   so the problem is the password.")
        print()
        if len(password) != 16:
            print(
                f"   · the password has {len(password)} characters, whereas a Google app password"
            )
            print("     has 16. This is not an app password.")
        else:
            print("   · it has 16 characters, which matches the format of an app password. Check:")
            print(
                "     · does it belong to THIS account? An app password belongs to one account and"
            )
            print(f"       the user must be that same account. Generate it from {user}.")
            print("     · was it revoked after creation? Google lists active app passwords on the")
            print("       same page; a revoked one stops working silently.")
            print("     · could you even generate one? If the account lacks 2-Step Verification,")
            print("       Google does not offer app passwords. It also blocks them when 2FA uses")
            print("       security keys only, or when Advanced Protection is enabled.")
    else:
        print(f"   Unrecognized code {code}. Copy it along with the server reply above.")
    return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            with contextlib.suppress(ValueError, OSError):
                stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
