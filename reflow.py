#!/usr/bin/env python3
"""Retroactive wrapping re-flow — unwrap width-wrapped prose.

Implements the bevry-vibes wrapping rule: never hard-wrap prose to a fixed
column; break lines only for meaning. Usage:

    reflow.py extract <repo_dir> [files...]   # unwrap -> <repo_dir>/.temp-reflow/stage1/ + manifest.json
    reflow.py assemble <repo_dir> [--write]   # apply rebreaks -> repo files (dry-run without --write)

Modes by file extension (comment modes strip the comment-prefix tokens in
the invariant, since the join consumes those tokens):
    .md / .markdown           markdown
    .zig / .rs                //, ///, //!  line comments
    .js / .mjs / .cjs / .astro          //  line comments
    .py / .ps1 / .psm1 / .yml / .yaml   # line comments
    .ts / .d.ts               /** */ doc comments

The invariant: whitespace-normalized content (comment-prefix tokens
stripped first for comment files) is byte-equal before and after every
stage. Any mismatch aborts the file — it proves no word was lost or
altered, only where line breaks fall.
"""

import json
import os
import re
import sys

DASH = "\u2014"
WS = re.compile(r"\s+")
FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})")
HEADING = re.compile(r"^ {0,3}#{1,6}(\s|$)")
TABLE = re.compile(r"^\s*\|")
HTML = re.compile(r"^\s*<")
QUOTE = re.compile(r"^ {0,3}>")
THEMATIC = re.compile(r"^ {0,3}(-{3,}|\*{3,}|_{3,})\s*$")
LINKDEF = re.compile(r"^ {0,3}\[[^\]]+\]:")
LIST = re.compile(r"^(\s*)([-*+]|\d{1,3}[.)]|[a-z][.)]|\([a-z0-9]{1,3}\))(\s+)(.*)$")
LIST_ITEM = re.compile(r"^\s*((\d{1,2}[.)])|[-*+]|\([a-z0-9]{1,3}\))(\s|$)")
SLASH_COMMENT = re.compile(r"^(\s*)(//!|//+)( ?)(.*)$")
HASH_COMMENT = re.compile(r"^(\s*)(#)( ?)(.*)$")
HASH_SEPARATOR = re.compile(r"^[-=*_~]{3,}$")
HASH_HELP_HEADING = re.compile(r"^\.(?:SYNOPSIS|DESCRIPTION|PARAMETER|EXAMPLE|INPUTS|OUTPUTS|NOTES|LINK|COMPONENT|ROLE|FUNCTIONALITY|FORWARDHELPTARGETNAME|FORWARDHELPHELP|EXTERNALHELP|REMARKS)(?:\s|$)", re.IGNORECASE)
HASH_DIRECTIVE = re.compile(r"^(?:Requires\b|region\b|endregion\b|yaml-language-server:)")
HASH_LABEL_HEADING = re.compile(r"^(?:Usage|Examples?|Options|Commands|Modes|Arguments|Exit codes|Notes?):", re.IGNORECASE)
HASH_URL_LINE = re.compile(r"^https?://\S+$")
TS_OPEN = re.compile(r"^(\s*)/\*\*(.*)$")
TS_BODY = re.compile(r"^(\s*)\*( ?)(.*)$")

# --- invariants -------------------------------------------------------

def norm(s):
    return WS.sub(" ", s).strip()


def slash_norm(s):
    return norm("\n".join(SLASH_COMMENT.match(ln).group(4) if SLASH_COMMENT.match(ln) else ln
                          for ln in s.split("\n")))


def hash_norm(s):
    return norm("\n".join(HASH_COMMENT.match(ln).group(4) if HASH_COMMENT.match(ln) else ln
                          for ln in s.split("\n")))


def ts_norm(s):
    return norm("\n".join(TS_BODY.match(ln).group(3) if TS_BODY.match(ln) else ln
                          for ln in s.split("\n")))


