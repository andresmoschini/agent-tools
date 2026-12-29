#!/usr/bin/env python3
"""Prueba la credencial de SMTP contra el servidor, sin el resto del script.

**Por qué existe:** cuando un envío falla, hay dos preguntas y una sola respuesta: *¿está mal la
contraseña o está mal el programa?*. Un error que viene de `calibre-smtp` mezcla las dos, porque el
mensaje lo produce una biblioteca de terceros. Esta prueba habla SMTP directamente y muestra la
respuesta textual del servidor, que para Gmail es el dato que decide.

    python check_credential.py

Sale con 0 si la credencial sirve, con 1 si el servidor la rechaza.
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
        print(f"No está {config}.", file=sys.stderr)
        return 1

    import tomllib

    with config.open("rb") as handle:
        settings = tomllib.load(handle)

    host = settings.get("smtp_host", "smtp.gmail.com")
    port = int(settings.get("smtp_port", 587))
    user = settings.get("smtp_user", "")
    password = settings.get("smtp_password", "")

    print(f"servidor : {host}:{port}")
    print(f"usuario  : {user}")
    print(
        f"password : {len(password)} caracteres, "
        f"{password.count(' ')} espacios, guion bajo inicial: {password.startswith('_')}"
    )

    print("\n1. Conexión y saludo (sin credenciales)…")
    try:
        server = smtplib.SMTP(host, port, timeout=30)
    except Exception as error:
        return fail(
            f"   No se pudo conectar: {type(error).__name__}: {error}\n"
            f"   Eso es de red o de host, no de contraseña. Revisá smtp_host y smtp_port."
        )

    with server:
        server.ehlo()
        # Gmail anuncia STARTTLS en 587. Sin esto la contraseña viajaría en claro y el servidor la
        # rechazaría — y sería el mismo 530, por una razón completamente distinta.
        if server.has_extn("starttls"):
            print("   STARTTLS disponible: subiendo a TLS…")
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
        else:
            return fail(
                "   El servidor no ofreció STARTTLS. Sin TLS la contraseña iría en claro y Gmail la\n"
                "   rechaza: 587 es el puerto correcto y debería ofrecerlo. Si esto aparece, el\n"
                "   puerto probablemente sea 465."
            )

        capabilities = sorted(c for c in server.esmtp_features if c.islower())
        print(f"   capacidades: {', '.join(capabilities) or '(ninguna)'}")

        print("\n2. Autenticación…")
        try:
            server.login(user, password)
        except smtplib.SMTPAuthenticationError as error:
            code, text = error.smtp_code, error.smtp_error
            print(f"   RECHAZADA — {code} {text.decode('utf-8', 'replace')}")
            return explain_rejection(code, user, password)
        except smtplib.SMTPException as error:
            return fail(f"   Falló la autenticación: {type(error).__name__}: {error}")

    print("\n   ACEPTADA. La credencial sirve y el servidor es el correcto.")
    print("   Si el envío por send_to_kindle.py sigue fallando, el problema está en el script.")
    return 0


def explain_rejection(code: int, user: str, password: str) -> int:
    """Qué significa este código, y qué mirar en este archivo."""
    print("\nQué significa:")
    if code in (530, 535, 534):
        print("   El servidor rechaza la credencial. El host y el puerto ya quedaron probados")
        print("   arriba, así que el problema es la contraseña.")
        print()
        if len(password) != 16:
            print(
                f"   · la contraseña tiene {len(password)} caracteres y una app password de Google"
            )
            print("     tiene 16. No es una app password.")
        else:
            print(
                "   · tiene 16 caracteres, así que el formato es el de una app password. Entonces:"
            )
            print("     · ¿es de ESTA cuenta? Una app password pertenece a una cuenta y el usuario")
            print(f"       tiene que ser esa misma. Generala desde {user}, no desde otra.")
            print(
                "     · ¿la revocaste después de usarla? Google muestra las app passwords activas"
            )
            print("       en la misma página; una revocada deja de funcionar sin aviso.")
            print(
                "     · ¿pudiste siquiera generarla? Si la cuenta no tiene verificación en 2 pasos,"
            )
            print("       Google no ofrece app passwords. También las bloquea cuando la 2FA usa")
            print("       sólo llaves de seguridad, o cuando está activo Advanced Protection.")
    else:
        print(f"   Código {code} no reconocido. Copialo junto al texto de arriba.")
    return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            with contextlib.suppress(ValueError, OSError):
                stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
