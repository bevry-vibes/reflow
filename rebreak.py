#!/usr/bin/env python3
"""Re-break joined segments at sentence/clause boundaries with a model CLI.

Usage:
    rebreak.py <repo_dir> [--cli pi|opencode|freehand|fm] [--model MODEL]

    --provider PROVIDER       pi or freehand provider (pi defaults to deepseek)
    --api-base URL            freehand openai-chat endpoint
    --api-key-env NAME        freehand API key environment variable
    --effort LEVEL            freehand reasoning effort (default: low)

Reads <repo_dir>/.temp-reflow/manifest.json, sends the >180-char segments
to the model (batched, numbered <<<SEG id>>>/<<<END id>>> markers),
validates each against the whitespace-normalization invariant, and caches
results in <repo_dir>/.temp-reflow/rebreak.json. Segments that fail after
retries fall back to their single-line form (still conformant).

Backends:
    pi         pi coding agent; ephemeral via --no-session.
    opencode   opencode run --format json; no ephemeral mode exists, so the
               session ID is captured from the JSON events and deleted with
               `opencode session delete` even when the run fails.
    freehand   Microsoft Freehand; run with a temporary FREEHAND_HOME so
               sessions, snapshots, and workspaces are deleted with it. The
               user's config is copied and auth.json is linked into that
               temporary home; nothing is saved back to ~/.freehand.
    fm         Apple Foundation Models CLI (`fm respond`); one-shot with no
               --save-transcript, so no session is stored.

Run reflow.py assemble after this.

Note: this is deliberately single-threaded — parallel runs have throttled
badly (a KeyError 'choices' / truncated responses under concurrency);
single-segment-per-call retries were the reliable path. Keep batches
small (~10) and re-request only the segments that failed validation.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BATCH = 10
RETRIES = 3
WS = re.compile(r"\s+")
norm = lambda s: WS.sub(" ", s).strip()

PROMPT = """You re-flow prose line breaks. Below are numbered segments. For each segment, insert line breaks at sentence boundaries so each line is exactly one sentence; break an extremely long sentence at a major clause boundary (after "; " or an em-dash clause) only when that clearly helps. Never wrap to a fixed column width; a single sentence stays on one line however long it is. You must not change a single character: no rewording, no punctuation changes, nothing added or removed — the ONLY change is where line breaks fall. Preserve every character exactly (markdown, backticks, quotes, dashes, parens, URLs). Output each re-flowed segment between its <<<SEG id>>> and <<<END id>>> markers, nothing else.
"""

DEFAULT_PI_PROVIDER = "deepseek"
DEFAULT_PI_MODEL = "deepseek-flash"
DEFAULT_OPENCODE_MODEL = "opencode/deepseek-v4.1-flash-free"
DEFAULT_FREEHAND_EFFORT = "low"


def run_command(args, prompt=None, cwd=None, env=None):
    proc = subprocess.run(args, input=prompt, capture_output=True, text=True, cwd=cwd, env=env)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"{args[0]} exited {proc.returncode}: {detail[-400:]}")
    return proc.stdout


def call_pi(prompt, options, cli):
    provider = options.provider or DEFAULT_PI_PROVIDER
    model = options.model or DEFAULT_PI_MODEL
    with tempfile.TemporaryDirectory(prefix="reflow-pi-") as work:
        prompt_file = Path(work) / "prompt.txt"
        prompt_file.write_text(prompt, encoding="utf-8")
        env = os.environ.copy()
        env.setdefault("PI_OFFLINE", "1")
        env.setdefault("PI_SKIP_VERSION_CHECK", "1")
        args = [
            cli, "--provider", provider, "--model", model,
            "--no-tools", "--no-session", "--no-context-files", "--thinking", "off",
            "-p", f"@{prompt_file}",
        ]
        return run_command(args, cwd=work, env=env)


def call_fm(prompt, options, cli):
    args = [cli, "respond", "--no-stream", "--greedy"]
    if options.model:
        args += ["--model", options.model]
    with tempfile.TemporaryDirectory(prefix="reflow-fm-") as work:
        return run_command(args, prompt=prompt, cwd=work)


def prepare_freehand_home(work):
    home = Path(work) / "freehand-home"
    home.mkdir()
    real_home = Path(os.environ.get("FREEHAND_HOME") or (Path.home() / ".freehand"))
    for name in ("config.json", "models.json"):
        source = real_home / name
        if source.exists():
            shutil.copy2(source, home / name)
    auth = real_home / "auth.json"
    if auth.exists():
        try:
            (home / "auth.json").symlink_to(auth)
        except OSError:
            shutil.copy2(auth, home / "auth.json")
            os.chmod(home / "auth.json", 0o600)
    return home


def call_freehand(prompt, options, cli):
    with tempfile.TemporaryDirectory(prefix="reflow-freehand-") as work:
        env = os.environ.copy()
        env["FREEHAND_HOME"] = str(prepare_freehand_home(work))
        env.pop("FREEHAND_SESSION", None)
        args = [cli]
        if options.provider:
            args += ["--provider", options.provider]
        if options.api_base:
            args += ["--api-base", options.api_base]
        if options.model:
            args += ["--model", options.model]
        if options.api_key_env:
            args += ["--api-key-env", options.api_key_env]
        effort = options.effort or DEFAULT_FREEHAND_EFFORT
        if effort:
            args += ["--effort", effort]
        args += ["-p", "-"]
        return run_command(args, prompt=prompt, cwd=work, env=env)


def opencode_env():
    env = os.environ.copy()
    env.update({
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_PURE": "1",
        "OPENCODE_DISABLE_CLAUDE_CODE": "1",
        "OPENCODE_DISABLE_EXTERNAL_SKILLS": "1",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "OPENCODE_DISABLE_LSP_DOWNLOAD": "1",
        "OPENCODE_DISABLE_SHARE": "1",
        "OPENCODE_EXPERIMENTAL_DISABLE_FILEWATCHER": "1",
    })
    return env


def parse_opencode_output(raw):
    session_ids = []
    text = []
    errors = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        sid = event.get("sessionID")
        if isinstance(sid, str) and sid.startswith("ses_") and sid not in session_ids:
            session_ids.append(sid)
        kind = event.get("type")
        if kind == "step_start":
            text = []
        elif kind == "text":
            part = event.get("part")
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                text.append(part["text"])
        elif kind == "error":
            errors.append(json.dumps(event.get("error", event))[:400])
    return session_ids, "".join(text), errors


def list_opencode_sessions(cli, work, env):
    commands = [
        [cli, "session", "list", "--format", "json", "--standalone"],
        [cli, "session", "list", "--format", "json"],
    ]
    for args in commands:
        try:
            proc = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True)
        except OSError:
            return []
        if proc.returncode != 0:
            continue
        try:
            rows = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError:
            continue
        if isinstance(rows, list):
            return [row["id"] for row in rows if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"].startswith("ses_")]
    return []


def delete_opencode_session(cli, session_id, work, env):
    commands = [
        [cli, "session", "delete", "--standalone", session_id],
        [cli, "session", "delete", session_id],
    ]
    for args in commands:
        try:
            proc = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True)
        except OSError:
            break
        if proc.returncode == 0:
            return True
    print(f"warning: could not delete opencode session {session_id}", file=sys.stderr)
    return False


def call_opencode(prompt, options, cli):
    model = options.model or DEFAULT_OPENCODE_MODEL
    with tempfile.TemporaryDirectory(prefix="reflow-opencode-") as work:
        env = opencode_env()
        args = [
            cli, "run", "--standalone", "--format", "json", "--archived",
            f"--model={model}",
        ]
        session_ids = []
        try:
            proc = subprocess.run(args, input=prompt, cwd=work, env=env, capture_output=True, text=True)
            parsed_ids, text, errors = parse_opencode_output(proc.stdout)
            session_ids += parsed_ids
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"{cli} exited {proc.returncode}: {detail[-400:]}")
            if errors:
                raise RuntimeError(f"{cli} error: {errors[0]}")
            if not text.strip():
                raise RuntimeError(f"{cli} returned no text")
            return text
        finally:
            for session_id in list_opencode_sessions(cli, work, env):
                if session_id not in session_ids:
                    session_ids.append(session_id)
            for session_id in session_ids:
                delete_opencode_session(cli, session_id, work, env)


CALLS = {
    "pi": call_pi,
    "opencode": call_opencode,
    "freehand": call_freehand,
    "fm": call_fm,
}


def call_model(prompt, cli_name, options):
    return CALLS[cli_name](prompt, options, cli_name)


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Re-break joined reflow segments with a model CLI.")
    parser.add_argument("repo")
    parser.add_argument("--cli", choices=tuple(CALLS), default=None, help="model CLI backend (default: pi, or REFLOW_CLI)")
    parser.add_argument("--model", default=os.environ.get("REFLOW_MODEL"), help="model override for the chosen backend")
    parser.add_argument("--provider", default=os.environ.get("REFLOW_PROVIDER"), help="provider override for pi or freehand")
    parser.add_argument("--api-base", default=os.environ.get("REFLOW_API_BASE"), help="freehand openai-chat endpoint")
    parser.add_argument("--api-key-env", default=os.environ.get("REFLOW_API_KEY_ENV"), help="freehand API key environment variable")
    parser.add_argument("--effort", default=os.environ.get("REFLOW_EFFORT"), help=f"freehand reasoning effort (default: {DEFAULT_FREEHAND_EFFORT})")
    options = parser.parse_args(argv)
    if options.cli is None:
        options.cli = os.environ.get("REFLOW_CLI") or "pi"
    if options.cli not in CALLS:
        parser.error(f"invalid --cli {options.cli!r}; choose from {', '.join(CALLS)}")
    return options


def run(repo, options):
    manifest = json.load(open(os.path.join(repo, ".temp-reflow", "manifest.json")))
    segs = [e for e in manifest if e.get("model")]
    cache = os.path.join(repo, ".temp-reflow", "rebreak.json")
    done = json.load(open(cache)) if os.path.exists(cache) else {}
    todo = [e for e in segs if e["id"] not in done]
    print(f"backend: {options.cli}")
    print(f"to re-break: {len(todo)} (cached: {len(done)})")

    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        for _ in range(RETRIES):
            prompt = PROMPT
            for e in batch:
                prompt += f"<<<SEG {e['id']}>>>\n{e['text']}\n<<<END {e['id']}>>>\n"
            try:
                resp = call_model(prompt, options.cli, options)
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
    options = parse_args(sys.argv[1:])
    run(options.repo, options)
