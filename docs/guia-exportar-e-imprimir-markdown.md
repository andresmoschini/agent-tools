# Guía rápida: imprimir drafts y exportarlos a EPUB / Kindle

Referencia en español para los dos skills locales instalados en `C:\Users\amoschini\.agents\skills\`:

- **`markdown-to-print`**: convierte un `.md` a PDF estilo Typora GitHub (2 páginas por hoja en A4 apaisado por defecto), lo abre para revisar o lo manda directo a la impresora sin diálogo.
- **`markdown-to-epub`**: convierte un `.md` a EPUB 3 (con tabla de contenidos, estilos y diagramas preservados) y opcionalmente lo envía por mail al Kindle.

## Qué herramienta usar

| Necesidad | Herramienta | Salida por defecto |
| --- | --- | --- |
| Leer en papel (2 páginas por hoja, láser B&N) | `markdown-to-print` | `<stem>.2up.pdf` (o `%TEMP%\md2print\` con `--print` / `--temp`) |
| Leer en Kindle, teléfono o tablet | `markdown-to-epub` | `<stem>.epub` |
| Mandar un draft directo al Kindle | `send_to_kindle.py` | Envío SMTP STARTTLS a `@kindle.com` |

> **Ojo con Git en `monospace-drafts`:** `.gitignore` solo ignora `node_modules/` y `.cspellcache`. No ignora `*.pdf` ni `*.epub`. Si solo querés previsualizar o imprimir sin dejar archivos en el repo, usá `--temp` (en `md2print.py`, `--print` ya escribe en `%TEMP%\md2print\` automáticamente).

---

## 1. Imprimir o generar PDF (`markdown-to-print`)

Ubicación: `C:\Users\amoschini\.agents\skills\markdown-to-print\`

- Script principal: `scripts\md2print.py`
- Estilos: `scripts\github-print.css`
- Skill: `SKILL.md`

### Comandos más comunes

```powershell
# Generar PDF 2-up al lado del .md, con reporte de verificación
python C:\Users\amoschini\.agents\skills\markdown-to-print\scripts\md2print.py ruta\draft.md --verify

# Previsualizar en SumatraPDF sin ensuciar el repo de drafts
python C:\Users\amoschini\.agents\skills\markdown-to-print\scripts\md2print.py ruta\draft.md --temp --open

# Imprimir directo (2 páginas por hoja A4 apaisado, sin diálogo) en Xerox Phaser 3020
python C:\Users\amoschini\.agents\skills\markdown-to-print\scripts\md2print.py ruta\draft.md --print

# Guardar en una ruta explícita y conservar también el PDF 1-up vertical
python C:\Users\amoschini\.agents\skills\markdown-to-print\scripts\md2print.py ruta\draft.md salida.2up.pdf --keep-1up --verify

# Generar PDF normal de 1 página por hoja (A4 vertical)
python C:\Users\amoschini\.agents\skills\markdown-to-print\scripts\md2print.py ruta\draft.md --nup 1 --verify
```

### Doble faz manual (la `Xerox Phaser 3020` es simple faz)

```powershell
# 1. Imprimir hojas impares
python C:\Users\amoschini\.agents\skills\markdown-to-print\scripts\md2print.py ruta\draft.md --print --pages odd