def kind(rel):
    e = rel.rsplit(".", 1)[-1].lower()
    if e in ("md", "markdown"):
        return "md"
    if e in ("zig", "rs"):
        return "slash"
    if e in ("py", "ps1", "psm1", "yml", "yaml"):
        return "hash"
    if e == "ts":
        return "ts"
    # JavaScript-family and Astro sources carry // line comments in the same shape as the slash mode; .astro mixes frontmatter and script bodies but the comment lines look identical.
    if e in ("js", "mjs", "cjs", "astro"):
        return "slash"
    return None


def file_norm(rel, content):
    k = kind(rel)
    if k == "slash":
        return slash_norm(content)
    if k == "hash":
        return hash_norm(content)
    if k == "ts":
        return ts_norm(content)
    return norm(content)


def wrap_sig(raws):
    """True if a multi-line block carries the width-wrap signature:
    some line reached a wrap column (~50+) and no line is an authored
    long line (>100)."""
    return len(raws) >= 2 and 50 <= max(len(r) for r in raws) <= 100


def split_runs(entries, get_text):
    """A list-item line starts a new run; indented text continues the
    current run; flush text starts a new run only when the current run
    begins with an item."""
    runs = []
    for e in entries:
        t = get_text(e)
        if not runs:
            runs.append([e])
        elif LIST_ITEM.match(t):
            runs.append([e])
        elif t[:1].isspace():
            runs[-1].append(e)
        elif LIST_ITEM.match(get_text(runs[-1][0])):
            runs.append([e])
        else:
            runs[-1].append(e)
    return runs


# --- markdown mode ----------------------------------------------------

def md_structural(line):
    return (not line.strip() or HEADING.match(line) or TABLE.match(line)
            or HTML.match(line) or QUOTE.match(line) or THEMATIC.match(line) or LINKDEF.match(line)
            or FENCE.match(line) or LIST.match(line))


def process_md(lines, manifest, rel):
    out = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        if FENCE.match(line):
            indent = len(FENCE.match(line).group(1))
            ch = FENCE.match(line).group(2)[0]
            out.append(line)
            i += 1
            while i < n:
                out.append(lines[i])
                m = FENCE.match(lines[i])
                if m and lines[i].strip().startswith(ch * 3) and len(m.group(1)) <= indent:
                    i += 1
                    break
                i += 1
            continue
        m = LIST.match(line)
        if m:
            indent, marker, _, rest = m.groups()
            ci = len(indent) + len(marker) + 1
            j = i + 1
            while j < n:
                nxt = lines[j]
                if FENCE.match(nxt) or not nxt.strip() or md_structural(nxt):
                    break
                if len(nxt) - len(nxt.lstrip()) < ci:
                    break
                j += 1
            raws = lines[i:j]
            if wrap_sig(raws):
                text = " ".join([rest] + [raws[k].strip() for k in range(1, len(raws))])
                entry = {"line": len(out), "kind": "md_item",
                         "first_prefix": f"{indent}{marker} ",
                         "rest_prefix": " " * ci, "text": text}
                manifest.append(entry)
                out.append(f"{indent}{marker} {text}")
            else:
                out.extend(raws)
            i = j
            continue
        if md_structural(line):
            out.append(line)
            i += 1
            continue
        j = i
        while j < n and not md_structural(lines[j]):
            j += 1
        raws = lines[i:j]
        lead = raws[0][: len(raws[0]) - len(raws[0].lstrip())]
        if wrap_sig(raws):
            text = " ".join(r.strip() for r in raws)
            entry = {"line": len(out), "kind": "md_para",
                     "first_prefix": lead, "rest_prefix": lead, "text": text}
            manifest.append(entry)
            out.append(f"{lead}{text}")
        else:
            out.extend(raws)
        i = j
    return out


# --- comment modes ----------------------------------------------------

