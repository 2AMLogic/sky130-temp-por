#!/usr/bin/env python3
"""The local self-check wrapper must run the same shell text CI runs.

Stdlib only. Expected strings are what a YAML parser yields for the fixture.
"""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github" / "scripts"))
import run_self_checks  # noqa: E402
from run_self_checks import steps  # noqa: E402

WORKFLOW = """\
jobs:
  self-checks:
    steps:
      - uses: actions/checkout@v4
      - name: heredoc
        run: |
          cat <<'END'
            two leading spaces

          after a blank line
          END

      - name: strip chomping, then a sibling key
        run: |-
          if true; then
              echo nested
          fi
        env:
          A: b
      - run: |
          echo unnamed
      # a comment between steps
      - name: inline
        run: echo inline
      - name: guarded
        if: github.event_name == 'push'
        run: echo skipped
"""


HEAD = "jobs:\n  check:\n    steps:\n"


def parse(items):
    """Steps of a workflow whose `steps:` list is `items`."""
    return list(steps(HEAD + items))


class Steps(unittest.TestCase):
    def test_block_scripts_keep_yaml_text(self):
        self.assertEqual(list(steps(WORKFLOW)), [
            ("heredoc", "cat <<'END'\n  two leading spaces\n\n"
                        "after a blank line\nEND\n"),
            ("strip chomping, then a sibling key",
             "if true; then\n    echo nested\nfi"),
            ("(unnamed)", "echo unnamed\n"),
            ("inline", "echo inline"),
        ])

    def test_heredoc_output(self):
        _, script = next(steps(WORKFLOW))
        out = subprocess.run(["bash", "-e", "-c", script], check=True,
                             capture_output=True, text=True).stdout
        self.assertEqual(out, "  two leading spaces\n\nafter a blank line\n")

    def test_keys_inside_a_script_are_not_step_keys(self):
        workflow = (
            "      - name: Check config\n"
            "        run: |\n"
            "          cat <<'CONFIG'\n"
            "          if: enabled\n"
            "          - if: enabled\n"
            "          CONFIG\n"
            "          exit 1\n"
            "      - name: nested keys\n"
            "        with:\n"
            "          if: a\n"
            "          run: b\n"
            "        run: echo other\n"
            "      - if: always()\n"
            "        run: echo skipped\n"
        )
        self.assertEqual(parse(workflow), [
            ("Check config", "cat <<'CONFIG'\nif: enabled\n"
                             "- if: enabled\nCONFIG\nexit 1\n"),
            ("nested keys", "echo other"),
        ])

    def test_final_newline_follows_chomping(self):
        for header, script in (("|", "true\\\n"), ("|-", "true\\")):
            with self.subTest(header=header):
                workflow = f"      - run: {header}\n          true\\\n\n"
                self.assertEqual(parse(workflow), [("(unnamed)", script)])

    def test_final_newline_needs_a_line_break_in_the_file(self):
        for header in ("|", "|-"):
            with self.subTest(header=header):
                workflow = f"      - run: {header}\n          true\\"
                self.assertEqual(parse(workflow),
                                 [("(unnamed)", "true\\")])

    def test_break_before_the_next_step_is_kept(self):
        workflow = "      - run: |\n          echo a\n      - run: echo b\n"
        self.assertEqual(parse(workflow), [
            ("(unnamed)", "echo a\n"), ("(unnamed)", "echo b")])

    def test_tab_line_sets_the_indentation(self):
        workflow = ("      - run: |\n"
                    "          \t\n"
                    "            echo running\n"
                    "          exit 1\n")
        self.assertEqual(parse(workflow), [
            ("(unnamed)", "\t\n  echo running\nexit 1\n")])

    def test_over_indented_leading_blank_line_is_rejected(self):
        workflow = "      - run: |\n            \n          echo a\n"
        with self.assertRaises(ValueError):
            parse(workflow)

    def test_baseline_extends_the_last_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            workflow = Path(tmp) / "self-checks.yml"
            workflow.write_text(HEAD + "      - run: |\n"
                                "          check_records_append_only.py\n")
            with mock.patch.object(run_self_checks, "WORKFLOW", workflow), \
                    mock.patch.object(run_self_checks, "local_baseline",
                                      return_value="abc123"), \
                    mock.patch.dict("os.environ", {"GITHUB_EVENT_NAME": ""}), \
                    mock.patch.object(subprocess, "run") as run, \
                    contextlib.redirect_stdout(io.StringIO()):
                run.return_value.returncode = 0
                self.assertEqual(run_self_checks.main(), 0)
        self.assertEqual(run.call_args.args[0][-1],
                         "check_records_append_only.py --baseline abc123")

    def run_main(self, text):
        """Exit status of main() on `text`, and the scripts it would run."""
        with tempfile.TemporaryDirectory() as tmp:
            workflow = Path(tmp) / "self-checks.yml"
            workflow.write_text(text)
            with mock.patch.object(run_self_checks, "WORKFLOW", workflow), \
                    mock.patch.object(subprocess, "run") as run, \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                run.return_value.returncode = 0
                status = run_self_checks.main()
        return status, [c.args[0][-1] for c in run.call_args_list]

    def assert_main_rejects(self, items, head=HEAD):
        self.assertEqual(self.run_main(head + items), (2, []))

    def test_every_job_is_read_or_rejected(self):
        first = HEAD + "      - run: exit 0\n  other:\n"
        second = "      - run: exit 1\n"
        self.assertEqual(list(steps(first + "    steps:\n" + second)),
                         [("(unnamed)", "exit 0"), ("(unnamed)", "exit 1")])
        for key in ('    "steps":\n', "    steps :\n", "    'steps':\n",
                    "    ? steps\n    :\n"):
            with self.subTest(key=key):
                self.assert_main_rejects(key + second, head=first)
        for job in ('  "b":\n    steps:\n' + second,
                    "  b: {steps: [{run: exit 1}]}\n",
                    "  b:\n    runs-on: x\n"):
            with self.subTest(job=job):
                self.assert_main_rejects(job, head=HEAD + "      - run: exit 0\n")

    def test_steps_text_outside_a_job_list_is_not_a_list(self):
        workflow = (
            "env:\n  SUMMARY: |\n    steps: package validation\n"
            "jobs:\n  check:\n"
            "    env:\n      SUMMARY: |\n        steps: package validation\n"
            "    needs:\n    - a\n"
            "    steps:\n      - run: echo a\n"
            "  reused:\n    uses: ./x.yml\n")
        self.assertEqual(list(steps(workflow)), [("(unnamed)", "echo a")])

    def test_list_aligned_with_its_key(self):
        workflow = ("    - run: |\n        echo a\n"
                    "    - run: exit 0\n"
                    "    timeout-minutes: 5\n")
        self.assertEqual(parse(workflow), [
            ("(unnamed)", "echo a\n"), ("(unnamed)", "exit 0")])
        self.assert_main_rejects("    - run: |\n          echo a\n    exit 1\n")

    def test_guarded_step_text_is_not_validated(self):
        for value in ("'echo skipped'", "echo a: b", ">\n          echo a",
                      "echo a\n          && exit 1",
                      "\n          |\n            exit 1"):
            guard = "if: github.event_name == 'push'"
            for first, second in ((guard, f"run: {value}"),
                                  (f"run: {value}", guard)):
                with self.subTest(value=value, first=first):
                    self.assertEqual(self.run_main(
                        f"{HEAD}      - run: exit 0\n"
                        f"      - {first}\n        {second}\n"),
                        (0, ["exit 0"]))

    def test_partial_dedent_is_rejected(self):
        for stray in ("       exit 1\n", "     exit 1\n",
                      "    exit 1\n", "exit 1\n",
                      "      # note\n           exit 1\n"):
            with self.subTest(stray=stray):
                self.assert_main_rejects(
                    "      - name: Check\n        run: |\n"
                    "            echo running\n" + stray)

    def test_sibling_keys_and_comments_end_a_block(self):
        self.assertEqual(parse("      - run: |\n            echo a\n"
                               "          # note\n        env:\n          A: b\n"),
                         [("(unnamed)", "echo a\n")])

    def test_only_spaces_and_tabs_are_trimmed_from_a_command(self):
        self.assertEqual(parse("      - run: test x = x\u00a0 \t\n"),
                         [("(unnamed)", "test x = x\u00a0")])

    def test_values_that_yaml_would_rewrite_are_rejected(self):
        for value in ("\n          |\n            exit 1",  # header below key
                      "\n          exit 1",
                      "echo a\n          && exit 1",       # folded
                      '"exit 1"', "echo 'a #b'", "echo a: b"):
            with self.subTest(value=value):
                self.assert_main_rejects(
                    f"      - name: Check\n        run: {value}\n")

    def test_unrecognized_step_lines_are_rejected(self):
        for items in ("      - name: a\n          run: exit 1\n",
                      "      - name: no command\n",
                      "      - run: echo a\n        run: exit 1\n",
                      "      - {run: exit 1}\n"):
            with self.subTest(items=items):
                self.assert_main_rejects(items)

    def test_unsupported_block_headers_are_rejected(self):
        for header in (">", ">-", "|+", "|2", "| # note"):
            with self.subTest(header=header), self.assertRaises(ValueError):
                parse(f"      - run: {header}\n          echo a\n")


if __name__ == "__main__":
    unittest.main()
