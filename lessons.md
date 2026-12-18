# Lessons from real wrapping sweeps

Hard-won, in the order they bit. Read before running a re-flow sweep so
the same mistakes aren't re-learned.

## The invariant is the safety net — run it always

Whitespace-normalized content (comment-prefix tokens stripped first for
comment files) must be byte-equal before/after every stage. It proves zero
words were lost or altered — only where line breaks fall. It caught a real
bug: a join-closer implementation that dropped the em-dashes it was merging.
Never skip it, even for "obviously safe" mechanical edits.

## Seams: conformant only at a true sentence/clause boundary

A line break is legitimate only where the line before ends at a real
sentence/clause boundary. Ending punctuation alone proves nothing —
residue scans that "credit" any line ending in `—`, `:`, or a closing quote
as a sense break will MASK real width-wraps that happened to land on that
punctuation. Scan by mid-sentence continuation, not by trailing punctuation.

## Never leave a dash leading a line

The first pass moved dangling em-dashes to the start of the next line
(`— gloss`), which reads as a malformed list marker. The maintainer's
corrected forms:
- a dash introducing a prose gloss → JOIN it back onto its clause, KEEPING
  the dash (`"store — it holds"`);
- a dash introducing a real enumeration → make a genuine bullet list;
- a weak connector like `applies — the mandate` → join and DROP the dash.

## Zig/Go `///` doc comments need their own marker

A `//`-only regex mangles joined `///` doc comments into `// / text`
(invariant-neutral but stylistically wrong). Parse the full slash-run
(`//+`), treat `//`/`///` as distinct markers, and emit the run verbatim at
`////`+ (banners).

## Rust/Zig `//!` inner doc comments are NOT all slashes (bit aural-keyboard 2026-09-09)

`//+` matches only slashes, so `//! text` parsed as marker `//` + text `! text`.
Every `!` in a module header then floated into the joined segment and the model
scattered them mid-sentence (invariant-neutral — the norm kept the `!`s as
"content"). Fix: `SLASH_COMMENT = re.compile(r"^(\s*)(//!|//+)( ?)(.*)$")` —
`//!` FIRST in the alternation; bare `//!` lines still hit the separator path
(group(4) empty). Also note the invariant will NOT catch marker-mangling of
this kind — scan for stray `! `/`> ` mid-line after any marker change.

## Markdown blockquotes are structural — never join them (bit aural-keyboard 2026-09-09)

`md_structural` had no `^ {0,3}>` check, so a 5-line blockquote paragraph was
joined with its `> ` markers embedded mid-text ("so the > foundational
decisions"), and the invariant happily passed. Add QUOTE to md_structural so
blockquotes pass through verbatim; re-break them by hand at sentence
boundaries (remember the norm check must strip the `> ` markers when
comparing blockquote edits).

## Wrap-signature gap: the >100-char escape hatch needs a hand pass

`wrap_sig` skips any block containing an authored >100-char line (the
"authored long line" exemption). README.md had a 9-line paragraph with one
~103-char line, so the whole paragraph dodged the join. The residue scan
finds these; fix by hand (join + re-break at sentence boundaries). Same for
paragraphs split by `<URL>` autolink lines (HTML-structural false positive)
— e.g. a status line broken mid "Windows 10 →\nmacOS → Linux".

## Re-broken list items must keep their continuation indent (bit aural-keyboard CI 2026-09-09)

In slash mode (Rust doc comments), `assemble` re-brokes a joined list item
into multiple lines using `rest_prefix = indent + marker + " "` — it drops
the original 2-space list-continuation indent that lived in group(4).
rustdoc then parses the continuation lines as lazy paragraphs and
`cargo clippy --all-targets -- -D warnings` fails with
`doc_lazy_continuation` (CI red on all platforms; local `cargo build` stays
green, so this is only caught by clippy). Fix: re-indent the continuation
lines to `//!   `. The whitespace-invariant cannot catch it (indentation is
invisible to the norm) — always run clippy when a re-flow touches Rust doc
comments, and treat doc-list re-breaks as suspect. The general script fix
(preserve entries' leading group(4) spaces as continuation indent) is still
to do.

## Watch the join signature's edges

- `wrap_sig` (multi-line AND 50 ≤ longest raw line ≤ 100) skips blocks that
  contain one authored >100-char line — those stay wrapped. A strict
  mid-sentence residue scan finds them; fix manually or via a targeted model
  pass.
- Deeply indented comments can exceed the 100 cap on indent alone (a 48-space
  indent + a 60-char sentence = 108 raw). Measure raw length including
  indent, or raise the cap for indented comment files.
- A `+ `-prefixed continuation line (math, not a list) dodges `[-*+]` list
  detection and hides a seam from block collection.

## Hash comment banners and help headings are structural (bit skills/menu.ps1 2026-12-18)

`process_hash` treated every adjacent `#` line as one paragraph, so it joined `# ---...---` banner separators with the function summary and joined `.PARAMETER` help headings with their descriptions. Treat punctuation-only separators, PowerShell dot-keyword help headings (`.PARAMETER`, `.SYNOPSIS`, ...), comment directives (`#!`, `#Requires`, `#region`, `#endregion`, `yaml-language-server:`), label headings (`Usage:`, `Examples:`, `Options:`, `Commands:`, `Modes:`, `Arguments:`, `Exit codes:`, `Notes:`), bare URL lines, and indented comment lines as standalone structural lines that break the paragraph run. Limit help headings to the PowerShell help keywords so prose such as `# .app duplication` and `# .NET call` stays prose. Keep indented comment lines structural so usage commands and aligned legends stay verbatim instead of collapsing into one line.

## Model invocation gotchas

- The default `pi` call is `pi --provider deepseek --model deepseek-flash --no-tools --no-session --no-context-files --thinking off -p @<file>`. Pass the prompt via `@file` so long batches do not hit argv limits. `--no-session` keeps the run ephemeral.
- `opencode` has no ephemeral flag. Use `opencode run --standalone --format json --archived --model=opencode/deepseek-v4.1-flash-free` with the prompt on stdin. Parse `sessionID` from the JSON events and delete every session with `opencode session delete --standalone <id>`; delete in a `finally` block so failures do not leave sessions behind.
- `freehand` has no no-session flag. Set a temporary `FREEHAND_HOME` per call, copy `config.json` and `models.json`, link `auth.json`, and remove the directory after the run. Use `freehand --effort low -p -` with the prompt on stdin. Pin transport with `--provider openai-chat --api-base <endpoint> --model <served id>` when needed, and use `--api-key-env` for the key variable name, never a literal key.
- `fm` is Apple's one-shot Foundation Models CLI (`fm respond --no-stream --greedy`). Read the prompt from stdin and never pass `--save-transcript`; then no session is stored. `ai-export` used `fm respond --no-stream --greedy` briefly for title generation before replacing it with Desert Ant Title.
- Batch small (~10 segments). Long batches truncated responses; a parallel run against ollama cloud throttled (a `'choices'` KeyError = non-200 response). Re-request only the segments that failed validation, then let the rest fall back to single-line (still conformant).
- `think:false` via ollama's `/api/chat` backfired — the model narrated its reasoning into the content and responses got slower/dirtier. Prefer the plain `/v1/chat/completions` path (or `pi` above) over `think` toggles.

## Preserve structure verbatim

Markdown: fenced code (including indented/nested), tables, ATX headings,
HTML blocks, thematic breaks, link defs, and list item-per-line structure.
Never unwrap inside them.
