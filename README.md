# reflow

Retroactive re-flow tooling for the bevry-vibes [wrapping rule](https://github.com/bevry-vibes/skills/blob/main/conventions.md): unwraps width-driven wrapping in authored prose and re-breaks it at sentence and clause boundaries, so a document reads one thought per line no matter what column it was wrapped at.

## how it works

Three stages, run per repo:

1. **extract** — `python3 reflow.py extract <repo_dir> [files…]`
   Joins width-wrapped blocks into single-line segments, writing a staging dir (`.temp-reflow/`) plus `manifest.json`.
   Markdown mode for `.md`; line-comment modes for `.zig`/`.rs` (`//`, `///`, `//!`), `.py`/`.ps1`/`.yml` (`#`), and `/** */` for `.ts`.
   Fences, tables, lists, headings, blockquotes, and HTML blocks pass through untouched.

2. **re-break** — `python3 rebreak.py <repo_dir> [--cli pi|opencode|freehand|fm] [--model MODEL]`
   Sends segments over ~180 chars to a model in numbered `<<<SEG id>>>`/`<<<END id>>>` batches, with "output between markers, nothing else" instructions, and validates every reply against the invariant. Failed segments fall back to their single-line form (still conformant). The default backend is `pi`; select another with `--cli`, or set `REFLOW_CLI`. `--provider`, `--api-base`, `--api-key-env`, and `--effort` pass backend-specific options. Every backend runs without saving a session; see [model backends](#model-backends).

3. **assemble** — `python3 reflow.py assemble <repo_dir> [--write]`
   Writes the re-broken segments back into the files, re-checking the invariant per file. Without `--write` it is a dry run.

## model backends

Each backend uses the same prompt markers and invariant check. All backends run in a temporary working directory and do not persist a session.

- **`pi`** (default) — `pi --provider deepseek --model deepseek-flash --no-tools --no-session --no-context-files --thinking off -p @<file>`. This matches the bevry-vibes conventions sweep and `skills/powershell.md` guidance. `--no-session` makes the run ephemeral. Override the provider or model with `--provider` and `--model`.

- **`opencode`** — `opencode run --standalone --format json --archived --model=opencode/deepseek-v4.1-flash-free`, with the prompt on stdin. This matches the headless invocation used by `agent-detect` and `isle`. OpenCode has no ephemeral flag, so `rebreak.py` parses the `sessionID` from the JSON events and runs `opencode session delete --standalone <id>` in a `finally` block. It also lists sessions in the temporary working directory and deletes any remaining IDs. Override the model with `--model`; use `--model deepseek/deepseek-flash` for the user-configured DeepSeek provider.

- **`freehand`** — `freehand --effort low -p -`, with the prompt on stdin. This follows the headless `freehand -p <prompt>` form (use `-p -` for stdin) and the `--provider openai-chat --api-base <endpoint> --model <served id>` transport pins documented in `agent-detect/CONTRIBUTING.md`. `rebreak.py` creates a temporary `FREEHAND_HOME` per call, copies `config.json` and `models.json`, links `auth.json`, and removes the whole home after the run so sessions, snapshots, and workspaces do not persist. Pass `--provider`, `--api-base`, `--model`, `--api-key-env`, and `--effort` (default `low`) when needed.

- **`fm`** — `fm respond --no-stream --greedy`, with the prompt on stdin. This is Apple's Foundation Models CLI on macOS 27+. It is a one-shot prompt with no `--save-transcript`, so no session is stored. `--model` selects `system`, `pcc`, or a configured remote model. `ai-export` used `fm respond --no-stream --greedy <prompt>` briefly for session titles before commit `2c8af02` replaced it with Desert Ant Title.

## the invariant

Whitespace-normalized content (comment-marker tokens stripped first for comment files) must be byte-equal before and after every stage. It proves no words were lost or altered — only where the breaks fall. Any mismatch aborts the file. Never skip it.

## the rule

Never hard-wrap prose to a fixed column; break lines only for meaning — the full rule and its rationale live in the upstream [wrapping rule](https://github.com/bevry-vibes/skills/blob/main/conventions.md).

## gotchas

[lessons.md](lessons.md) carries the hard-won rules from real sweeps: marker parsing (`///`, `//!` are not all slashes), blockquote markers, the >100-char join-signature gap, dash-leading lines, list-continuation indent vs `clippy::doc_lazy_continuation`, and model invocation traps. Read it before your first sweep.

## requirements

- Python 3, stdlib only, for `reflow.py` and `rebreak.py`.
- One model CLI with configured credentials: `pi`, `opencode`, `freehand`, or `fm`.

## provenance

Distilled from the 2026-09 bevry-vibes org conventions sweeps — agent-detect, aural-keyboard, and the skills repo — where it re-flowed docs, Rust `///`/`//!` comments, and Python comments across ~20 files with the invariant intact.
