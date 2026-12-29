# agent-tools

Personal collection of reusable developer tools, agent skills, and standalone HTML viewers.

## Layout

```text
skills/
  markdown-to-epub/      # Skill instructions calling tools/md2epub/
  markdown-to-print/     # Skill instructions calling tools/md2print/
tools/
  checks.py              # Repo-specific stdlib-only gate checks
  gate.py                # Stdlib-only quality gate orchestrator
  md2epub/               # Markdown -> EPUB 3 + Send to Kindle CLI
  md2print/              # Markdown -> Typora/GitHub-style A4 PDF (2-up default) & print CLI
  mermaid-check/         # Standalone Mermaid diagram validator for Markdown docs
viewers/
  diagram-viewer/        # Standalone SVG diagram viewer (+ printable A4 sheet)
  mermaid-viewer/        # Standalone Mermaid diagram viewer
docs/
  markdown-export-and-print-guide.md
tests/
  test_gate.py           # Gate and check tests
  test_md2print.py       # md2print config and command tests
  test_mermaid.py        # Shared Mermaid resolver tests
  test_mermaid_check.py  # Decoupled mermaid-check tests
  test_send_to_kindle.py # send_to_kindle transport tests
```

## Using tools from skills

Generators live under `tools/` so they can be run as normal CLIs, tested independently, and evolved
without duplicating code inside skill folders. Each skill points to `../../tools/<tool>/` relative
to its own directory.

When you link a skill into your agent's global skills folder using a symlink or junction
(recommended), resolve the link target before traversing `../../tools/...` (on Windows, Win32
collapses `..` lexically before following a junction, so `<junction>\..\..\tools\...` fails unless
you resolve the target first with `(Get-Item <skill>).Target` or `Path(<skill>).resolve()`):

```powershell
# Example on Windows (run as admin or with Developer Mode enabled)
New-Item -ItemType Junction -Path "$env:USERPROFILE\.agents\skills\markdown-to-epub" -Target "$PWD\skills\markdown-to-epub"
New-Item -ItemType Junction -Path "$env:USERPROFILE\.agents\skills\markdown-to-print" -Target "$PWD\skills\markdown-to-print"
```

If you copy a skill folder instead of linking it, set `AGENT_TOOLS_ROOT` to the path of this
repository.

## Quality gate

Install tooling and run the full quality gate (`tools/gate.py` and `tools/checks.py` themselves use
the Python standard library only):

```sh
uv run --locked python -m tools.gate setup
uv run --locked python -m tools.gate check
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full list of checks (`lock`, `eol`, `hooks`,
`hygiene`, `skills`, `secrets`, `viewer_js`, `fmt`, `lint`, `types`, `prettier`, `markdownlint`,
`editorconfig`, `cspell`, `test`) as well as `fix` and `verify`.

Planned improvements are tracked in [ROADMAP.md](ROADMAP.md).

## License

MIT — see [LICENSE](LICENSE).
