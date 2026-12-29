# Diagramas Mermaid (copia imprimible)

Copia independiente de los 8 diagramas Mermaid versionados en el repositorio
`invoice-reader`, tomada de `main` el 2026-12-10. Cada `.mmd` contiene el bloque tal como está
en el documento de origen, sin el cerco de Markdown.

| Archivo | Título | Origen | Línea |
|---|---|---|---|
| `01-readme-pipeline-end-to-end.mmd` | README — pipeline end to end | `C:/Users/amoschini/projects/invoice-reader/README.md` | 336 |
| `02-design-package-dependencies.mmd` | Design — package dependency graph | `C:/Users/amoschini/projects/invoice-reader/docs/design.md` | 41 |
| `03-design-cli-stage-flow.mmd` | Design — CLI stage flow | `C:/Users/amoschini/projects/invoice-reader/docs/design.md` | 266 |
| `04-design-process-sequence.mmd` | Design — process sequence | `C:/Users/amoschini/projects/invoice-reader/docs/design.md` | 353 |
| `05-design-inspect-extract-evaluate-sequence.mmd` | Design — inspect / extract / evaluate sequence | `C:/Users/amoschini/projects/invoice-reader/docs/design.md` | 430 |
| `06-design-exit-codes.mmd` | Design — exit codes | `C:/Users/amoschini/projects/invoice-reader/docs/design.md` | 595 |
| `07-design-contracts-classes.mmd` | Design — data contract classes | `C:/Users/amoschini/projects/invoice-reader/docs/design.md` | 841 |
| `08-workflow-issue-lifecycle.mmd` | Workflow — issue lifecycle | `C:/Users/amoschini/projects/invoice-reader/docs/workflow.md` | 41 |

Para validar que las copias siguen coincidiendo con el código:

```sh
uv run --locked python -m tools.mermaid
```

Para regenerarlas, volver a extraer cada bloque desde los archivos de origen.

## Juego 2026-12-11 — estado actual @ `5793330`

Segunda generación: arquitectura AWS corregida y comportamiento actual del
sistema tras las refactorizaciones #220/#237/#238/#242/#244–#248. El documento
compañero es `aws-architecture-invoice-reader-2026-12-11.md`.

| Archivo | Qué muestra |
|---|---|
| `aws-architecture-invoice-reader-2026-12-11.mmd` | AWS por capas: colas `inspect`/`submit` separadas, SFN solo para la espera ya paga, DLQ vs cola de revisión |
| `aws-idempotency-sequence-invoice-reader-2026-12-11.mmd` | Secuencia `inspect -> intent -> submit -> persistir job_name -> collect -> evaluate` con aislamiento por documento |
| `aws-job-state-lifecycle-invoice-reader-2026-12-11.mmd` | Ciclo de vida del registro DynamoDB y su equivalencia con artefactos locales |
| `current-local-architecture-invoice-reader-2026-12-11.mmd` | Sistema actual en local: paquetes, puertos y composition roots (sin AWS) |
| `current-batch-run-sequence-invoice-reader-2026-12-11.mmd` | `tools/batch_run.py` real: lock, intent previo al pago, aislamiento, timings reconstruidos |

Las versiones del 2026-12-10 (`aws-*-2026-12-10.mmd`) se conservan como
historia; no usarlas para decidir: mezclaban las colas de inspect/submit y
reencolaban timeouts de collect hacia submit.

El visor abre el juego 2026-12-11 por defecto (paneles iniciales, presets y
teclas A/S). Tras editar un `.mmd` de AWS o de «actual», correr
`python sincronizar-visor.py` en esta carpeta para re-embeberlo; el script no
toca los bloques del repositorio (`01`–`08`), que se regeneran desde
`invoice-reader`.