def process_slash(lines, manifest, rel):
    out = []
    i, n = 0, len(lines)
    while i < n:
        m = SLASH_COMMENT.match(lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        start = i
        while i < n and SLASH_COMMENT.match(lines[i]):
            i += 1
        run = lines[start:i]
        pieces, cur = [], []
        for ln in run:
            mm = SLASH_COMMENT.match(ln)
            if mm.group(4).strip() == "":
                if cur:
                    pieces.append(("para", cur))
                    cur = []
                pieces.append(("sep", ln))
            else:
                cur.append((ln, mm))
        if cur:
            pieces.append(("para", cur))
        for kind_p, payload in pieces:
            if kind_p == "sep":
                out.append(payload)
                continue
            if payload[0][1].group(4).startswith("Unless explicitly acquired"):
                out.extend(x[0] for x in payload)
                continue
            subs = []
            for e in payload:
                mr = e[1].group(2)
                if subs and subs[-1][0] == mr:
                    subs[-1][1].append(e)
                else:
                    subs.append((mr, [e]))
            for mr, ents in subs:
                if len(mr) >= 4:
                    out.extend(x[0] for x in ents)
                    continue
                prefix = f"{mr} "
                for run_e in split_runs(ents, lambda e: e[1].group(4)):
                    raws = [x[0] for x in run_e]
                    text = " ".join(x[1].group(4).strip() for x in run_e)
                    # Width-wrapped multi-line runs join and re-break; a single long line (a previous single-line fallback) re-breaks too.
                    if wrap_sig(raws) or (len(raws) == 1 and len(text) > MIN_MODEL_LEN):
                        indent = run_e[0][1].group(1)
                        entry = {"line": len(out), "kind": "slash",
                                 "first_prefix": f"{indent}{prefix}",
                                 "rest_prefix": f"{indent}{prefix}", "text": text}
                        manifest.append(entry)
                        out.append(f"{indent}{prefix}{text}")
                    else:
                        out.extend(raws)
    return out


def hash_structural(line, match):
    stripped = match.group(4).strip()
    return (
        match.group(4)[:1].isspace()
        or HASH_SEPARATOR.match(stripped) is not None
        or HASH_HELP_HEADING.match(stripped) is not None
        or HASH_DIRECTIVE.match(stripped) is not None
        or HASH_LABEL_HEADING.match(stripped) is not None
        or HASH_URL_LINE.match(stripped) is not None
        or line.lstrip().startswith("#!")
    )


def process_hash(lines, manifest, rel):
    out = []
    i, n = 0, len(lines)
    while i < n:
        m = HASH_COMMENT.match(lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        start = i
        while i < n and HASH_COMMENT.match(lines[i]):
            i += 1
        run = lines[start:i]
        pieces, cur = [], []
        for ln in run:
            mm = HASH_COMMENT.match(ln)
            if mm.group(4).strip() == "" or hash_structural(ln, mm):
                if cur:
                    pieces.append(("para", cur))
                    cur = []
                pieces.append(("sep", ln))
            else:
                cur.append((ln, mm))
        if cur:
            pieces.append(("para", cur))
        for kind_p, payload in pieces:
            if kind_p == "sep":
                out.append(payload)
                continue
            for run_e in split_runs(payload, lambda e: e[1].group(4)):
                raws = [x[0] for x in run_e]
                if wrap_sig(raws):
                    indent = run_e[0][1].group(1)
                    text = " ".join(x[1].group(4).strip() for x in run_e)
                    entry = {"line": len(out), "kind": "hash",
                             "first_prefix": f"{indent}# ", "rest_prefix": f"{indent}# ",
                             "text": text}
                    manifest.append(entry)
                    out.append(f"{indent}# {text}")
                else:
                    out.extend(raws)
    return out


def process_ts(lines, manifest, rel):
    out = []
    i, n = 0, len(lines)
    while i < n:
        m = TS_OPEN.match(lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        indent = m.group(1)
        open_text = m.group(2).strip()
        if open_text.endswith("*/"):
            out.append(lines[i])
            i += 1
            continue
        j = i + 1
        body = []
        while j < n:
            bm = TS_BODY.match(lines[j])
            if bm and "*/" not in lines[j]:
                body.append(lines[j])
                j += 1
                continue
            break
        if j >= n or "*/" not in lines[j]:
            out.append(lines[i])
            i += 1
            continue
        close_line = lines[j]
        out.append(f"{indent}/**" + (f" {open_text}" if open_text else ""))
        pieces, cur = [], []
        for ln in body:
            bm = TS_BODY.match(ln)
            if bm.group(3).strip() == "":
                if cur:
                    pieces.append(("para", cur))
                    cur = []
                pieces.append(("sep", ln))
            else:
                cur.append((ln, bm, bm.group(3)))
        if cur:
            pieces.append(("para", cur))
        for kind_p, payload in pieces:
            if kind_p == "sep":
                out.append(payload)
                continue
            for run_e in split_runs(payload, lambda e: e[2]):
                raws = [x[0] for x in run_e]
                if wrap_sig(raws):
                    pindent = run_e[0][1].group(1)
                    text = " ".join(x[2].strip() for x in run_e)
                    entry = {"line": len(out), "kind": "ts",
                             "first_prefix": f"{pindent}* ", "rest_prefix": f"{pindent}* ",
                             "text": text}
                    manifest.append(entry)
                    out.append(f"{pindent}* {text}")
                else:
                    out.extend(raws)
        out.append(close_line)
        i = j + 1
    return out


# --- stages -----------------------------------------------------------

MIN_MODEL_LEN = 180
WORK = ".temp-reflow"
STAGE1 = os.path.join(WORK, "stage1")
MANIFEST = os.path.join(WORK, "manifest.json")


def load(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def process(rel, lines, manifest):
    k = kind(rel)
    if k == "md":
        return process_md(lines, manifest, rel)
    if k == "slash":
        return process_slash(lines, manifest, rel)
    if k == "hash":
        return process_hash(lines, manifest, rel)
    if k == "ts":
        return process_ts(lines, manifest, rel)
    return lines


def extract(repo, files):
    os.makedirs(os.path.join(repo, STAGE1), exist_ok=True)
    all_manifest = []
    for rel in files:
        path = os.path.join(repo, rel)
        original = load(path)
        manifest = []
        out = process(rel, original.split("\n"), manifest)
        result = "\n".join(out)
        if file_norm(rel, result) != file_norm(rel, original):
            print(f"INVARIANT FAIL: {rel}", file=sys.stderr)
            sys.exit(1)
        safe = rel.replace("/", "__")
        with open(os.path.join(repo, STAGE1, safe), "w", encoding="utf-8") as f:
            f.write(result)
        for e in manifest:
            e["file"] = rel
            e["id"] = f"{safe}#{e['line']}"
            e["model"] = len(e["text"]) > MIN_MODEL_LEN
        all_manifest.extend(manifest)
        print(f"{rel}: joined={len(manifest)} to_model={sum(1 for e in manifest if e['model'])}")
    with open(os.path.join(repo, MANIFEST), "w", encoding="utf-8") as f:
        json.dump(all_manifest, f, indent=1)


def assemble(repo, write):
    manifest = json.load(open(os.path.join(repo, MANIFEST)))
    reb_path = os.path.join(repo, WORK, "rebreak.json")
    reb = json.load(open(reb_path)) if os.path.exists(reb_path) else {}
    by_file = {}
    for e in manifest:
        by_file.setdefault(e["file"], []).append(e)
    problems = 0
    for rel, entries in by_file.items():
        safe = rel.replace("/", "__")
        lines = load(os.path.join(repo, STAGE1, safe)).split("\n")
        for e in sorted(entries, key=lambda x: -x["line"]):
            if e["id"] not in reb:
                continue
            text = reb[e["id"]]
            if norm(text) != norm(e["text"]):
                print(f"INVARIANT FAIL (rebreak): {e['id']}")
                problems += 1
                continue
            pieces = text.split("\n")
            new = [e["first_prefix"] + pieces[0].strip()]
            new += [e["rest_prefix"] + p.strip() for p in pieces[1:]]
            lines[e["line"]:e["line"] + 1] = new
        final = "\n".join(lines)
        original = load(os.path.join(repo, rel))
        if file_norm(rel, final) != file_norm(rel, original):
            print(f"INVARIANT FAIL (final): {rel}")
            problems += 1
            continue
        if write:
            with open(os.path.join(repo, rel), "w", encoding="utf-8") as f:
                f.write(final)
        print(f"ok: {rel}")
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    cmd = sys.argv[1]
    repo = sys.argv[2]
    if cmd == "extract":
        files = sys.argv[3:]
        extract(repo, files)
    elif cmd == "assemble":
        assemble(repo, "--write" in sys.argv)