# 2. Dar vuelta la pila en la bandeja y luego imprimir hojas pares
python C:\Users\amoschini\.agents\skills\markdown-to-print\scripts\md2print.py ruta\draft.md --print --pages even
```

### Flags disponibles

| Flag | Default | Qué hace |
| --- | --- | --- |
| `OUTPUT.pdf` | `<stem>.2up.pdf` (o `%TEMP%\md2print\` con `--print`) | Ruta de salida explícita. |
| `--nup {1,2}` | `2` | `2` impone dos páginas verticales lado a lado en cada hoja apaisada. |
| `--paper {a4,letter}` | `a4` | Tamaño físico de papel (`a4` = 210×297 mm, igual que los PDFs de Typora). |
| `--font-size PX` | `17` | Tamaño base de fuente CSS en cada página lógica antes del escalado 2-up (los títulos mantienen tamaño compacto). |
| `--title TITLE` | Primer `#` o nombre de archivo | Sobreescribe el título del encabezado superior. |
| `--lang LANG` | Auto-detectado (`es` / `en`) | Define el atributo `lang` del HTML. |
| `--no-header` | off | Omite encabezado y pie de página (título, fecha, archivo, `X / N`). |
| `--no-divider` | off | Omite la línea vertical fina entre las dos páginas en modo 2-up. |
| `--keep-1up` | off | Guarda también `<stem>.1up.pdf` al lado del PDF 2-up. |
| `--mermaid {auto,off}` | `auto` | Renderiza bloques ```` ```mermaid ```` offline usando `mermaid.min.js` local. |
| `--print` | off | Envía el PDF directo a la impresora en silencio vía `SumatraPDF.exe`. |
| `--printer NAME` | `Xerox Phaser 3020` | Nombre de la impresora de Windows. |
| `--pages SPEC` | todas | Rango o `odd` / `even` para SumatraPDF (ej. `1-4`, `odd`, `even`). |
| `--copies N` | `1` | Cantidad de copias al imprimir. |
| `--print-rotate {auto,none}` | `auto` | En 2-up con `--print`, `auto` envía una copia temporal pre-rotada en vertical (`210×297 mm`, 90° antihorario) para que drivers GDI como la `Xerox Phaser 3020` impriman a hoja completa sin achicarla. El PDF guardado sigue horizontal para leer en pantalla. |
| `--temp` | off | Escribe el PDF en `%TEMP%\md2print\` en lugar de al lado del `.md`. |
| `--open` | off | Abre el PDF generado en SumatraPDF. |
| `--verify` | off | Imprime resumen de título, idioma, fuentes, estado de Mermaid e imágenes faltantes. |

### Cómo funciona y qué ya está instalado

Usa únicamente herramientas ya presentes en la máquina (cero instalaciones extra):

- **Python 3.13**: `markdown-it-py` (tablas, tachado), `pygments` (resaltado de código en paleta apta para B&N), `PyMuPDF` (`fitz`, para imposición 2-up).
- **Google Chrome (headless)** (fallback a Edge): exporta el HTML a PDF A4 respetando `@page`, encabezados/pies y `thead` repetido en tablas largas.
- **SumatraPDF**: vista previa (`--open`) e impresión silenciosa (`--print`).
- **Fuentes de Typora**: si existe `%APPDATA%\Typora\themes\github\`, reutiliza `Open Sans` (`.woff2`) local; si no, cae a `Segoe UI` / `Helvetica Neue` / `Arial`.
- **Mermaid offline**: busca `mermaid.min.js` en `invoice-reader\node_modules\`, `monospace-studio\node_modules\`, `monospace-drafts\node_modules\` o caché `_npx` (se puede forzar con la variable de entorno `MD2PRINT_MERMAID_JS`).

### Qué resuelve automáticamente

- **Desajuste de papel en el driver:** en Windows la `Xerox Phaser 3020` figura con `PaperSize: Letter` por defecto, mientras que tus exportaciones de Typora son **A4**. `--print` le pasa explícitamente `paper=A4,landscape,shrink` a SumatraPDF para que no recorte. Si la bandeja tiene Letter, usá `--paper letter`.
- **Diagramas ASCII y bloques `<pre>` anchos:** detecta caracteres box-drawing y reduce la fuente automáticamente (hasta `6.4px`) en vez de hacer wrap, manteniendo la alineación intacta.
- **Mermaid sin doble render ni recortes:** usa la clase `.md2print-mermaid` (evita que Mermaid 11 auto-renderice antes de `initialize()`), espera `document.fonts.ready` y renderiza con `htmlLabels: false` para que no se recorten etiquetas de nodos ni aristas.
- **Impresión monocromática:** texto `#1f2328`, fondos grises suaves (`#f6f8fa`) para ahorrar tóner y alerts de GitHub (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`) diferenciados por tipo de borde (sólido, grueso, punteado, doble) para que se distingan en B&N.
- **Frontmatter YAML, task lists e imágenes locales:** los task lists se dibujan como checkboxes vectoriales, los frontmatter relevantes (`author`, `date`, `status`, `version`, `project`) aparecen en una barra sutil, y las imágenes relativas se resuelven a `file:///`.

### Nota de verificación

- Se probó visualmente con dos drafts reales: `00-sintesis-flujos-ia.md` (14 páginas lógicas → 7 hojas 2-up) y `174-una-aplicacion-a-pantalla-completa-cuyo-chrome-es-una-interfaz-real.md` (13 páginas lógicas → 7 hojas 2-up, con Mermaid SVG nítido sin recortes).
- Antes de mandar un documento largo (`> 10` hojas) directo a `--print`, conviene previsualizar con `--temp --open`.

