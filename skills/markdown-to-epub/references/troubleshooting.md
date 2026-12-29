<!-- cspell:ignore sobre esta traduccin Prefacio Prefácio Préface pssword pudo -->

# Troubleshooting: the book opens but looks wrong

Ordered by how often each one is hit. Every failure here is silent: the build reported success.

## The book is unstyled — plain black on white, no margins, no tables

The chapter does not resolve the stylesheet. Almost always this is ebooklib's path computation: a
stylesheet at `EPUB/style/default.css` attached to a chapter at `EPUB/text/01-x.xhtml` gets
announced as `EPUB/text/style/default.css`, which is not in the package. The reader falls back to
its defaults and says nothing.

Check:

```sh
python -c "
import zipfile
z = zipfile.ZipFile('book.epub')
for n in sorted(z.namelist()):
    if '/text/' in n:
        print(n, b'style/default.css' in z.read(n))
"
```

The fix is the `Chapter` class in `<skill>/../../tools/md2epub/md2epub.py`, which writes the
`<link>` itself with the path the manifest publishes. Do not "fix" it by moving the stylesheet into
`text/` — that trades the bug for a book whose CSS sits among its chapters.

Calibre announces this while converting, which is the only reason anyone ever finds it:

```sh
ebook-convert book.epub /tmp/probe.txt 2>&1 | grep -i stylesheet
```

## The table of contents is empty, or has one entry

Two causes.

**One file with anchors inside it.** A toc entry is a document. If the book is a single XHTML with
`<a href="#section">` anchors, readers that do not implement intra-document anchors show one entry.
Fix: one file per section, which is what `split_chapters` does.

**A toc of tuples.** `book.toc = ((text, item, anchor),)` builds the nav document and then fails
when the NCX is written. Fix: `book.toc = tuple(items)`.

**Only one of the two navigation documents.** Check that the package contains both `nav.xhtml` and
`toc.ncx`. A reader that honours only EPUB 2 ignores the nav document, and a reader that honours
only EPUB 3 may ignore the NCX; publishing both costs a few hundred bytes and covers every reader.

## An ASCII diagram is scrambled, or the output of a command is unreadable

The fences were not rendered as `<pre>`. Check what the renderer did with the file:

```sh
python -c "
import zipfile
z = zipfile.ZipFile('book.epub')
print(sum(z.read(n).count(b'<pre>') for n in z.namelist() if '/text/' in n))
"
```

If it is zero, the Markdown renderer did not treat the fence as a code block. Two usual causes: the
`extra` extension is not enabled (it is what brings fenced code and tables), or the document indents
the fence by four spaces, which Markdown reads as an indented code block inside a list item. Also
check the stylesheet did not undo it — `white-space: pre` on a `pre` whose text is unwrapped still
loses the wrapping of long lines but keeps the line breaks, whereas `white-space: normal` loses
both.

## Tables come out as paragraphs of pipes

The `extra` and `tables` extensions are not enabled. `extra` is what brings tables at all.

## Non-ASCII filenames break something

The script folds filenames and navigation labels to ASCII by design (`fold()`), which is why the
Spanish spec's chapters are `01-sobre-esta-traduccin.xhtml`. If you disabled it, the file is still a
valid epub — it is zip tools, filesystem encodings, and some readers that trip over it. If a
non-ASCII name is unavoidable, set `FOLD_FILENAMES = False` and check the result with `--deep`.

## `--cover` fails to build, with `Document is empty`

`lxml.etree.ParserError: Document is empty` from `set_cover` means the cover page was created with
`create_page=True`. ebooklib 0.20's `EpubCoverHtml` fills its content in when it is written, and the
navigation builder parses every document's body before that, gets `""`, and dies. The book is never
written, so no amount of reading the output helps.

Fix: `book.set_cover(path, content, create_page=False)`. You lose the XHTML page that displays the
image and keep the image, the manifest entry, the `properties="cover-image"` attribute and the
`<meta name="cover">` line — which is what a reader's library and a book store actually read.

## `--cover` fails with `set_cover() missing 1 required positional argument: 'content'`

The signature in ebooklib 0.20 is `set_cover(file_name, content, create_page=True)`. It takes the
**bytes**, not just a path. Publishing the image by hand with `EpubCover` instead is possible but
loses the `<meta name="cover">` line, and without that line some readers show no thumbnail at all.

## The cover image does not show

There are three independent ways a reader finds a cover, and they can each be missing alone: the
image being in the package, the manifest naming it, and the item carrying
`properties="cover-image"`. `--verify` checks all three, so start with its output.

If all three are present and a reader still shows nothing, the reader is one that needs the XHTML
cover page that `create_page=False` omits. That is the trade-off the script makes deliberately;
publishing the page by hand means adding it to the spine before `write_epub`.

## `--deep` says Calibre is missing

That is the whole report — `--deep` needs `ebook-convert` on the PATH and refuses to guess. Install
Calibre, or run `--verify` alone, which needs nothing beyond the two Python packages. `--verify` is
the check that matters; `--deep` is a second opinion.

## The chapter before the first section is called "Prefacio" in an English book

