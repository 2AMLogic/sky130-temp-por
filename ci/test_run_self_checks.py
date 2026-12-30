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
        self.assertEqual(list(steps(workflow)), [
            ("Check config", "cat <<'CONFIG'\nif: enabled\n"
                             "- if: enabled\nCONFIG\nexit 1\n"),
            ("nested keys", "echo other"),
        ])

    def test_final_newline_follows_chomping(self):
        for header, script in (("|", "true\\\n"), ("|-", "true\\")):
            with self.subTest(header=header):
                workflow = f"      - run: {header}\n          true\\\n\n"
                self.assertEqual(list(steps(workflow)), [("(unnamed)", script)])

    def test_final_newline_needs_a_line_break_in_the_file(self):
        for header in ("|", "|-"):
            with self.subTest(header=header):
                workflow = f"      - run: {header}\n          true\\"
                self.assertEqual(list(steps(workflow)),
                                 [("(unnamed)", "true\\")])

    def test_break_before_the_next_step_is_kept(self):
        workflow = "      - run: |\n          echo a\n      - run: echo b\n"
        self.assertEqual(list(steps(workflow)), [
            ("(unnamed)", "echo a\n"), ("(unnamed)", "echo b")])

    def test_tab_line_sets_the_indentation(self):
        workflow = ("      - run: |\n"
                    "          \t\n"
                    "            echo running\n"
                    "          exit 1\n")
        self.assertEqual(list(steps(workflow)), [
            ("(unnamed)", "\t\n  echo running\nexit 1\n")])

    def test_over_indented_leading_blank_line_is_rejected(self):
        workflow = "      - run: |\n            \n          echo a\n"
        with self.assertRaises(ValueError):
            list(steps(workflow))

    def test_baseline_extends_the_last_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            workflow = Path(tmp) / "self-checks.yml"
            workflow.write_text("      - run: |\n"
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

    def test_unsupported_block_headers_are_rejected(self):
        for header in (">", ">-", "|+", "|2", "| # note"):
            with self.subTest(header=header), self.assertRaises(ValueError):
                list(steps(f"      - run: {header}\n          echo a\n"))


if __name__ == "__main__":
    unittest.main()
