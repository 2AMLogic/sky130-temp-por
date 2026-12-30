#!/usr/bin/env python3
"""The local self-check wrapper must run the same shell text CI runs.

Stdlib only. Expected strings are what a YAML parser yields for the fixture,
less trailing newlines.
"""
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github" / "scripts"))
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
                        "after a blank line\nEND"),
            ("strip chomping, then a sibling key",
             "if true; then\n    echo nested\nfi"),
            ("(unnamed)", "echo unnamed"),
            ("inline", "echo inline"),
        ])

    def test_heredoc_output(self):
        _, script = next(steps(WORKFLOW))
        out = subprocess.run(["bash", "-e", "-c", script], check=True,
                             capture_output=True, text=True).stdout
        self.assertEqual(out, "  two leading spaces\n\nafter a blank line\n")

    def test_unsupported_block_headers_are_rejected(self):
        for header in (">", ">-", "|+", "|2", "| # note"):
            with self.subTest(header=header), self.assertRaises(ValueError):
                list(steps(f"      - run: {header}\n          echo a\n"))


if __name__ == "__main__":
    unittest.main()