---

## 2. Exportar a EPUB 3 y enviar a Kindle (`markdown-to-epub`)

Ubicación: `C:\Users\amoschini\.agents\skills\markdown-to-epub\`

- Generador EPUB: `scripts\md2epub.py`
- Envío a Kindle: `scripts\send_to_kindle.py`
- Diagnóstico SMTP: `scripts\check_credential.py`
- Skill: `SKILL.md`

### Requisitos

```powershell
pip install ebooklib markdown
# En Windows, si hace falta:
pip install --user ebooklib markdown
```

Calibre es opcional: solo se usa si pasás `--deep` (`ebook-convert` en el `PATH`). Construir y enviar un EPUB funciona solo con la librería estándar + `ebooklib` + `markdown`.

*(Alternativa de último recurso si faltaran ambas librerías: `ebook-convert NOTES.md book.epub`, aunque pierde el control sobre fences/tablas y no tiene verificación posterior.)*

### 2.0 Todo en un solo comando (`md2kindle.py`)

Convierte `.md` → `.epub` con `--verify` (en `%TEMP%\md2kindle\` para no ensuciar el repo), auto-detecta `es`/`en` y lo manda al Kindle vía `send_to_kindle.py`. Si la verificación falla, aborta antes de enviar.

```powershell
# Probar todo sin enviar el correo
python C:\Users\amoschini\.agents\skills\markdown-to-epub\scripts\md2kindle.py ruta\draft.md --dry-run

# Convertir, verificar y enviar en un solo paso
python C:\Users\amoschini\.agents\skills\markdown-to-epub\scripts\md2kindle.py ruta\draft.md

# Guardar también el .epub junto al .md
python C:\Users\amoschini\.agents\skills\markdown-to-epub\scripts\md2kindle.py ruta\draft.md --keep
```

*(Admite `--out`, `--keep`, `--lang`, `--title`, `--author`, `--cover`, `--description`, `--deep`, `--no-mermaid`, `--to`, `--subject`, `--config` y `--dry-run`.)*

### 2.1 Construir el EPUB (`md2epub.py`)

```powershell
# Caso básico -> genera NOTES.epub
python C:\Users\amoschini\.agents\skills\markdown-to-epub\scripts\md2epub.py NOTES.md --verify

# Con metadatos, portada y verificación profunda con Calibre
python C:\Users\amoschini\.agents\skills\markdown-to-epub\scripts\md2epub.py doc.md out.epub `
    --lang es --author "Andrés Moschini" --title "Título" --cover cover.png `
    --verify --deep
```

| Flag | Qué hace |
| --- | --- |
| `--lang` | `es`, `en`, `pt`… Define el idioma del paquete (separación en sílabas y fuente en el lector) y el título del capítulo inicial (`Prefacio` / `Preface`). Elegilo según el texto. |
| `--title` | Por defecto usa el primer `#` del documento. Útil si el H1 es un slug o querés otro título. |
| `--author` | Se guarda en los metadatos; si falta, el lector lo muestra como anónimo. |
| `--cover` | Imagen `.png` o `.jpg` usada como miniatura de portada (`create_page=False`). |
| `--description` | Descripción corta del libro. |
| `--verify` | **Pasalo siempre.** Tarda menos de un segundo y detecta fallos silenciosos: CSS con ruta rota, capítulo ausente en la navegación, bloques de código convertidos en prosa, portada inencontrable. |
| `--deep` | Convierte también con Calibre (`ebook-convert`) para una segunda validación independiente. Requiere Calibre en el `PATH`. |
| `--no-mermaid` | Deja los bloques ```` ```mermaid ```` como texto crudo. Por defecto se renderizan offline a PNG en escala de grises (`images/mermaid-XX.png`) con Chrome headless + `mermaid.min.js` local + PyMuPDF. |

#### Cómo divide los capítulos

- Por defecto corta en cada `##` (cada sección es un archivo XHTML independiente, no anclas dentro de un solo HTML).
- Para documentos más profundos (ej. specs que se dividen en `###`), se ajusta `split_chapters(..., heading_level=...)` dentro del script.
- Si el documento no tiene `##`, genera un único capítulo (`Prefacio` / `Preface`) sin error.

