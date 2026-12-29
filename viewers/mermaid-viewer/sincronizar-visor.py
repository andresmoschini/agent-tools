"""Sincroniza el contenido embebido del visor desde los archivos .mmd.

El visor (`visor_mermaid_invoice_reader.html`) guarda cada diagrama en un
bloque `<script type="text/plain" id="src-...">` para poder abrirse con doble
click, sin servidor. Ese mecanismo lo vuelve una segunda copia que diverge:
este script la reemplaza desde la única fuente de verdad, los `.mmd` de esta
carpeta.

Uso:  python sincronizar-visor.py

Solo toca el cuerpo de los bloques mapeados (y crea los que falten, antes del
script principal). No toca catálogo, grupos ni lógica: eso se edita a mano en
el HTML. Es idempotente: correrlo dos veces deja el archivo idéntico.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VISOR = HERE / "visor_mermaid_invoice_reader.html"

# id del bloque embebido -> archivo .mmd que es su fuente de verdad
BLOCKS = {
    "src-aws-arch": "aws-architecture-invoice-reader-2026-12-11.mmd",
    "src-aws-seq": "aws-idempotency-sequence-invoice-reader-2026-12-11.mmd",
    "src-aws-state": "aws-job-state-lifecycle-invoice-reader-2026-12-11.mmd",
    "src-current-arch": "current-local-architecture-invoice-reader-2026-12-11.mmd",
    "src-current-batch": "current-batch-run-sequence-invoice-reader-2026-12-11.mmd",
}

MAIN_SCRIPT_RE = re.compile(r"<script>\r?\n\(\(\) => \{")


def block_pattern(block_id: str) -> re.Pattern[str]:
    return re.compile(
        r'(<script type="text/plain" id="' + re.escape(block_id) + r'">).*?(</script>)',
        re.DOTALL,
    )


def main() -> int:
    raw = VISOR.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"

    for block_id, filename in BLOCKS.items():
        source = HERE / filename
        if not source.is_file():
            print(f"ERROR: falta el .mmd {filename}", file=sys.stderr)
            return 1
        content = source.read_text(encoding="utf-8").strip()
        if "</script>" in content:
            print(f"ERROR: {filename} contiene </script>, imposible embeber", file=sys.stderr)
            return 1

        pattern = block_pattern(block_id)
        replacement = rf"\g<1>{newline}{content}{newline}\g<2>"
        raw, count = pattern.subn(replacement, raw, count=1)
        if count:
            print(f"sincronizado  {block_id} <- {filename}")
            continue

        block = (
            f'<script type="text/plain" id="{block_id}">{newline}'
            f"{content}{newline}</script>{newline}{newline}"
        )
        raw, count = MAIN_SCRIPT_RE.subn(block + "<script>" + newline + "(() => {", raw, count=1)
        if not count:
            print("ERROR: no encontre el script principal del visor", file=sys.stderr)
            return 1
        print(f"insertado     {block_id} <- {filename}")

    VISOR.write_bytes(raw.encode("utf-8"))
    print(f"OK: {VISOR.name} actualizado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
