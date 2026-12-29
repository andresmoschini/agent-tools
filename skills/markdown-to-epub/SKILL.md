---
name: markdown-to-epub
description:
  Build an EPUB 3 book from Markdown — specifications, design notes, documentation, reports, or any
  prose-heavy .md file a person wants to read on a Kindle, phone, or tablet — and mail it to a
  Kindle through Amazon's Send to Kindle service. Use this whenever someone mentions epub, e-book,
  ebook, "libro electrónico", converting or publishing a Markdown document for a reader device, asks
  for a document to be made readable on a device that is not a laptop, or wants to send something to
  their Kindle by script rather than attaching it to an email by hand — even if they don't say the
  word "epub". Also use it when a previous epub attempt produced a book that opened but looked
  unstyled, lost its table of contents, reflowed an ASCII diagram, or lost its code blocks; and when
  a book was sent to a Kindle and never arrived.
---

<!-- cspell:ignore libro electrónico Prefacio -->

# Markdown to EPUB

Build a real book from a Markdown file: working navigation, a stylesheet that survives, and code
blocks and terminal drawings that keep their line breaks.

## Run the script

The conversion is done by a script rather than by prose, because the epub format is a zip of XML
files that have opinions about how they refer to each other, and the Python library that writes it
has opinions too. Five of the seven things that go wrong are **silent** — the script reports
success, the zip is valid, and a reader shows the content unstyled or with an empty contents list.
Writing them down once means nobody learns them by losing an afternoon.

```sh
python <skill>/../../tools/md2epub/md2kindle.py NOTES.md --dry-run        # build + verify + preview send (temp)
python <skill>/../../tools/md2epub/md2kindle.py NOTES.md                  # build + verify + send in one step
python <skill>/../../tools/md2epub/md2epub.py NOTES.md                    # -> NOTES.epub
python <skill>/../../tools/md2epub/md2epub.py doc.md out.epub \
    --lang es --author "Name" --title "Title" --cover cover.png \
    --verify --deep
```

When the skill is symlinked/junctioned from `agent-tools/skills/markdown-to-epub/`, resolve
`<skill>` to its real target first (on Windows, `..` collapses lexically before following a
junction, so resolve `(Get-Item <skill>).Target` / `realpath <skill>` before appending
`/../../tools/md2epub/`). If copied elsewhere, set `AGENT_TOOLS_ROOT` to your `agent-tools` clone
and run `$AGENT_TOOLS_ROOT/tools/md2epub/...`.

`md2kindle.py` wraps both `md2epub.py --verify` and `send_to_kindle.py` in one command: it
auto-detects `--lang es|en`, builds into `%TEMP%\md2kindle\` (pass `--keep` to save beside the `.md`
or `--out` for an explicit path), aborts if verification fails, and forwards `--dry-run`, `--to`,
`--subject`, `--title`, `--author`, `--cover`, `--deep`, and `--config`.

| Flag               | What it does                                                                                                                                                                                                      |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--lang`           | `es`, `en`, `pt`… Sets the package language, so a reader picks the right hyphenation and font. Guess it from the text, not from habit.                                                                            |
| `--title`          | Defaults to the document's first `#`. Pass it when the H1 is a filename-ish slug or the book needs a different name than its sections.                                                                            |
| `--author`         | Goes into the metadata. Books with no author show up as anonymous in every reader.                                                                                                                                |
| `--cover`          | A `.png` or `.jpg`. Published as the package's declared cover image (`create_page=False`; readers generate thumbnails from it without an extra XHTML cover page).                                                 |
| `--description`    | What a book store shows under the title.                                                                                                                                                                          |
| `--verify`         | Opens the book and reports what is wrong. Use it whenever you care whether the output is readable.                                                                                                                |
| `--deep`           | Renders through Calibre as well — a second, independent implementation, which is the only way to catch something only the script believes about the format. Needs `ebook-convert` on the PATH.                    |
| `--no-mermaid`     | Keeps ` ```mermaid ` fences as raw code instead of rendering them offline to high-resolution grayscale PNG images (`images/mermaid-XX.png`) via headless Chrome + local `mermaid.min.js` + PyMuPDF.               |
| `--mermaid-max-px` | Maximum long-edge resolution in pixels for rendered Mermaid PNGs (default: `4000`). Raise it (e.g. `6000`) for very wide diagrams when zooming on high-DPI screens, keeping an eye on Amazon's 50 MB email limit. |

**Always pass `--verify`.** It costs under a second and it is the difference between a book and a
file. The checks are for exactly the failures that a successful build does not reveal: a stylesheet
whose path does not exist, a chapter missing from the navigation, code fences that turned into
prose, a cover nobody can find.

**`--verify` reports a fault that `--deep` cannot.** Calibre announces a broken stylesheet while
converting, so `--deep` catches that one; but Calibre says nothing about a manifest that does not
name a chapter, which leaves a reader with a contents list missing an entry and no error anywhere.
The two overlap on purpose — use both when a book is going somewhere.

## Choose where the chapters split

By default a chapter begins at each `##`. That is right for most documents: `##` is the first level
below the document's own title, so the contents lists the sections and not the title.

