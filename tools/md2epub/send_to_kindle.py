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
smtp_password = "la app password de 16 caracteres"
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

## Why calibre-smtp and not smtplib

Calibre is almost always installed on a machine that has books in it, and `calibre-smtp` is the
piece of it that already handles TLS, CA bundles, and the awkward difference between implicit TLS
(port 465) and STARTTLS (port 587). Its **filter mode** takes a complete message on stdin, which is
what makes it usable here: this script builds the whole MIME message — headers, body, attachment —
and hands it over, so the message is assembled by code that is in this file and can be read, rather
than by a library whose assembly rules would have to be trusted.

If calibre is not installed, `python -m smtplib` is not a fallback that works; use any SMTP client
and attach the file by hand.
"""

from __future__ import annotations

import argparse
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
SUPPORTED_SUFFIXES = {".epub", ".pdf", ".doc", ".docx", ".txt", ".rtf", ".htm", ".html",
                      ".png", ".gif", ".jpg", ".jpeg", ".bmp"}

#: Where the settings live when they are in a file rather than in the environment.
CONFIG_PATH = Path.home() / ".kindle-send.toml"

#: Setting name in the file -> environment variable that overrides it. One table, because a mapping
#: written twice is a mapping that disagrees with itself the first time somebody adds a field.
SETTINGS: dict[str, tuple[str, str]] = {
    # file key: (environment variable, what it is)
    "smtp_host": ("KINDLE_SMTP_HOST", "el servidor SMTP, p.ej. smtp.gmail.com"),
    "smtp_port": ("KINDLE_SMTP_PORT", "el puerto, p.ej. 587"),
    "smtp_user": ("KINDLE_SMTP_USER", "tu dirección de correo — también es el From"),
    "smtp_password": ("KINDLE_SMTP_PASSWORD", "una app password, NO la contraseña de la cuenta"),
    "kindle_address": ("KINDLE_ADDRESS", "tu dirección @kindle.com, de Personal Document Settings"),
}

#: What a sample config looks like when it is printed. The password is a placeholder, not a value:
#: this is the text a person copies, and a real credential has no business in an example.
CONFIG_TEMPLATE = """\
# Configuración de send_to_kindle.py. Se lee de ~/.kindle-send.toml.
#
# Este archivo guarda una credencial, así que conviene que sólo vos lo puedas leer. El script avisa
# si puede y no hace nada por vos: en Windows el permiso es una ACL, no un chmod, y en Linux o macOS
# alcanza con `chmod 600 ~/.kindle-send.toml`.
#
# Cualquier valor puede sobreescribirse con una variable de entorno del mismo nombre en KINDLE_*, que
# tiene precedencia sobre lo de acá. Eso sirve para no dejar la contraseña escrita en un archivo.

# Servidor SMTP de tu proveedor de correo. Gmail: smtp.gmail.com con puerto 587.
smtp_host = "smtp.gmail.com"
smtp_port = 587

# La dirección desde la que se envía, NO la de tu Kindle. Tiene que estar en la
# Approved Personal Document Email List de Amazon o el correo se descarta en silencio.
smtp_user = "tu@gmail.com"

# Una app password, no la contraseña de la cuenta: ningún proveedor deja que un cliente SMTP use la
# contraseña real. En Gmail, Security -> 2-Step Verification -> App passwords.
smtp_password = "app-password-de-16-caracteres"

# La dirección @kindle.com que te asignó Amazon, en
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
        return values, [f"{path} necesita Python 3.11 o superior para leer TOML"]

    try:
        with path.open("rb") as handle:
            parsed = tomllib.load(handle)
    except Exception as error:  # noqa: BLE001 - the parse error is the report
        return values, [f"{path} no se pudo leer: {error}"]

    for key, (variable, why) in SETTINGS.items():
        if key not in parsed:
            continue
        raw = parsed[key]
        if raw is None:
            problems.append(f"{path}: `{key}` está vacío")
        elif isinstance(raw, bool) or not isinstance(raw, (str, int)):
            problems.append(f"{path}: `{key}` tiene que ser texto o un número, no {type(raw).__name__}")
        else:
            values[key] = str(raw).strip()

    unknown = sorted(set(parsed) - set(SETTINGS))
    for key in unknown:
        # A typo'd key is the failure that produces "it says the file is missing something I just
        # wrote", so it is named rather than ignored.
        problems.append(f"{path}: `{key}` no es un ajuste que este script conozca")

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
            f"{path} lo pueden leer otros usuarios del sistema "
            f"(modo {mode & 0o777:o}). Ejecutá: chmod 600 {path}"
        )
    return None


