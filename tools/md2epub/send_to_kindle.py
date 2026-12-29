#!/usr/bin/env python3
"""Send an EPUB to a Kindle by email, through Amazon's Send to Kindle service.

**Why email and not an upload.** Amazon gives two doors: a web upload and a per-device email
address. Both end in the same conversion service, and the email one is the only one that can be run
from a script without a browser session that would have to be kept alive. The address is in
_Manage Your Content & Devices → Preferences → Personal Document Settings_.

    python send_to_kindle.py book.epub
    python send_to_kindle.py book.epub --to 12345678901@kindle.com --dry-run

## Setup, once

Two things have to be true before Amazon will accept anything, and neither is a code change:

1. **The sending address is approved.** In _Personal Document Settings → Approved Personal Document
   Email List_. An address that is not on that list is silently discarded — no error comes back, the
   mail is simply never converted. This is the reason a first attempt appears to succeed and the book
   never arrives.
2. **The password is an app password, not the account password.** Google and most providers refuse
   the account password to an SMTP client. Gmail: _Security → 2-Step Verification → App passwords_.
   Amazon itself does not offer SMTP sending, so the address you send *from* is a normal mail account.

## Credentials

Two sources, and the file wins. Write `~/.kindle-send.toml`:

```toml
smtp_host = "smtp.gmail.com"
smtp_port = 587
smtp_user = "you@gmail.com"
smtp_password = "16-character-app-password"
kindle_address = "12345678901@kindle.com"
```

The environment overrides it, which is what makes the file safe to keep and the password still
overridable per session without editing it:

    KINDLE_SMTP_HOST     smtp.gmail.com
    KINDLE_SMTP_PORT     587
    KINDLE_SMTP_USER     you@gmail.com          also the From address
    KINDLE_SMTP_PASSWORD the 16-character app password
    KINDLE_ADDRESS       12345678901@kindle.com

Neither source is the command line, on purpose: an argument is visible to every process on the
machine for as long as it runs, and lands in shell history.

**The file holds a credential, so it is created for you rather than written by hand** — see the note
on permissions below, which is the one thing about this that is worth reading before typing a
password into a text editor.

`KINDLE_ADDRESS` is not a secret but it is per-account, so it lives with the rest rather than on a
command line.

## Why smtplib and not calibre-smtp

This script authenticates and sends directly with Python's standard-library `smtplib` over STARTTLS
(port 587) or implicit SSL (port 465), verifying certificates with `ssl.create_default_context()`.
Shelling out to `calibre-smtp` would require passing the password via `--password` on the command
line (exposing it to process listings) or sending an empty credential and receiving a misleading
`530 Authentication Required`. Using `smtplib` keeps the password in-process with zero external
dependencies.
"""

from __future__ import annotations

import argparse
import contextlib
import mimetypes
import os
import re
import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

#: Amazon's limits, from its own help pages. They are enforced by refusing the mail before it is
#: sent, because a rejected mail comes back as a bounce days later with a code nobody remembers.
#: The web upload allows 200 MB; **the email door allows 50 MB** and that is the one that applies.
MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024
MAX_ATTACHMENTS = 25
APPROVED_SENDERS = 15

#: What Send to Kindle converts. `.epub` is on it. A file that is not will be refused with error
#: E001 rather than converted, so it is cheaper to say so here.
SUPPORTED_SUFFIXES = {
    ".epub",
    ".pdf",
    ".doc",
    ".docx",
    ".txt",
    ".rtf",
    ".htm",
    ".html",
    ".png",
    ".gif",
    ".jpg",
    ".jpeg",
    ".bmp",
}

#: Where the settings live when they are in a file rather than in the environment.
CONFIG_PATH = Path.home() / ".kindle-send.toml"

