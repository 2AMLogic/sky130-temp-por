#!/usr/bin/env python3
"""Run the `run:` steps of .github/workflows/self-checks.yml locally.

The workflow is the single source of truth: this reads its steps (stdlib
only, no YAML parser) and executes each one from the repo root, so
`npm run check:ci` cannot drift from, or pass without running, CI's checks.
Steps guarded by an `if:` (push-only baseline fetch) are skipped.
Only a small subset of YAML is read: block-style steps whose `run:` is `|`,
`|-` or a plain one-line command. Other lines in a `steps:` list are an error.
This is not a YAML validator; CI's own parse of the workflow remains that.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "self-checks.yml"


def literal_block(lines, start, key_indent, header):
    """Read the `|` block scalar that follows a `run:` key.

    Returns its text and the index of the first line after it. `lines` is the
    whole file, split on "\\n" only, so a last element
    that is not empty had no line break. As in YAML, a line is blank only if
    it holds nothing but spaces (a tab is content), and the first non-blank
    line sets the block's indentation, which is removed; deeper indentation
    and interior blank lines are kept. The block ends at the first non-blank
    line indented less than that. Trailing blank lines are dropped, then `|`
    keeps the final line break, if there was one, and `|-` drops it: bash
    reads a final backslash differently with and without it. A leading blank
    line with more spaces than the first content line is not valid YAML and
    raises ValueError.
    """
    width = None
    leading = 0
    body = []
    end = ""
    i = start
    while i < len(lines):
        line = lines[i]
        indent = len(line) - len(line.lstrip(" "))
        if line.strip(" "):
            if width is None and indent > key_indent:
                if indent < leading:
                    raise ValueError("a leading blank line in a block is "
                                     "indented deeper than its first line")
                width = indent
            if width is None or indent < width:
                end = "\n"  # the last body line was followed by this one
                break
        elif width is None:
            leading = max(leading, indent)
        body.append(line)
        i += 1
    if width is None:
        return "", i
    text = "\n".join(line[width:] for line in body) + end
    script = text.rstrip("\n")
    keep = header == "|" and script and text != script
    return (script + "\n" if keep else script), i


def is_plain_scalar(value):
    """Whether YAML reads an inline value as exactly these characters."""
    return not (not value or value[0] in "\"'|>&*!{}[]#%@`,"
                or value.startswith(("- ", "? ", ": ")) or value.endswith(":")
                or re.search(r":[ \t]|[ \t]#", value))


def step_list(lines, i, list_indent):
    """Yield each step mapping under a `steps:` key; return where it ends.

    Every line that is not blank or a comment has to be a list item, a step
    key, part of a `run:` block, or nested under a key with no inline value.
    Anything else raises ValueError: skipping a line could drop a command and
    still report a pass.
    """
    item_indent = step = None
    nested_ok = False
    while i < len(lines):
        body = lines[i].lstrip(" ")
        indent = len(lines[i]) - len(body)
        if not body.strip(" \t") or body.lstrip(" \t").startswith("#"):
            i += 1
            continue
        where = f"line {i + 1}: unsupported YAML {body!r}"
        if indent <= list_indent:
            # Only a mapping key can follow the list; anything else is a
            # command dedented out of its block.
            if not re.match(r"[A-Za-z_][\w-]*:(?:[ \t]|$)", body):
                raise ValueError(where)
            break
        if item_indent is None:
            item_indent = indent
        if indent == item_indent and body.startswith("- "):
            if step is not None:
                yield step
            step, body = {}, body[2:]
        elif step is not None and indent > item_indent + 2 and nested_ok:
            i += 1
            continue
        elif step is None or indent != item_indent + 2:
            raise ValueError(where)
        m = re.match(r"([A-Za-z_][\w-]*):(?:[ \t]+(.*))?$", body)
        if not m or m.group(1) in step:
            raise ValueError(where)
        # Spaces and tabs only: other whitespace is part of the value.
        key, value = m.group(1), (m.group(2) or "").strip(" \t")
        i += 1
        if key != "run":
            nested_ok = not value or value.startswith(("|", ">", "#"))
        else:
            nested_ok = False
            if value in ("|", "|-"):
                value, i = literal_block(lines, i, item_indent + 2, value)
            elif not is_plain_scalar(value):
                # Running it with different text from CI would be worse.
                raise ValueError(f"{where}; write `run:` as `|`, `|-` or a "
                                 "plain one-line command")
        step[key] = value
    if step is not None:
        yield step
    return i


def steps(text):
    """Yield (name, script) for each unguarded step with a `run:` key."""
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        m = re.match(r"( *)steps:(.*)$", lines[i])
        i += 1
        if not m:
            continue
        rest = m.group(2).strip(" \t")
        if rest and not rest.startswith("#"):
            raise ValueError(f"line {i}: unsupported inline `steps:` value")
        found = step_list(lines, i, len(m.group(1)))
        while True:
            try:
                step = next(found)
            except StopIteration as end:
                i = end.value
                break
            name = step.get("name") or "(unnamed)"
            if "run" not in step and "uses" not in step:
                raise ValueError(f"step {name!r} has neither `run` nor `uses`")
            if "run" in step and "if" not in step:
                yield name, step["run"]


def local_baseline():
    """Merge base with origin/main, standing in for CI's event baseline."""
    for ref in ("origin/main", "main"):
        r = subprocess.run(["git", "merge-base", "HEAD", ref], cwd=ROOT,
                           capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout.strip()
    return None


def main():
    try:
        found = list(steps(WORKFLOW.read_text()))
    except ValueError as e:
        print(f"error: {WORKFLOW}: {e}", file=sys.stderr)
        return 2
    if not found:
        print(f"error: no run steps parsed from {WORKFLOW}", file=sys.stderr)
        return 2
    failed = []
    for name, script in found:
        if ("check_records_append_only.py" in script and "--selftest" not in script
                and not os.environ.get("GITHUB_EVENT_NAME")):
            base = local_baseline()
            if base is None:
                print(f"==> {name}\nFAILED: no origin/main or main to baseline against",
                      file=sys.stderr)
                failed.append(name)
                continue
            # Extend the last command, not a new line after `|`'s newline.
            script = script.rstrip("\n") + f" --baseline {base}"
        print(f"==> {name}", flush=True)
        if subprocess.run(["bash", "-e", "-c", script], cwd=ROOT).returncode:
            failed.append(name)
    print(f"\n{len(found) - len(failed)}/{len(found)} self-check steps passed")
    for n in failed:
        print(f"FAILED: {n}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
