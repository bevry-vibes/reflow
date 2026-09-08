# reflow-lines

Retroactive re-flow tooling for the bevry-vibes [wrapping rule](https://github.com/bevry-vibes/skills/blob/main/conventions.md): unwraps width-driven wrapping in authored prose and re-breaks it at sentence and clause boundaries, so a document reads one thought per line no matter what column it was wrapped at.

## how it works

Three stages, run per repo:

1. **extract** — `python3 reflow.py extract <repo_dir> [files…]`
   Joins width-wrapped blocks into single-line segments, writing a staging dir (`.temp-reflow/`) plus `manifest.json`.
   Markdown mode for `.md`; line-comment modes for `.zig`/`.rs` (`//`, `///`, `//!`), `.py`/`.ps1`/`.yml` (`#`), and `/** */` for `.ts`.
   Fences, tables, lists, headings, blockquotes, and HTML blocks pass through untouched.

2. **re-break** — `python3 rebreak.py <repo_dir>`
   Sends segments over ~180 chars to a model in numbered `<<<SEG id>>>`/`<<<END id>>>` batches, with "output between markers, nothing else" instructions, and validates every reply against the invariant. Failed segments fall back to their single-line form (still conformant). Edit the `PI` list at the top of `rebreak.py` for your provider/model.

3. **assemble** — `python3 reflow.py assemble <repo_dir> [--write]`
   Writes the re-broken segments back into the files, re-checking the invariant per file. Without `--write` it is a dry run.

## the invariant

Whitespace-normalized content (comment-marker tokens stripped first for comment files) must be byte-equal before and after every stage. It proves no words were lost or altered — only where the breaks fall. Any mismatch aborts the file. Never skip it.

## the rule

Never hard-wrap prose to a fixed column; break lines only for meaning — the full rule and its rationale live in the upstream [wrapping rule](https://github.com/bevry-vibes/skills/blob/main/conventions.md).

## gotchas

[lessons.md](lessons.md) carries the hard-won rules from real sweeps: marker parsing (`///`, `//!` are not all slashes), blockquote markers, the >100-char join-signature gap, dash-leading lines, list-continuation indent vs `clippy::doc_lazy_continuation`, and model invocation traps. Read it before your first sweep.

## requirements

- Python 3, stdlib only, for `reflow.py`.
- The `pi` CLI with a configured provider for `rebreak.py`.

## provenance

Distilled from the 2026-09 bevry-vibes org conventions sweeps — agent-detect, aural-keyboard, and the skills repo — where it re-flowed docs, Rust `///`/`//!` comments, and Python comments across ~20 files with the invariant intact.