#: Setting name in the file -> environment variable that overrides it. One table, because a mapping
#: written twice is a mapping that disagrees with itself the first time somebody adds a field.
SETTINGS: dict[str, tuple[str, str]] = {
    # file key: (environment variable, what it is)
    "smtp_host": ("KINDLE_SMTP_HOST", "the SMTP server, e.g. smtp.gmail.com"),
    "smtp_port": ("KINDLE_SMTP_PORT", "the port, e.g. 587"),
    "smtp_user": ("KINDLE_SMTP_USER", "your email address — also used as From"),
    "smtp_password": ("KINDLE_SMTP_PASSWORD", "an app password, NOT your account password"),
    "kindle_address": (
        "KINDLE_ADDRESS",
        "your @kindle.com address, from Personal Document Settings",
    ),
}

#: What a sample config looks like when it is printed. The password is a placeholder, not a value:
#: this is the text a person copies, and a real credential has no business in an example.
CONFIG_TEMPLATE = """\
# Configuration for send_to_kindle.py. Read from ~/.kindle-send.toml.
#
# This file stores a credential, so it should only be readable by you. The script warns when it can
# tell others may read it and never changes permissions for you: on Windows permissions are an ACL
# rather than chmod, and on Linux or macOS `chmod 600 ~/.kindle-send.toml` is enough.
#
# Any value can be overridden with a matching KINDLE_* environment variable, which takes precedence
# over this file. Use that if you prefer not to keep the password on disk.

# Your email provider's SMTP server. Gmail: smtp.gmail.com on port 587.
smtp_host = "smtp.gmail.com"
smtp_port = 587

# The address you send FROM, NOT your Kindle address. It must be listed in Amazon's
# Approved Personal Document Email List or the email is silently discarded.
smtp_user = "you@gmail.com"

# An app password, not your account password: no provider allows an SMTP client to use the real
# account password. In Gmail: Security -> 2-Step Verification -> App passwords.
smtp_password = "16-character-app-password"

# The @kindle.com address Amazon assigned to your device, in
# Manage Your Content & Devices -> Preferences -> Personal Document Settings.
kindle_address = "12345678901@kindle.com"
"""


def read_config(path: Path) -> tuple[dict[str, str], list[str]]:
    """The settings, as strings, and the problems found while reading them.

    Returns strings rather than parsed numbers because `smtp_port` may arrive as either an integer
    from the file or a string from the environment, and coercing in two places is how a port becomes
    the string `"587"` that a socket rejects.
    """
    values: dict[str, str] = {}
    problems: list[str] = []

    if not path.exists():
        return values, problems

    try:
        import tomllib
    except ImportError:  # pragma: no cover - Python < 3.11
        return values, [f"{path} requires Python 3.11 or newer to read TOML"]

    try:
        with path.open("rb") as handle:
            parsed = tomllib.load(handle)
    except Exception as error:
        return values, [f"{path} could not be read: {error}"]

    for key in SETTINGS:
        if key not in parsed:
            continue
        raw = parsed[key]
        if raw is None:
            problems.append(f"{path}: `{key}` is empty")
        elif isinstance(raw, bool) or not isinstance(raw, (str, int)):
            problems.append(
                f"{path}: `{key}` must be a string or an integer, not {type(raw).__name__}"
            )
        else:
            values[key] = str(raw).strip()

    unknown = sorted(set(parsed) - set(SETTINGS))
    for key in unknown:
        # A typo'd key is the failure that produces "it says the file is missing something I just
        # wrote", so it is named rather than ignored.
        problems.append(f"{path}: `{key}` is not a setting this script recognizes")

    return values, problems


def resolve_settings(path: Path) -> tuple[dict[str, str], list[str]]:
    """The file's settings with the environment on top."""
    from_file, problems = read_config(path)
    resolved = dict(from_file)
    for key, (variable, _why) in SETTINGS.items():
        override = os.environ.get(variable)
        if override:
            resolved[key] = override.strip()
    return resolved, problems


def check_permissions(path: Path) -> str | None:
    """A warning about the file being readable by others, or `None`.

    **Advisory, never a fix.** On POSIX the mode is readable and chmod is a one-liner; on Windows
    there is no equivalent bit, the permission is an ACL, and rewriting a user's file ACL as a side
    effect of running a book converter is not a change to make on their behalf.
    """
    if os.name != "posix" or not path.exists():
        return None
    mode = path.stat().st_mode
    if mode & 0o077:
        return (
            f"{path} is readable by other users on this system "
            f"(mode {mode & 0o777:o}). Run: chmod 600 {path}"
        )
    return None