#### Fallos silenciosos que el script ya evita

- **Un archivo por capítulo:** muchos lectores ignoran anclas internas y muestran una sola entrada en el índice.
- **Link al CSS escrito a mano:** `item.add_item(css)` en `ebooklib` calcula mal la ruta relativa (`EPUB/text/style/...`) sin tirar error; la clase `Chapter` escribe el `<link>` explícito.
- **Publica tanto NCX (EPUB 2) como `nav` (EPUB 3):** asegura índice en todos los lectores.
- **`toc` como lista de items (no tuplas `(text, item, anchor)`):** evita fallos al serializar el NCX.
- **`EpubCss` eliminado en `ebooklib 0.20`:** usa `EpubItem` con `media_type="text/css"`.
- **`pre` con `white-space: pre-wrap`:** evita scroll horizontal ilegible en pantallas chicas y preserva saltos de línea en diagramas y diffs.
- **Salida UTF-8 en Windows:** evita que títulos acentuados salgan como `???` en el reporte de consola.
- **`set_cover(..., create_page=False)`:** evita `lxml.etree.ParserError: Document is empty` en `ebooklib 0.20`.

### 2.2 Enviar al Kindle (`send_to_kindle.py`)

#### Configuración inicial (una sola vez)

```powershell
python C:\Users\amoschini\.agents\skills\markdown-to-epub\scripts\send_to_kindle.py --write-config
```

Esto crea `~/.kindle-send.toml` para editar:

```toml
smtp_host = "smtp.gmail.com"
smtp_port = 587
smtp_user = "tu_correo@gmail.com"      # dirección DESDE la que enviás, no la del Kindle
smtp_password = "app password 16 chars"
kindle_address = "usuario123@kindle.com"
```

- **Nunca uses la contraseña de tu cuenta** ni la pases por línea de comandos (queda en el historial y lista de procesos). Usá un **app password** (en Gmail: _Security → 2-Step Verification → App passwords_).
- Cualquier campo puede sobreescribirse por variable de entorno (`KINDLE_SMTP_PASSWORD`, etc.) para una sola corrida sin editar el archivo.

#### Probar y enviar

```powershell
# 1. Validar todo sin mandar el mail
python C:\Users\amoschini\.agents\skills\markdown-to-epub\scripts\send_to_kindle.py book.epub --dry-run

# 2. Enviar
python C:\Users\amoschini\.agents\skills\markdown-to-epub\scripts\send_to_kindle.py book.epub
```

#### Si falla el envío: diagnosticar credenciales

```powershell
python C:\Users\amoschini\.agents\skills\markdown-to-epub\scripts\check_credential.py
```

Conecta, hace STARTTLS, autentica e imprime la respuesta exacta del servidor paso a paso **sin enviar nada** (permite distinguir un error real de contraseña de un bug de invocación).

#### Límites y errores silenciosos de Amazon

- **Lista de remitentes aprobados:** el `smtp_user` tiene que estar en _Manage Your Content & Devices → Preferences → Personal Document Settings → Approved Personal Document Email List_. Si no está, Amazon **descarta el correo en silencio** (sin rebote ni error; reintenta 60 días y abandona).
- **Dirección `@kindle.com`:** es específica del dispositivo/cuenta, distinta del mail de login.
- **Límite por correo:** **50 MB** (por web son 200 MB) y hasta 25 adjuntos.
- **Integridad del `.epub`:** el script rechaza archivos que no arranquen como un zip válido (Amazon los acepta y falla días después sin explicación).
- **Usa `smtplib` directo (no `calibre-smtp`):** evita el bug de contraseña vacía que dispara `530 Authentication Required` y no expone la clave en argumentos de un subproceso.

---

## 3. Pedírselo directo a un agente

Con los skills instalados en `~/.agents/skills/`, alcanza con decir por ejemplo:

- *"Generame el PDF 2 páginas por hoja de `2026-12-23-analisis-flujos-ia/00-sintesis-flujos-ia.md` y abrilo para revisarlo (en temp)."*
- *"Imprimime `mi-draft.md` en 2 páginas por hoja en A4."*
- *"Convertí `mi-draft.md` a EPUB en español con `--verify`."*
- *"Mandá `mi-draft.epub` al Kindle haciendo primero `--dry-run`."*