An older build, or a copy of the script someone edited. The preface title now follows `--lang`
(`Prefacio`, `Preface`, `Prefácio`, `Préface`, …) with `Preface` as the fallback for an unlisted
language. If you copied the script, copy it again — and check that copy, because a local copy
usually does not have the ebooklib fixes below.

## The config file has values the script does not know

A typo in a key name: `smtp_pssword` instead of `smtp_password`. The script names the key it does
not recognize rather than ignoring it, because the alternative is a report that says a field is
missing from a file where it plainly is.

The same shape of failure is a missing field, which is reported as the environment variable it maps
to — `KINDLE_SMTP_PASSWORD` — even when the real answer is that the file lacks it. That is
deliberate: the variable name is what the error message tells you to set, whichever source you use.

## The config file cannot be read

`no se pudo leer: ...` is TOML's own parse error with a line and column. The usual cause is a string
left unclosed. The file has to be TOML, not INI: `key = "value"` with quotes, and no `:` instead of
`=`.

## The send succeeded, but the book never arrived

This is the common failure and it produces no error at all. Amazon **discards** mail from an address
that is not on the _Approved Personal Document Email List_, without bouncing it.

1. Open _Manage Your Content & Devices → Preferences → Personal Document Settings_.
2. Check _Approved Personal Document Email List_ contains **the address the mail came from** — the
   one in `KINDLE_SMTP_USER`, not the Kindle address.
3. Check the Kindle address itself is right: it is in the same page, and it ends in `@kindle.com`.

Amazon retries delivery for 60 days, so a book sent before the address was approved may turn up days
later without being sent again. Nothing needs resending; the fix is the approval.

Other causes, in order: the device is offline (books wait for it), or the password was not an app
password and the send failed with exit code 1 — check what `send_to_kindle.py` printed.

## A send fails and the error does not say what is wrong

Run `<skill>/../../tools/md2epub/check_credential.py`. It separates the two questions a library's
error message merges: is the credential wrong, or is the program wrong? It prints each step —
connection, STARTTLS, authentication — with the server's own text, and sends nothing.

This is worth doing before reading the code. A `530` says the credential was rejected, and it is
true, but it does not say _by whom_: an SMTP client that never passes the password along rejects it
exactly like a wrong one does, and the two failures are indistinguishable from the error text alone.

## "530 Authentication Required" (Google)

The server answered and refused the credential, so the host and the port are fine — the password is
not. In order of likelihood:

1. **`smtp_password` is the account password, not an app password.** Google does not let an SMTP
   client use the real password at all. Generate one at _Google Account → Security → 2-Step
   Verification → App passwords_, name it, and use the 16-character code it shows. The spaces in the
   code are for reading; the password is the code with the spaces removed.
2. **`smtp_user` is not the account that generated the app password.** An app password belongs to
   one account, and the user has to be that same account. A password generated for `a@gmail.com`
   sent as `b@gmail.com` is rejected exactly like a wrong password.
3. **The account has no 2-Step Verification**, in which case Google offers no app passwords and
   there is nothing to generate. Enable 2FA first.

The same `530`/`535` code covers all three, which is why the script names them in that order rather
than picking one.

## The send fails with `socket.gaierror` or a connection error

`smtp_host` does not resolve, or nothing is listening on that port. Gmail is `smtp.gmail.com` on
**587** with STARTTLS. Port 465 is implicit SSL and a different setting; passing 587 to a server
that wants 465 is the second most common misconfiguration after the password.

## It says a setting still has the example value

`--write-config` writes placeholder values so the file is readable before it is filled in. If you
run the first send without editing, the report would otherwise look like a success and quietly mail
a book to `tu@gmail.com`. Those three values are refused by name until they are real.

## Is the password safe in the file?

As safe as a file can be, and no more. The alternative — the environment — protects against the file
being read but not against the password sitting in shell history or a terminal scrollback, which is
where most of it ends up in practice.

What the script does about it: creates the file with owner-only permissions where the platform has
such a bit (POSIX), warns when it can see that others could read it, and never puts a credential on
the command line. What it deliberately does **not** do: rewrite your file's permissions on its own.
On Windows the permission is an ACL rather than a mode bit, and a book converter changing access
control on a file is not a change to make silently.

If you would rather not have it on disk, override one value per run and leave it out of the file:

```sh
KINDLE_SMTP_PASSWORD=... python send_to_kindle.py book.epub
```

## The Kindle gets the book but Amazon converted it badly

Send to Kindle runs its own conversion on whatever you send. It is not a lossless pipeline for CSS:
a stylesheet that depends on a feature the conversion drops comes out looking plain. This is a
property of the service, not of the book — the epub itself is fine, and it will render correctly in
any other reader. If the styling matters, send the file from the Send to Kindle **web** page, which
uploads rather than mails, or check it in Kindle Previewer first.

## A heading is missing from the contents

Sections split at `##` by default. A document whose sections are `###` gets one chapter containing
all of them. Either lower the document's headings, or change `heading_level=2` at the `build` call
to `3`.

## Windows prints the report as `????`

The console code page is not UTF-8. The script reconfigures stdout to UTF-8 at startup, so this only
happens when stdout is redirected somewhere that refuses the change; pipe to a file and read it in
an editor instead. The book itself is unaffected — non-ASCII in the _content_ is never touched.