def fail(message: str) -> int:
    print(f"send_to_kindle: {message}", file=sys.stderr)
    return 1


def check_settings(settings: dict[str, str]) -> list[str]:
    """Names what is missing, rather than dying on the first absent one."""
    return [
        f"{variable} ({why})"
        for (key, (variable, why)) in SETTINGS.items()
        if not settings.get(key)
    ]


def check_book(path: Path) -> list[str]:
    """Everything about the file that would make Amazon refuse it, checked before sending."""
    problems = []

    if not path.exists():
        problems.append(f"{path} does not exist")
        return problems

    size = path.stat().st_size
    suffix = path.suffix.lower()

    if suffix not in SUPPORTED_SUFFIXES:
        problems.append(
            f"{suffix or 'no extension'} is not a format Send to Kindle converts "
            f"({', '.join(sorted(SUPPORTED_SUFFIXES))})"
        )

    if size == 0:
        problems.append(f"{path} is empty")
    elif size > MAX_ATTACHMENT_BYTES:
        megabytes = size / 1024 / 1024
        problems.append(
            f"{path} is {megabytes:.1f} MB and email delivery allows up to 50 MB (the web upload "
            f"allows 200 MB, but email does not)"
        )

    # An epub that is not a zip is a failed build, and Amazon will accept it and then fail to
    # convert it, which surfaces days later as "the book did not arrive" with no reason.
    if suffix == ".epub" and path.read_bytes()[:2] != b"PK":
        problems.append(f"{path} does not start like a zip file, so it is not a valid epub")

    return problems


def build_message(book: Path, sender: str, recipient: str, subject: str | None) -> EmailMessage:
    """The whole message: headers, a short body, and the book as an attachment.

    **The subject is optional and Amazon says so** — the service keys on the attachment, not on the
    subject. It is still set, because the mail lands in a folder the sender will look at and
    "attached to nothing" is hard to identify later.
    """
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=recipient.split("@")[-1])
    # A MIME type that says `application/octet-stream` makes some clients offer to save rather than
    # preview. The book's own type is better, with a fallback for the formats whose suffix Python
    # does not know.
    guessed, _ = mimetypes.guess_type(book.name)
    maintype, subtype = (
        ("application", "epub+zip")
        if book.suffix.lower() == ".epub"
        else ((guessed or "application/octet-stream").split("/", 1))
    )
    if subject:
        message["Subject"] = subject
    else:
        message["Subject"] = book.stem

    message.set_content(
        f"{book.name} sent by send_to_kindle.py.\n\n"
        f"If the book does not appear in your library, the two most likely causes are that\n"
        f"{sender} is not on the Approved Personal Document Email List, or that the device is\n"
        f"offline. Amazon retries delivery for 60 days.\n"
    )
    message.add_attachment(
        book.read_bytes(), maintype=maintype, subtype=subtype, filename=book.name
    )
    return message


