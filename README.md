# agent-tools

Personal collection of reusable developer tools, agent skills, and standalone HTML viewers.

## Layout

```text
skills/
  markdown-to-epub/      # Skill instructions calling tools/md2epub/
  markdown-to-print/     # Skill instructions calling tools/md2print/
tools/
  gate.py                # Minimal stdlib-only quality gate
  md2epub/               # Markdown -> EPUB 3 + Send to Kindle CLI
  md2print/              # Markdown -> Typora/GitHub-style A4 PDF (2-up default) & print CLI
  mermaid-check/         # Mermaid diagram validator for Markdown docs (WIP extraction)
viewers/
  diagram-viewer/        # Standalone SVG diagram viewer (+ printable A4 sheet)
  mermaid-viewer/        # Standalone Mermaid diagram viewer (+ .mmd sync script)
docs/
  markdown-export-and-print-guide.md
tests/
  test_gate.py           # Minimal unit tests (stdlib unittest)
```

## Using tools from skills

Generators live under `tools/` so they can be run as normal CLIs, tested independently, and evolved without duplicating code inside skill folders. Each skill points to `../../tools/<tool>/` relative to its own directory.

When you link a skill into your agent's global skills folder using a symlink or junction (recommended), resolve the link target before traversing `../../tools/...` (on Windows, Win32 collapses `..` lexically before following a junction, so `<junction>\..\..\tools\...` fails unless you resolve the target first with `(Get-Item <skill>).Target` or `Path(<skill>).resolve()`):

```powershell
# Example on Windows (run as admin or with Developer Mode enabled)
New-Item -ItemType Junction -Path "$env:USERPROFILE\.agents\skills\markdown-to-epub" -Target "$PWD\skills\markdown-to-epub"
New-Item -ItemType Junction -Path "$env:USERPROFILE\.agents\skills\markdown-to-print" -Target "$PWD\skills\markdown-to-print"
```

If you copy a skill folder instead of linking it, set `AGENT_TOOLS_ROOT` to the path of this repository.

## Quality gate

The repository starts with a minimal, zero-dependency Python gate (`tools/gate.py`):

```sh
python -m tools.gate check
```

Current steps:
1. `syntax` — compiles every `.py` file in memory (no syntax errors).
2. `viewer_js` — checks inline JavaScript `<script>` blocks in HTML files with `node --check`.
3. `tests` — runs `unittest` discovery under `tests/`.
4. `skills` — verifies `SKILL.md` frontmatter and relative `../../tools/` references.
5. `secrets` — scans repository text files for accidental credentials.

Planned improvements are tracked in [ROADMAP.md](ROADMAP.md).

## License

MIT — see [LICENSE](LICENSE).
