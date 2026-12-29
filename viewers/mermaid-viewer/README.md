# Mermaid Viewer

Self-contained HTML viewer (`mermaid-viewer.html`) for previewing, searching, editing, and comparing
Mermaid diagrams with zero backend server.

## Usage

Open [mermaid-viewer.html](mermaid-viewer.html) directly in a modern browser (double-click or
`file://` URL). It ships with three small sample diagrams (a flowchart, a sequence diagram, and a
state diagram) so it works immediately.

Features:

- Zoom and pan (`Ctrl+Wheel` zooms at the cursor, or toggle `Wheel: Zoom`), Fit, Width, and 100%
  presets
- Side-by-side Compare mode with optional synchronized zoom and scrolling
- In-diagram text search (`/`, `Enter` / `Shift+Enter`)
- Live source editor drawer with copy, reset, and `.mmd` download
- Light and dark themes (`D`)
- Drag-and-drop or file picker for local `.mmd`, `.txt`, `.md`, and `.markdown` files
- Automatic extraction of fenced ` ```mermaid ` / `~~~mermaid` blocks from Markdown files (uses the
  nearest preceding heading as title, records `file:line`, groups diagrams by source file, and
  ignores nested or empty fences)
- Prev / Next navigation buttons and `ArrowLeft`/`ArrowRight` or `[`/`]` shortcuts
- Clean SVG export, 2x PNG export, and printing

> **Note on PNG export:** Some browsers treat Mermaid HTML labels (`<foreignObject>`) as
> cross-origin when rasterizing an SVG onto a `<canvas>`. If PNG export reports a canvas-tainting
> error, use **Export SVG** or switch Mermaid to SVG text labels
> (`flowchart: { htmlLabels: false }`).

## Mermaid runtime (offline-first)

`mermaid-viewer.html` loads the pinned Mermaid bundle (`12.4.1`, matching `package.json`) with
local-first fallback:

1. `../../node_modules/mermaid/dist/mermaid.min.js` (used offline when installed from the repository
   root)
2. `https://cdn.jsdelivr.net/npm/mermaid@12.4.1/dist/mermaid.min.js`
3. `https://unpkg.com/mermaid@12.4.1/dist/mermaid.min.js`

To enable offline loading from this repository, run from the repo root:

```sh
npm ci
```

Standalone copies of `mermaid-viewer.html` (or copies served on static hosts such as GitHub Pages)
automatically fall back to the pinned CDN URLs. If all sources fail, the viewer displays an offline
card so you can still inspect and copy diagram source code.

## Keyboard shortcuts

| Key                    | Action                                  |
| ---------------------- | --------------------------------------- |
| `1` – `9`              | Jump to diagram by position in the list |
| `←` / `→` or `[` / `]` | Previous / next diagram                 |
| `F` / `W` / `0`        | Fit all / Fit width / 100%              |
| `+` / `-`              | Zoom in / out                           |
| `/`                    | Search inside the active diagram        |
| `C`                    | Toggle side-by-side Compare mode        |
| `N`                    | Toggle Info / Source drawer             |
| `B`                    | Toggle left sidebar                     |
| `D`                    | Toggle light / dark theme               |
| `?`                    | Open keyboard shortcuts help            |