def send(message: EmailMessage, host: str, port: int, user: str, password: str) -> int:
    """Authenticates and hands the message over, in this process.

    The password is passed as a Python argument to `login`, which means it exists only as a value on
    the stack here. There is no child process, so there is nowhere else on the machine for it to
    appear.
    """
    # **smtplib, and not `calibre-smtp`.**
    #
    # This used to shell out to calibre's own SMTP tool, on the grounds that it already handled TLS
    # and CA bundles. That was a guess, and it was wrong twice over: calibre-smtp takes its password
    # from `--password` on the command line, so passing it through the environment meant sending an
    # empty password and getting `530 Authentication Required` back — a correct-looking error for a
    # script bug. Measured 2026-10-06: the credential was rejected by `calibre-smtp` and accepted by
    # `smtplib.login` in the same second.
    #
    # `smtplib` handles STARTTLS and certificate verification on its own, and the password never
    # leaves this process: there is no child process, so there is no `ps` output to read it from and
    # no second place on the machine where it exists.
    context = ssl.create_default_context()
    try:
        server_cm = (
            smtplib.SMTP_SSL(host, port, timeout=60, context=context)
            if port == 465
            else smtplib.SMTP(host, port, timeout=60)
        )
        with server_cm as server:
            server.ehlo()
            if port != 465:
                if server.has_extn("starttls"):
                    server.starttls(context=context)
                    server.ehlo()
                else:
                    # Port 465 is implicit SSL, where the handshake happens before the greeting. Anything
                    # else without STARTTLS would put the credential on the wire in the clear, so this is
                    # refused rather than attempted.
                    return fail(
                        f"{host}:{port} did not offer STARTTLS. Gmail uses 587 with STARTTLS; "
                        f"port 465 is implicit SSL and is handled separately. Refusing to send "
                        f"the password without TLS."
                    )

            try:
                server.login(user, password)
            except smtplib.SMTPAuthenticationError as error:
                return diagnose(
                    f"SMTPAuthenticationError: ({error.smtp_code}, {error.smtp_error!r})",
                    host,
                    port,
                )
            except smtplib.SMTPException as error:
                return diagnose(f"{type(error).__name__}: {error}", host, port)

            refused = server.send_message(message)
            if refused:
                # `send_message` returns the recipients it refused, which for a single-recipient
                # message means the server accepted the connection and then declined the envelope.
                return fail(f"the server refused delivery to: {', '.join(refused)}")
    except smtplib.SMTPException as error:
        return diagnose(f"{type(error).__name__}: {error}", host, port)
    except OSError as error:
        return fail(
            f"could not connect to {host}:{port}: {error}\n"
            f"  This is a network or host issue, not a password issue. Check smtp_host and smtp_port."
        )

    return 0


#: The SMTP reply codes that say something specific, and what to say about them. **A code is a
#: diagnosis**, and a generic list of three guesses in front of a code that already names the problem
#: is worse than useless: it sent the reader looking at DNS and a port that were working. So the code
#: is looked up first and the generic list is only reached for the codes nobody has a line for.
SMTP_CODES: list[tuple[str, str]] = [
    (
        r"\b(530|535)\b.*authentic|authentic.*\b(530|535)\b",
        "the server rejected the credential. Two causes, and the first is the common one:\n"
        "  · `smtp_password` is your account password instead of an app password. Google does not\n"
        "    allow an SMTP client to use the real password; you need a 16-character app password\n"
        "    from Google Account -> Security -> 2-Step Verification -> App passwords.\n"
        "  · the app password is valid, but `smtp_user` is not the account that generated it.\n"
        "    An app password belongs to one account; the user must be that same account.",
    ),
    (
        r"\b(534|535)\b.*mechanism|mechanism.*\b(534|535)\b",
        "the server rejected the authentication mechanism. Usually the account does not have 2FA\n"
        "  enabled, and without 2FA Google does not issue app passwords.",
    ),
    (
        r"\b550\b.*(blocked|suspend|not\s+secure|untrusted)",
        "the account is blocked for this client. Google flags it when signing in from an unusual\n"
        "  location; reviewing recent account activity unblocks it.",
    ),
    (
        r"\b(535|554)\b",
        "credential rejected. Check `smtp_password` and `smtp_user` in the config file.",
    ),
    (
        r"gaierror|name or service not known|temporary failure in name resolution",
        "the SMTP host does not resolve. Check `smtp_host`; Gmail is smtp.gmail.com.",
    ),
    (
        r"connection refused|timed out|10060|10061",
        "could not connect to the port. Check `smtp_port`: Gmail uses 587 with STARTTLS.",
    ),
    (
        r"certificate|ssl|SSLError",
        "the TLS certificate could not be verified. You are on a network intercepting TLS; the\n"
        "  book and password were not sent, and delivery fails anyway. Try from another network.",
    ),
    (
        r"message too large|exceeds size",
        "the attachment is larger than the server allows.",
    ),
]