def fail(message: str) -> int:
    print(f"send_to_kindle: {message}", file=sys.stderr)
    return 1


def check_settings(settings: dict[str, str]) -> list[str]:
    """Names what is missing, rather than dying on the first absent one."""
    return [f"{variable} ({why})" for (key, (variable, why)) in SETTINGS.items()
            if not settings.get(key)]


def check_book(path: Path) -> list[str]:
    """Everything about the file that would make Amazon refuse it, checked before sending."""
    problems = []

    if not path.exists():
        problems.append(f"{path} no existe")
        return problems

    size = path.stat().st_size
    suffix = path.suffix.lower()

    if suffix not in SUPPORTED_SUFFIXES:
        problems.append(
            f"{suffix or 'sin extensión'} no es un formato que Send to Kindle convierta "
            f"({', '.join(sorted(SUPPORTED_SUFFIXES))})"
        )

    if size == 0:
        problems.append(f"{path} está vacío")
    elif size > MAX_ATTACHMENT_BYTES:
        megabytes = size / 1024 / 1024
        problems.append(
            f"{path} pesa {megabytes:.1f} MB y el correo admite 50 MB (la subida por web admite "
            f"200 MB, pero esta puerta no)"
        )

    # An epub that is not a zip is a failed build, and Amazon will accept it and then fail to
    # convert it, which surfaces days later as "the book did not arrive" with no reason.
    if suffix == ".epub":
        if not path.read_bytes()[:2] == b"PK":
            problems.append(f"{path} no empieza como un zip, así que no es un epub válido")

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
    maintype, subtype = ("application", "epub+zip") if book.suffix.lower() == ".epub" else (
        (guessed or "application/octet-stream").split("/", 1)
    )
    if subject:
        message["Subject"] = subject
    else:
        message["Subject"] = book.stem

    message.set_content(
        f"{book.name} enviado por send_to_kindle.py.\n\n"
        f"Si el libro no aparece en la biblioteca, las dos causas más probables son que\n"
        f"{sender} no está en la Approved Personal Document Email List, o que el dispositivo no\n"
        f"está conectado. Amazon reintenta la entrega durante 60 días.\n"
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
                        f"{host}:{port} no ofreció STARTTLS. Gmail usa 587 con STARTTLS; el 465 es "
                        f"implícito y se maneja distinto. No se manda la contraseña sin TLS."
                    )

            try:
                server.login(user, password)
            except smtplib.SMTPAuthenticationError as error:
                return diagnose(
                    f"SMTPAuthenticationError: ({error.smtp_code}, {error.smtp_error!r})",
                    host, port,
                )
            except smtplib.SMTPException as error:
                return diagnose(f"{type(error).__name__}: {error}", host, port)

            refused = server.send_message(message)
            if refused:
                # `send_message` returns the recipients it refused, which for a single-recipient
                # message means the server accepted the connection and then declined the envelope.
                return fail(f"el servidor rechazó el envío a: {', '.join(refused)}")
    except smtplib.SMTPException as error:
        return diagnose(f"{type(error).__name__}: {error}", host, port)
    except OSError as error:
        return fail(
            f"no se pudo abrir la conexión con {host}:{port}: {error}\n"
            f"  Eso es de red o de host, no de contraseña. Revisá smtp_host y smtp_port."
        )

    return 0