For a document that nests deeper — a specification whose sections are marked `###`, say — pass a
different level by editing `split_chapters(..., heading_level=...)` at the bottom of the build call,
or by asking for a level-3 split to be the default if that is what this team writes. A document with
**no** section headings becomes a single chapter named _Prefacio_, which is correct rather than an
error, and `--verify` stays quiet about it.

## What the script handles, and why it is written that way

Each of these is a thing that goes wrong silently. They are here so you do not rediscover them.

**One file per section, not one file with anchors.** A reader's table of contents is a list of
_documents_. Anchors inside one document are a navigation feature readers implement unevenly, and
the ones that do not show a reader a single entry for the whole book. Splitting at the heading makes
every entry a real file, so the contents works everywhere.

**The stylesheet link is written by hand.** Attaching a stylesheet with `item.add_item(css)` makes
ebooklib compute its path _relative to the item's own folder_, so a stylesheet at
`EPUB/style/default.css` attached to a chapter in `EPUB/text/` is announced as
`EPUB/text/style/default.css` — a file that does not exist. Nothing raises; the book just loses its
typography. The `Chapter` class writes the `<link>` itself, with the path the manifest publishes.

**Both an NCX and a nav document.** `EpubNav` is the EPUB 3 form and a reader that honours only EPUB
2 ignores it. The NCX is the EPUB 2 form and every reader still reads it. Publishing one leaves a
real class of device with no contents at all.

**The toc is a list of items, not `(text, item, anchor)` tuples.** A tuple builds the nav document
fine and fails only when the NCX is written, where `item.title` is read off a tuple and handed to
lxml as a builtin where it wants text.

**`EpubCss` is gone in ebooklib 0.20.** The stylesheet is a plain `EpubItem` with
`media_type="text/css"`, which is what `EpubCss` was anyway.

**`pre` wraps rather than scrolls**, with `white-space: pre-wrap`. A reader on a phone has no
horizontal scroll worth having, and a terminal drawing or a diff is unreadable once it is reflowed.
This is the reason the stylesheet exists at all rather than leaving the reader's defaults.

**The report is UTF-8 on Windows.** The console's default code page is not UTF-8, so an accented
heading would print as a row of question marks. The book is correct either way; only the report was
affected.

**`--cover` uses `set_cover(..., create_page=False)`.** With `create_page=True`, ebooklib 0.20 adds
a cover page whose content is only filled in when it is written, and the navigation builder reads
every document's body first — so it gets an empty string and the whole build dies with
`lxml.etree.ParserError: Document is empty`. Measured: `create_page=True` fails, `create_page=False`
builds. What is given up is the XHTML page that displays the image; readers build their own
thumbnail from the declared cover image without it.

**The opening chapter is titled in the book's language.** `Prefacio` in a Spanish book, `Preface` in
an English one, from a small table keyed on `--lang`. A hardcoded Spanish word showing up in an
English reader's contents list is the one bug here a user sees on the page rather than in a log.

## Send it to a Kindle

`../../tools/md2epub/send_to_kindle.py` attaches the book and mails it to the account's Send to
Kindle address, which is what a person does by hand when they use _Send to Kindle_ today. Amazon
converts it and it lands in the library on every linked device.