def explain_failure(reason: str, host: str, port: int) -> str:
    """Turns calibre's last line into the one thing that is wrong.

    **The server's own words go first.** When Gmail answers `530 Authentication Required`, that is
    not a hint to consider — it is the diagnosis, and repeating it back with the two things that cause
    it is more use than a ranked list of everything that could be wrong with an SMTP session.
    """
    text = reason.replace("\n", " ")
    label = reason.split(":")[0]

    for pattern, explanation in SMTP_CODES:
        if re.search(pattern, text, flags=re.IGNORECASE):
            return f"{label}: {reason}\n\n{explanation}"

    return (
        f"{label}: {reason}\n\n"
        f"Unrecognized error. Most common causes, from most to least likely:\n"
        f"  · the password is not an app password\n"
        f"  · {host}:{port} does not resolve or refuses connections\n"
        f"  · the server rejects the port; Gmail uses 587 with TLS"
    )


def diagnose(reason: str, host: str, port: int) -> int:
    """Reports one failure as a diagnosis, and returns the exit code.

    `explain_failure` decides *what* is wrong; this decides *how it reads*. Every failure goes through
    here so the three things that have to be true of an error message — the server's own words, one
    specific cause, and the next thing to try — are true of all of them rather than of the ones that
    happened to be written first.
    """
    explanation = explain_failure(reason, host, port)
    label, _, body = explanation.partition("\n\n")
    print(label, file=sys.stderr)
    for line in body.splitlines():
        print(f"  {line}", file=sys.stderr)
    return 1


#: The values the template ships with. A person who runs the first command without editing the file
#: gets a report that looks like a success, so these are refused by name. They are listed here rather
#: than parsed out of `CONFIG_TEMPLATE` because a template that gets reworded would silently change
#: which strings are refused, and that is the wrong direction for a string to move in.
PLACEHOLDERS = {
    "smtp_user": "you@gmail.com",
    "smtp_password": "16-character-app-password",
    "kindle_address": "12345678901@kindle.com",
}


