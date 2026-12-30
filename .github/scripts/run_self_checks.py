#!/usr/bin/env python3
"""Run the `run:` steps of .github/workflows/self-checks.yml locally.

The workflow is the single source of truth: this reads its steps (stdlib
only, no YAML parser) and executes each one from the repo root, so
`npm run check:ci` cannot drift from, or pass without running, CI's checks.
Steps guarded by an `if:` (push-only baseline fetch) are skipped.
Only a small subset of YAML is read: `jobs`, each job and each job's keys as
block mappings with unquoted keys, and block-style steps. A step that runs
here needs `run:` as `|`, `|-` or a plain one-line command. Anything else on
that path is an error, raised before any check runs.
This is not a YAML validator; CI's own parse of the workflow remains that.
"""
import os
import re
import subprocess
import sys
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "self-checks.yml"
KEY = re.compile(r"([A-Za-z_][\w-]*):(?:[ \t]+(.*))?$")
# One key of a block mapping; lines[first:end] is what is nested under it.
Entry = namedtuple("Entry", "value indent first end")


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


def significant(lines, i, end):
    """Yield (index, indent, body) for lines that are not blank or comments."""
    for n in range(i, end):
        body = lines[n].lstrip(" ")
        if body.strip(" \t") and not body.lstrip(" \t").startswith("#"):
            yield n, len(lines[n]) - len(body), body


def unsupported(n, body):
    return f"line {n + 1}: unsupported YAML {body!r}"


def mapping(lines, start, end):
    """Read the keys of the block mapping in lines[start:end].

    Lines nested under a key are not interpreted here, including a list whose
    dashes are aligned with the key. Any other line raises ValueError, so a
    key spelled in a way this does not read cannot hide what is under it.
    """
    found = {}
    key = indent = None
    for n, width, body in significant(lines, start, end):
        indent = width if indent is None else indent
        m = KEY.match(body)
        if width == indent and m:
            key = m.group(1)
            if key in found:
                raise ValueError(unsupported(n, body))
            value = (m.group(2) or "").strip(" \t")
            value = "" if value.startswith("#") else value
            found[key] = Entry(value, width, n + 1, n + 1)
        elif key and (width > indent or (width == indent and body.startswith("- ")
                                         and not found[key].value)):
            found[key] = found[key]._replace(end=n + 1)
        else:
            raise ValueError(unsupported(n, body))
    return found


def nested(lines, name, entry):
    """Read the block mapping under a key, which must have no inline value."""
    if entry.value:
        raise ValueError(f"line {entry.first}: unsupported inline `{name}:` value")
    return mapping(lines, entry.first, entry.end)


def step_list(lines, start, list_indent):
    """Yield (step, problem) for each step mapping under a `steps:` key.

    Every line that is not blank or a comment has to be a list item, a step
    key, part of a `run:` block, or nested under a key. Anything else raises
    ValueError: skipping a line could drop a command and still report a pass.
    `problem` says why the step's `run:` text cannot be reproduced, if it
    cannot; that only matters for a step that is going to run.
    """
    item_indent = step = problem = folded = None
    nested_ok = False
    i = start
    while True:
        found = next(significant(lines, i, len(lines)), None)
        if found is None:
            break
        i, indent, body = found
        # The list's dashes may be aligned with `steps:` itself.
        if indent < list_indent or (indent == list_indent
                                    and not body.startswith("- ")):
            break
        where = unsupported(i, body)
        if item_indent is None:
            item_indent = indent
        if indent == item_indent and body.startswith("- "):
            if step is not None:
                yield step, problem
            step, problem, body = {}, None, body[2:]
        elif step is not None and nested_ok and (
                indent > item_indent + 2
                or (indent == item_indent + 2 and body.startswith("- "))):
            problem = folded or problem
            i += 1
            continue
        elif step is None or indent != item_indent + 2:
            raise ValueError(where)
        m = KEY.match(body)
        if not m or m.group(1) in step:
            raise ValueError(where)
        # Spaces and tabs only: other whitespace is part of the value.
        key, value = m.group(1), (m.group(2) or "").strip(" \t")
        i += 1
        folded = None
        if key != "run":
            nested_ok = not value or value.startswith(("|", ">", "#"))
        elif value in ("|", "|-"):
            nested_ok = False
            value, i = literal_block(lines, i, item_indent + 2, value)
        else:
            # Running it with different text from CI would be worse.
            nested_ok = True
            folded = (f"{where}; write `run:` as `|`, `|-` or a plain "
                      "one-line command")
            if not is_plain_scalar(value):
                problem = folded
        step[key] = value
    if step is not None:
        yield step, problem


def steps(text):
    """Yield (name, script) for each unguarded step with a `run:` key."""
    lines = text.split("\n")
    top = mapping(lines, 0, len(lines))
    if "jobs" not in top:
        raise ValueError("no `jobs:` key")
    for job_id, job in nested(lines, "jobs", top["jobs"]).items():
        keys = nested(lines, job_id, job)
        if "steps" not in keys:
            if "uses" not in keys:
                raise ValueError(f"job {job_id!r} has neither `steps` nor `uses`")
            continue
        entry = keys["steps"]
        if entry.value:
            raise ValueError(f"line {entry.first}: unsupported inline `steps:` value")
        for step, problem in step_list(lines, entry.first, entry.indent):
            name = step.get("name") or "(unnamed)"
            if "run" not in step and "uses" not in step:
                raise ValueError(f"step {name!r} has neither `run` nor `uses`")
            if "run" in step and "if" not in step:
                if problem:
                    raise ValueError(problem)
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
