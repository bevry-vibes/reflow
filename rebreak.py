#!/usr/bin/env python3
"""Re-break joined segments at sentence/clause boundaries using
deepseek-v4-flash via the `pi` CLI.

Usage:
    rebreak.py <repo_dir>

Reads <repo_dir>/.temp-reflow/manifest.json, sends the >180-char segments
to the model (batched, numbered <<<SEG id>>>/<<<END id>>> markers),
validates each against the whitespace-normalization invariant, and caches
results in <repo_dir>/.temp-reflow/rebreak.json. Segments that fail after
retries fall back to their single-line form (still conformant).

Run reflow.py assemble after this.

Note: this is deliberately single-threaded — parallel runs have throttled
badly (a KeyError 'choices' / truncated responses under concurrency);
single-segment-per-call retries were the reliable path. Keep batches
small (~10) and re-request only the segments that failed validation.
Edit the PI list for your provider/model.
"""

import json
import os
import re
import subprocess
import sys
import tempfile

BATCH = 10
RETRIES = 3
WS = re.compile(r"\s+")
norm = lambda s: WS.sub(" ", s).strip()

PROMPT = """You re-flow prose line breaks. Below are numbered segments. For each segment, insert line breaks at sentence boundaries so each line is exactly one sentence; break an extremely long sentence at a major clause boundary (after "; " or an em-dash clause) only when that clearly helps. Never wrap to a fixed column width; a single sentence stays on one line however long it is. You must not change a single character: no rewording, no punctuation changes, nothing added or removed — the ONLY change is where line breaks fall. Preserve every character exactly (markdown, backticks, quotes, dashes, parens, URLs). Output each re-flowed segment between its <<<SEG id>>> and <<<END id>>> markers, nothing else.
"""

PI = [
    "pi", "--provider", "deepseek", "--model", "deepseek-v4-flash",
    "--no-tools", "--no-session", "--no-context-files", "--thinking", "off",
]


def call_model(prompt):
    # Pass the prompt via @file so long batches don't hit argv limits.
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write(prompt)
        path = f.name
    try:
        proc = subprocess.run(PI + ["-p", f"@{path}"], capture_output=True, text=True)
        return proc.stdout
    finally:
        os.unlink(path)


def run(repo):
    manifest = json.load(open(os.path.join(repo, ".temp-reflow", "manifest.json")))
    segs = [e for e in manifest if e.get("model")]
    cache = os.path.join(repo, ".temp-reflow", "rebreak.json")
    done = json.load(open(cache)) if os.path.exists(cache) else {}
    todo = [e for e in segs if e["id"] not in done]
    print(f"to re-break: {len(todo)} (cached: {len(done)})")

    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        for _ in range(RETRIES):
            prompt = PROMPT
            for e in batch:
                prompt += f"<<<SEG {e['id']}>>>\n{e['text']}\n<<<END {e['id']}>>>\n"
            try:
                resp = call_model(prompt)
            except Exception as ex:
                print(f"  call failed: {ex}")
                continue
            for e in batch:
                if e["id"] in done:
                    continue
                m = re.search(rf"<<<SEG {re.escape(e['id'])}>>>\n?(.*?)\n?<<<END {re.escape(e['id'])}>>>", resp, re.S)
                if m and norm(m.group(1).strip("\n")) == norm(e["text"]):
                    done[e["id"]] = m.group(1).strip("\n")
            json.dump(done, open(cache, "w"))
            batch = [e for e in batch if e["id"] not in done]  # shrink to the stragglers
            if not batch:
                break
        print(f"{min(i + BATCH, len(todo))}/{len(todo)}")

    json.dump(done, open(cache, "w"))
    print(f"done: {len(done)} re-broken; {len(segs) - len(done)} fell back to single line")


if __name__ == "__main__":
    run(sys.argv[1])