def write_config(path: Path) -> int:
    """Creates the config file with example values, and stops.

    **It never overwrites an existing file.** A command whose name is `--write-config` is the kind
    that gets re-run by reflex after a failure, and overwriting a working config with placeholder
    values would replace a real app password with `16-character-app-password` — a credential
    lost with no error and no way back. The refusal is the whole reason this is safe to leave in a
    script.
    """
    if path.exists():
        print(f"send_to_kindle: {path} already exists; leaving it untouched.", file=sys.stderr)
        print("             Edit that file by hand, or pass --config other.toml", file=sys.stderr)
        return 1

    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # 0o600 from the start where the platform has such a bit. On Windows the mode is ignored, so
        # this is a no-op there and the file gets the default ACL — which for a file in a home
        # directory is usually the user's own account plus administrators.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return write_config(path)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(CONFIG_TEMPLATE)

    print(f"Created {path}.")
    print("\nEdit these four values:")
    print("  smtp_host       your email provider's SMTP server (Gmail: smtp.gmail.com)")
    print("  smtp_user       the address you send FROM, NOT your Kindle address")
    print("  smtp_password   an app password, not your account password")
    print("  kindle_address  your @kindle.com address, from Personal Document Settings")
    print("\nThen run: python send_to_kindle.py book.epub --dry-run")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            with contextlib.suppress(ValueError, OSError):
                stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        prog="send_to_kindle",
        description="Send an EPUB to your Kindle via your account's Send to Kindle email address.",
    )
    parser.add_argument("book", type=Path, nargs="?", help="the .epub (or any supported format)")
    parser.add_argument("--to", help="@kindle.com address; defaults to KINDLE_ADDRESS")
    parser.add_argument(
        "--from", dest="sender", help="sender address; defaults to KINDLE_SMTP_USER"
    )
    parser.add_argument(
        "--subject", help="email subject; defaults to the filename without extension"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would be sent without sending it. Run this first.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=CONFIG_PATH,
        help=f"config file path (default: {CONFIG_PATH})",
    )
    parser.add_argument(
        "--write-config",
        action="store_true",
        help="create the config file with example values and exit. "
        "Never overwrites an existing file.",
    )
    arguments = parser.parse_args()

    if arguments.write_config:
        return write_config(arguments.config)

    if arguments.book is None:
        return fail("missing book file. See --help.")

    # **The file is checked before the credentials are asked for.** A file Amazon would refuse is a
    # fact about the file, and reporting it does not need a password; the reverse order makes a
    # person set up an app password to be told the extension is wrong.
    problems = check_book(arguments.book)
    if problems:
        print("send_to_kindle: cannot send because:", file=sys.stderr)
        for problem in problems:
            print(f"  ! {problem}", file=sys.stderr)
        return 1

    settings, config_problems = resolve_settings(arguments.config)
    for problem in config_problems:
        print(f"send_to_kindle: {problem}", file=sys.stderr)

    permission_warning = check_permissions(arguments.config)
    if permission_warning:
        print(f"send_to_kindle: {permission_warning}", file=sys.stderr)

    missing = check_settings(settings)
    if missing:
        source = arguments.config if arguments.config.exists() else "(does not exist)"
        print(
            f"\nsend_to_kindle: missing settings. Read from {source}, with environment overrides.",
            file=sys.stderr,
        )
        for name in missing:
            print(f"  · {name}", file=sys.stderr)
        if not arguments.config.exists():
            print(
                f"\nCreate the config file with: python {Path(__file__).name} --write-config",
                file=sys.stderr,
            )
        print("\nAlternative, for a single session without editing the file:", file=sys.stderr)
        print(
            "  KINDLE_SMTP_PASSWORD=... python send_to_kindle.py book.epub --dry-run",
            file=sys.stderr,
        )
        return 1

    recipient = arguments.to or settings["kindle_address"]
    sender = arguments.sender or settings["smtp_user"]

    if "@kindle.com" not in recipient.lower():
        return fail(
            f"{recipient} does not look like a Send to Kindle address "
            f"(it should end with @kindle.com)"
        )

    # **The placeholder values are caught by name.** The template ships with `you@gmail.com` and
    # `16-character-app-password` in it, and a person who runs the first command without editing
    # the file gets a valid-looking report that says it would mail to themselves. The values are
    # checked against the ones in the template, which is why the template is a constant and not a
    # string assembled in the message that tells you to edit it.
    for key, placeholder in PLACEHOLDERS.items():
        if settings.get(key) == placeholder:
            return fail(
                f"`{key}` still has the example value from the template. Edit "
                f"{arguments.config} before sending."
            )

    message = build_message(arguments.book, sender, recipient, arguments.subject)
    size = arguments.book.stat().st_size

    print(f"  book        : {arguments.book.name} ({size:,} bytes)")
    print(f"  from        : {sender}")
    print(f"  to          : {recipient}")
    print(f"  subject     : {message['Subject']}")
    print(f"  attachments : 1 of {MAX_ATTACHMENTS} (Send to Kindle limit)")
    print(f"  size        : {size / 1024 / 1024:.1f} MB of 50 MB (email limit)")

    if arguments.dry_run:
        print("\n--dry-run: nothing was sent.")
        print(f"Email subject: {message['Subject']!r}")
        print("If this looks right, re-run without --dry-run.")
        return 0

    print()
    # **Flushed before the send.** stdout is block-buffered when it is a pipe and stderr is not, so
    # without this the failure diagnosis — which goes to stderr — is printed *above* the summary it
    # belongs under, and the reader meets the answer before the question.
    sys.stdout.flush()
    result = send(
        message,
        settings["smtp_host"],
        int(settings["smtp_port"]),
        sender,
        settings["smtp_password"],
    )
    if result == 0:
        print("\nSent. Amazon converts the file and delivers it to your library; this usually")
        print("takes a few seconds. If it does not appear, the most likely cause is that")
        print(f"{sender} is not on the Approved Personal Document Email List.")
    return result


if __name__ == "__main__":
    sys.exit(main())