#: The SMTP reply codes that say something specific, and what to say about them. **A code is a
#: diagnosis**, and a generic list of three guesses in front of a code that already names the problem
#: is worse than useless: it sent the reader looking at DNS and a port that were working. So the code
#: is looked up first and the generic list is only reached for the codes nobody has a line for.
SMTP_CODES: list[tuple[str, str]] = [
    (
        r"\b(530|535)\b.*authentic|authentic.*\b(530|535)\b",
        "el servidor rechazó la credencial. Dos causas, y la primera es la común:\n"
        "  · `smtp_password` es la contraseña de la cuenta y no una app password. Google no permite\n"
        "    que un cliente SMTP use la contraseña real; hace falta una de 16 caracteres de\n"
        "    Google Account -> Security -> 2-Step Verification -> App passwords.\n"
        "  · la app password es correcta pero `smtp_user` no es la misma cuenta que la generó.\n"
        "    La app password pertenece a una cuenta; el usuario tiene que ser esa misma cuenta.",
    ),
    (
        r"\b(534|535)\b.*mechanism|mechanism.*\b(534|535)\b",
        "el servidor rechazó el mecanismo de autenticación. Suele ser que la cuenta no tiene 2FA\n"
        "  activada, y sin 2FA Google no emite app passwords.",
    ),
    (
        r"\b550\b.*(blocked|suspend|not\s+secure|untrusted)",
        "la cuenta está bloqueada para este cliente. Google la marca así cuando se intenta entrar\n"
            "  desde una ubicación no habitual; revisar la actividad reciente de la cuenta lo\n"
            "  desbloquea.",
    ),
    (
        r"\b(535|554)\b",
        "credencial rechazada. Revisá `smtp_password` y `smtp_user` en el archivo de configuración.",
    ),
    (
        r"gaierror|name or service not known|temporary failure in name resolution",
        "el servidor SMTP no resuelve. Revisá `smtp_host`; Gmail es smtp.gmail.com.",
    ),
    (
        r"connection refused|timed out|10060|10061",
        "no se pudo conectar al puerto. Revisá `smtp_port`: Gmail usa 587 con STARTTLS.",
    ),
    (
        r"certificate|ssl|SSLError",
        "el certificado TLS no se pudo verificar. Pasás por una red que intercepta TLS; el libro y\n"
        "  la contraseña no se habrían enviado, pero el envío falla igual. Probá desde otra red.",
    ),
    (
        r"message too large|exceeds size",
        "el adjunto es más grande de lo que el servidor acepta.",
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
        f"No reconocí este error. Lo más común, de más a menos probable:\n"
        f"  · la contraseña no es una app password\n"
        f"  · {host}:{port} no resuelve o no acepta conexiones\n"
        f"  · el servidor rechaza el puerto; Gmail usa 587 con TLS"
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
    "smtp_user": "tu@gmail.com",
    "smtp_password": "app-password-de-16-caracteres",
    "kindle_address": "12345678901@kindle.com",
}


def write_config(path: Path) -> int:
    """Creates the config file with example values, and stops.

    **It never overwrites an existing file.** A command whose name is `--write-config` is the kind
    that gets re-run by reflex after a failure, and overwriting a working config with placeholder
    values would replace a real app password with `app-password-de-16-caracteres` — a credential
    lost with no error and no way back. The refusal is the whole reason this is safe to leave in a
    script.
    """
    if path.exists():
        print(f"send_to_kindle: {path} ya existe; no se toca.", file=sys.stderr)
        print(f"             Editá ese archivo a mano, o usá --config otro.ruta", file=sys.stderr)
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

    print(f"{path} creado.")
    print("\nEditá estos cuatro valores:")
    print("  smtp_host       el servidor SMTP de tu proveedor (Gmail: smtp.gmail.com)")
    print("  smtp_user       la dirección desde la que mandás, NO la de tu Kindle")
    print("  smtp_password   una app password, no la contraseña de la cuenta")
    print("  kindle_address  tu dirección @kindle.com, de Personal Document Settings")
    print("\nDespués:  python send_to_kindle.py libro.epub --dry-run")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass

    parser = argparse.ArgumentParser(
        prog="send_to_kindle",
        description="Envía un epub a tu Kindle por la dirección de Send to Kindle de tu cuenta.",
    )
    parser.add_argument("book", type=Path, nargs="?", help="el .epub (o cualquier formato admitido)")
    parser.add_argument("--to", help="dirección @kindle.com; si no, se usa KINDLE_ADDRESS")
    parser.add_argument("--from", dest="sender", help="remitente; si no, se usa KINDLE_SMTP_USER")
    parser.add_argument("--subject", help="asunto; por defecto, el nombre del archivo sin extensión")
    parser.add_argument("--dry-run", action="store_true",
                        help="enseña lo que se enviaría y no lo envía. Es lo que hay que correr "
                             "la primera vez.")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH,
                        help=f"archivo de configuración (por defecto: {CONFIG_PATH})")
    parser.add_argument("--write-config", action="store_true",
                        help="crea el archivo de configuración con valores de ejemplo y sale. "
                             "No sobreescribe uno que ya existe.")
    arguments = parser.parse_args()

    if arguments.write_config:
        return write_config(arguments.config)

    if arguments.book is None:
        return fail("falta el archivo del libro. Mirá --help.")

    if not arguments.config.exists():
        print(f"send_to_kindle: no está {arguments.config}\n", file=sys.stderr)
        print("El archivo se crea una vez, con los valores ya puestos:", file=sys.stderr)
        print(f"  python {Path(__file__).name} --write-config\n", file=sys.stderr)
        print("Después se edita a mano y se corre con --dry-run.", file=sys.stderr)
        return 1

    # **The file is checked before the credentials are asked for.** A file Amazon would refuse is a
    # fact about the file, and reporting it does not need a password; the reverse order makes a
    # person set up an app password to be told the extension is wrong.
    problems = check_book(arguments.book)
    if problems:
        print("send_to_kindle: el envío no se hace porque:", file=sys.stderr)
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
        source = arguments.config if arguments.config.exists() else "(no existe)"
        print(f"\nsend_to_kindle: faltan ajustes. Se leen de {source}, y el entorno los pisa.",
              file=sys.stderr)
        for name in missing:
            print(f"  · {name}", file=sys.stderr)
        if not arguments.config.exists():
            print(f"\nEl archivo se crea con: python {Path(__file__).name} --write-config",
                  file=sys.stderr)
        print("\nAlternativa, para una sesión y sin tocar el archivo:", file=sys.stderr)
        print("  KINDLE_SMTP_PASSWORD=... python send_to_kindle.py book.epub --dry-run",
              file=sys.stderr)
        return 1

    recipient = arguments.to or settings["kindle_address"]
    sender = arguments.sender or settings["smtp_user"]

    if "@kindle.com" not in recipient.lower():
        return fail(f"{recipient} no parece una dirección de Send to Kindle "
                    f"(debería terminar en @kindle.com)")

    # **The placeholder values are caught by name.** The template ships with `tu@gmail.com` and
    # `app-password-de-16-caracteres` in it, and a person who runs the first command without editing
    # the file gets a valid-looking report that says it would mail to themselves. The values are
    # checked against the ones in the template, which is why the template is a constant and not a
    # string assembled in the message that tells you to edit it.
    for key, placeholder in PLACEHOLDERS.items():
        if settings.get(key) == placeholder:
            return fail(
                f"`{key}` todavía tiene el valor de ejemplo del archivo. Editá "
                f"{arguments.config} antes de mandar."
            )

    message = build_message(arguments.book, sender, recipient, arguments.subject)
    size = arguments.book.stat().st_size

    print(f"  libro     : {arguments.book.name} ({size:,} bytes)")
    print(f"  de        : {sender}")
    print(f"  a         : {recipient}")
    print(f"  asunto    : {message['Subject']}")
    print(f"  adjuntos  : 1 de {MAX_ATTACHMENTS} (límite de Send to Kindle)")
    print(f"  tamaño    : {size / 1024 / 1024:.1f} MB de 50 MB (límite del correo)")

    if arguments.dry_run:
        print("\n--dry-run: no se envió nada.")
        print(f"Asunto del correo: {message['Subject']!r}")
        print("Si esto es lo que querías, sacá --dry-run.")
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
        print("\nEnviado. Amazon convierte el archivo y lo deja en la biblioteca; suele tardar")
        print("unos segundos. Si no aparece, la causa más probable es que")
        print(f"{sender} no esté en la Approved Personal Document Email List.")
    return result


if __name__ == "__main__":
    sys.exit(main())