```sh
python <skill>/../../tools/md2epub/send_to_kindle.py --write-config      # once, then edit the file
python <skill>/../../tools/md2epub/send_to_kindle.py book.epub --dry-run
python <skill>/../../tools/md2epub/send_to_kindle.py book.epub
```

Settings come from `~/.kindle-send.toml`, created once with `--write-config` and then edited:

```toml
smtp_host = "smtp.gmail.com"
smtp_port = 587
smtp_user = "you@gmail.com"          # the address you send FROM, not your Kindle
smtp_password = "the 16-char app password"
kindle_address = "12345678901@kindle.com"
```

Every value can be overridden by an environment variable of the same name (`KINDLE_SMTP_PASSWORD`,
etc.), which is how you keep the password out of the file for one run without editing it. Never put
a credential on the command line: an argument shows up in every process list on the machine and
lands in shell history.

`KINDLE_SMTP_PASSWORD` must be an **app password**, not the account password: no mainstream provider
lets an SMTP client use the account password, and Gmail's is a 16-character code from _Security →
2-Step Verification → App passwords_.

**When a send fails, `check_credential.py` tells you which of the two things is wrong.** A `530`
from Gmail reads like a password problem, and _is_ one most of the time — but it was also, once,
this script sending an empty password because it handed the credential to a subprocess that looked
for it in a different place. One answer cannot distinguish those:

```sh
python <skill>/../../tools/md2epub/check_credential.py
```

It connects, upgrades to TLS, authenticates and prints the server's own text for each step, so "the
credential is wrong" and "the script is wrong" become two different readings of one command. It
sends nothing. Run it whenever the error does not obviously name the cause.

**Run `--dry-run` first.** It checks everything that would make Amazon refuse the mail and sends
nothing. The two things it cannot check are the ones that bite hardest:

- **The sending address must be on Amazon's _Approved Personal Document Email List_** (in _Manage
  Your Content & Devices → Preferences → Personal Document Settings_). An address that is not on it
  is **silently discarded** — no bounce, no error, the book just never arrives, and Amazon retries
  for 60 days before giving up. This is the first thing to check when a send "worked" and nothing
  showed up.
- **The address ends in `@kindle.com`** and is per-account. It is not the account's login email.

The limits are Amazon's, and the script enforces the ones that matter: **50 MB by email** (the web
upload allows 200 MB, the mail door does not), 25 attachments, EPUB is a supported format. It also
rejects an `.epub` that does not start as a zip, because Amazon accepts such a mail and fails to
convert it days later with no reason given.

It sends with `smtplib` rather than by shelling out to Calibre's `calibre-smtp`, and that is a
correction rather than a preference. `calibre-smtp` reads its password from `--password` on the
command line, so handing the credential over any other way means sending an empty one and getting
`530 Authentication Required` back — a correct-looking error for a bug in the caller. Measured
2026-10-06: the same credential rejected by `calibre-smtp` and accepted by `smtplib.login` in the
same second. `smtplib` does STARTTLS and certificate verification on its own, and with no child
process the password exists only as a value on this process's stack.

## Requirements

`ebooklib` and `markdown`:

```sh
pip install ebooklib markdown          # Windows may need: pip install --user ebooklib markdown
```

Calibre is optional, and only `--deep` needs it. Building an EPUB needs `ebooklib` and `markdown`
(plus headless Chrome/Edge and `PyMuPDF` when rendering Mermaid blocks), while sending via
`send_to_kindle.py` uses only the Python standard library.

If a machine has neither, the alternative is Calibre alone: `ebook-convert NOTES.md book.epub`. It
works and it is worse — the Markdown comes from Calibre's converter rather than from a library whose
fences and tables you can reason about, and there is no verification step afterwards to tell you the
book opened.

## Dependencies

**Why this script exists rather than a prompt:** a prompt produces a different book every time, and
the four silent failures above are exactly the ones a person cannot see in the output. They show up
on a reader, days later, as "the book looks wrong" with nothing to go on. If you are tempted to
build an epub by hand because the script does not fit the document, that is usually the right call
for a _one-off_ — but copy the `Chapter` class and the toc shape out of the script when you do,
because those two are the bugs, not the styling.
