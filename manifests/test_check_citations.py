#!/usr/bin/env python3
"""Tests for `manifests/check-citations.py` (issues #299, #303). Stdlib only, no klt.

The script re-hashes the committed artifacts a cited evidence envelope
recorded a sha256 for, closing the one rot path the graded chain cannot
see: `klt signoff --manifest` compares a citation against the hash the
envelope *recorded*, never against the file on disk, so a layout or netlist
that changes without its envelope being re-rendered leaves the manifest,
the pin and the byte-compared report all green.

Two citation shapes are in scope, and both resolve their artifacts against
the **envelope's own directory**:

- a `klt drc` / `klt extract` envelope's top-level `file` against
  `provenance.input.content_hash`;
- a `klt lvs` envelope's `layout` / `reference` netlists against
  `environment.layout_sha256` / `reference_sha256` — the only machine
  freshness gate an LVS citation has when the manifest does not pin it
  (items 4 and 11 carry no `content_hash` for `lvs.json`).

Two shapes of indirection above those hashes are walked (#302), and both
are checked here because getting either wrong is silent:

- an item's `evidence` entry is either one citation object or a **list** of
  them (item 11 cites `erc.json` and `lvs.json` together);
- an envelope's `file` is either a plain string relative to the envelope's
  own directory (`drc.json`) or the schema-2 object
  `{"path": ..., "scope": "repo"}` whose `path` is repo-root-relative
  (`erc.json`).

An entry, citation or `file` form the checker cannot resolve is an
`UNMAPPABLE` failure, not a skip. That rule is about those repo-controlled
*shapes* only — a readable envelope with no recognized hash shape still
counts zero and stays green, which is what `UnmappedEnvelopeTest` pins.

The manifest's own `content_hash` pin is checked as well (#389): it must
equal the envelope's `provenance.input.content_hash`, under a third label,
`MISPINNED` (`ManifestPinTest`).

`klt signoff --attest` envelopes are deliberately **out** of scope since
#303: items 1, 9 and 10 mark their toolchain-bound commands
`"local_only": true`, so `klt signoff --attest N ... --check` now runs
unconditionally in CI — skipping only the command, never the file hashes —
and its gate is a strict superset of the per-file re-hash #299 added here.
`test_attestation_envelope_is_not_rehashed_here` pins that boundary so the
branch is not quietly reintroduced alongside klt's own check.

Run: python3 -I manifests/test_check_citations.py
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_MODULE_PATH = Path(__file__).resolve().parent / "check-citations.py"

# The script's filename is not a Python identifier, so it is loaded by path
# rather than imported. Tests exercise main() in-process so they can assert
# on the exact STALE text, not merely on the exit status.
_spec = importlib.util.spec_from_file_location("check_citations", _MODULE_PATH)
cc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cc)

MANIFEST = "manifests/test-manifest.json"
DRC = "layout/temp_por_top/drc.json"
LVS = "layout/temp_por_top/lvs.json"
ERC = "layout/temp_por_top/erc.json"
GDS = "layout/temp_por_top/temp_por_top.gds"


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


@contextlib.contextmanager
def _repo(files: dict, evidence: dict):
    """A temp repo root, made the process cwd, holding `files` and a manifest.

    `files` maps repo-relative paths to bytes (JSON payloads are passed as
    already-encoded bytes); `evidence` is the manifest's evidence map.
    """
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        payload = dict(files)
        payload[MANIFEST] = json.dumps(
            {"kind": "block-manifest", "block": "test",
             "evidence": evidence}, indent=2).encode()
        for rel, data in payload.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        os.chdir(root)
        try:
            yield root
        finally:
            os.chdir(previous)


def _run() -> tuple:
    """main() against the temp repo's manifest; returns (rc, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    saved_out, saved_err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = out, err
    try:
        rc = cc.main(["check-citations.py", MANIFEST])
    finally:
        sys.stdout, sys.stderr = saved_out, saved_err
    return rc, out.getvalue(), err.getvalue()


def _drc_envelope(gds: bytes) -> bytes:
    return json.dumps({"schema_version": 1, "status": "clean",
                       "file": "temp_por_top.gds",
                       "provenance": {"input": {"content_hash": _sha(gds)}}}).encode()


def _lvs_envelope(layout: bytes, reference: bytes) -> bytes:
    return json.dumps({
        "schema_version": 1, "status": "match",
        "layout": "temp_por_top.spice",
        "reference": "temp_por_top.ref.spice",
        "environment": {
            "layout_sha256": hashlib.sha256(layout).hexdigest(),
            "reference_sha256": hashlib.sha256(reference).hexdigest()}}).encode()


def _erc_envelope(gds: bytes, path: str = GDS) -> bytes:
    """`klt erc`'s schema-2 shape: `file` is a `{path, scope}` object.

    Unlike `drc.json`'s plain string, `path` is relative to the repo root,
    not to the envelope's directory — the distinction this file pins in
    `DictFileReferenceTest`.
    """
    return json.dumps({"schema_version": 2, "status": "not_checked",
                       "file": {"path": path, "scope": "repo"},
                       "provenance": {"input": {"content_hash": _sha(gds),
                                                "role": "layout"}}}).encode()


class DrcArtifactBranchTest(unittest.TestCase):
    """A `file` + `provenance.input.content_hash` citation (items 3, 11)."""

    def test_fresh_artifact_passes_and_is_counted(self):
        gds = b"GDS-BYTES\n"
        files = {DRC: _drc_envelope(gds),
                 "layout/temp_por_top/temp_por_top.gds": gds}
        with _repo(files, {"3": {"file": DRC}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("1 recorded artifact hash(es)", out)

    def test_redrawn_artifact_is_stale(self):
        gds = b"GDS-BYTES\n"
        files = {DRC: _drc_envelope(gds),
                 "layout/temp_por_top/temp_por_top.gds": b"REDRAWN\n"}
        with _repo(files, {"3": {"file": DRC}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("STALE", err)
        # The line names the item, the envelope, the role, both hashes and
        # the remedy — enough to act on without opening the envelope.
        self.assertIn("item 3", err)
        self.assertIn(DRC, err)
        self.assertIn("artifact", err)
        self.assertIn(_sha(gds)[len("sha256:"):], err)
        self.assertIn(hashlib.sha256(b"REDRAWN\n").hexdigest(), err)
        self.assertIn("re-render the evidence", err)

    def test_missing_artifact_is_stale_not_a_crash(self):
        files = {DRC: _drc_envelope(b"GDS-BYTES\n")}
        with _repo(files, {"3": {"file": DRC}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("STALE", err)
        self.assertIn("does not exist", err)

    def test_artifact_resolves_against_the_envelope_directory(self):
        """`file` is relative to the envelope, not to the repo root.

        Resolving it against the process cwd would look for `temp_por_top.gds`
        at the root and report a present artifact as missing.
        """
        gds = b"GDS-BYTES\n"
        files = {DRC: _drc_envelope(gds),
                 "layout/temp_por_top/temp_por_top.gds": gds}
        with _repo(files, {"3": {"file": DRC}}) as root:
            self.assertFalse((root / "temp_por_top.gds").exists())
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("1 recorded artifact hash(es)", out)


class LvsCompareBranchTest(unittest.TestCase):
    """Both halves of an unpinned LVS compare (items 4, 11)."""

    def test_both_netlists_are_counted(self):
        layout, reference = b"* layout\n", b"* reference\n"
        files = {LVS: _lvs_envelope(layout, reference),
                 "layout/temp_por_top/temp_por_top.spice": layout,
                 "layout/temp_por_top/temp_por_top.ref.spice": reference}
        with _repo(files, {"4": {"file": LVS}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("2 recorded artifact hash(es)", out)

    def test_regenerated_reference_is_stale(self):
        layout, reference = b"* layout\n", b"* reference\n"
        files = {LVS: _lvs_envelope(layout, reference),
                 "layout/temp_por_top/temp_por_top.spice": layout,
                 "layout/temp_por_top/temp_por_top.ref.spice": b"* regenerated\n"}
        with _repo(files, {"4": {"file": LVS}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("compare-reference", err)
        self.assertNotIn("compare-layout", err)

    def test_bare_hex_digest_compares_without_a_sha256_prefix(self):
        """`environment.*_sha256` records bare hex, unlike a pinned citation."""
        layout, reference = b"* layout\n", b"* reference\n"
        envelope = json.loads(_lvs_envelope(layout, reference))
        self.assertFalse(envelope["environment"]["layout_sha256"].startswith("sha256:"))
        files = {LVS: json.dumps(envelope).encode(),
                 "layout/temp_por_top/temp_por_top.spice": layout,
                 "layout/temp_por_top/temp_por_top.ref.spice": reference}
        with _repo(files, {"4": {"file": LVS}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("2 recorded artifact hash(es)", out)


class UnmappedEnvelopeTest(unittest.TestCase):
    def test_attestation_envelope_is_not_rehashed_here(self):
        """#303: `klt signoff --attest ... --check` owns attested files now.

        Items 1, 9 and 10 mark their toolchain-bound commands `local_only`,
        so CI runs `--check` for all three unconditionally and klt re-hashes
        every inventoried file itself (and diffs the pin, the check count and
        every committed outcome besides). A second, repo-owned re-hash of
        `attestation.checks[]` here would be two mechanisms for one
        behaviour, so an attested file that drifted is *not* this script's
        finding: it counts nothing and stays green.
        """
        recorded, ondisk = b"print('as attested')\n", b"print('edited since')\n"
        envelope = {
            "schema_version": 1, "kind": "generic", "status": "pass",
            "t1_item": 9, "source": "manifests/inventories/item-9.json",
            "provenance": {"input": {"content_hash": _sha(b"inventory")}},
            "attestation": {
                "producer": "klt signoff --attest",
                "hash_algorithm": "sha256-raw-bytes",
                "check_count": 1, "passed_count": 1,
                "checks": [{"check": "present", "role": "testbench",
                            "path": "sim/bin/sim_common.py", "passed": True,
                            "content_hash": _sha(recorded)}],
            },
        }
        files = {"manifests/attestations/item-9.json": json.dumps(envelope).encode(),
                 "sim/bin/sim_common.py": ondisk}
        with _repo(files, {"9": {"file": "manifests/attestations/item-9.json"}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("0 recorded artifact hash(es)", out)
        self.assertNotIn("STALE", err)

    def test_envelope_with_no_recognized_shape_is_unaffected(self):
        envelope = {"schema_version": 1, "kind": "generic", "status": "pass",
                    "summary": "hand-written, binds a path set",
                    "provenance": {"input": {"paths": ["layout/top.gds"]}}}
        files = {"manifests/attestations/item-2.json": json.dumps(envelope).encode()}
        with _repo(files, {"2": {"file": "manifests/attestations/item-2.json"}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("0 recorded artifact hash(es)", out)

    def test_half_recorded_shapes_do_not_crash(self):
        """A `file`/`layout` with no recorded hash, and a hash with no file."""
        for envelope in (
            {"schema_version": 1, "file": "temp_por_top.gds"},
            {"schema_version": 1, "provenance": {"input": {"content_hash": _sha(b"x")}}},
            {"schema_version": 1, "layout": "a.spice", "environment": {}},
            {"schema_version": 1, "environment": {"layout_sha256": "deadbeef"}},
            {"schema_version": 1, "provenance": None, "environment": None},
        ):
            files = {DRC: json.dumps(envelope).encode()}
            with _repo(files, {"3": {"file": DRC}}):
                rc, out, err = _run()
            self.assertEqual(rc, 0, "{!r}: {}".format(envelope, err))
            self.assertIn("0 recorded artifact hash(es)", out)

    def test_unreadable_envelope_fails_loudly(self):
        files = {DRC: b"{not json"}
        with _repo(files, {"3": {"file": DRC}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("cannot be read", err)
        self.assertIn(DRC, err)


class MixedEnvelopeTest(unittest.TestCase):
    def test_one_stale_line_per_drifted_artifact_across_items(self):
        """The real failure mode: several citations drift in one commit."""
        gds, layout, reference = b"GDS-BYTES\n", b"* layout\n", b"* reference\n"
        files = {DRC: _drc_envelope(gds),
                 "layout/temp_por_top/temp_por_top.gds": b"REDRAWN\n",
                 LVS: _lvs_envelope(layout, reference),
                 "layout/temp_por_top/temp_por_top.spice": b"* re-extracted\n",
                 "layout/temp_por_top/temp_por_top.ref.spice": reference}
        with _repo(files, {"3": {"file": DRC}, "4": {"file": LVS}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        lines = [ln for ln in err.splitlines() if "STALE" in ln]
        self.assertEqual(len(lines), 2, err)
        self.assertTrue(any("item 3" in ln and "artifact" in ln for ln in lines))
        self.assertTrue(any("item 4" in ln and "compare-layout" in ln for ln in lines))
        self.assertFalse(any("compare-reference" in ln for ln in lines))


class DictFileReferenceTest(unittest.TestCase):
    """A schema-2 `{"path": ..., "scope": "repo"}` top-level `file` (#302).

    `erc.json` records this form while `drc.json` records a plain string.
    Before #302 the dict form was never reached (item 11, its only user, was
    skipped whole); reaching it naively would have raised `TypeError` on
    `envelope_dir / {...}` rather than checking anything.
    """

    def test_repo_scoped_dict_file_is_counted(self):
        gds = b"GDS-BYTES\n"
        files = {ERC: _erc_envelope(gds), GDS: gds}
        with _repo(files, {"11": {"file": ERC}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("1 recorded artifact hash(es)", out)

    def test_dict_path_resolves_against_the_repo_root_not_the_envelope(self):
        """The two `file` forms resolve against different roots.

        The envelope is deliberately parked outside the artifact's directory:
        resolving `path` against the envelope's own directory would look for
        `manifests/layout/temp_por_top/temp_por_top.gds` and report a present
        artifact as missing.
        """
        gds = b"GDS-BYTES\n"
        envelope = "manifests/erc.json"
        files = {envelope: _erc_envelope(gds), GDS: gds}
        with _repo(files, {"11": {"file": envelope}}) as root:
            self.assertFalse((root / "manifests" / GDS).exists())
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("1 recorded artifact hash(es)", out)

    def test_redrawn_artifact_behind_a_dict_file_is_stale(self):
        gds = b"GDS-BYTES\n"
        files = {ERC: _erc_envelope(gds), GDS: b"REDRAWN\n"}
        with _repo(files, {"11": {"file": ERC}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("STALE", err)
        self.assertIn("item 11", err)
        self.assertIn("artifact", err)
        self.assertIn(hashlib.sha256(b"REDRAWN\n").hexdigest(), err)

    def test_external_scope_is_unmappable_not_a_crash(self):
        """`{"path": null, "scope": "external"}` names nothing committed.

        klt reports a file outside the repo this way. There is no artifact to
        re-hash, and the recorded hash says so — but the citation claimed a
        hash, so counting zero would hide it.
        """
        envelope = {"schema_version": 2, "status": "not_checked",
                    "file": {"path": None, "scope": "external"},
                    "provenance": {"input": {"content_hash": _sha(b"x")}}}
        files = {ERC: json.dumps(envelope).encode()}
        with _repo(files, {"11": {"file": ERC}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("UNMAPPABLE", err)
        self.assertIn("item 11", err)
        self.assertIn("external", err)
        self.assertNotIn("STALE", err)

    def test_dict_file_with_no_recorded_hash_counts_zero(self):
        """Half-recorded stays green, exactly as for the string form.

        No `content_hash` means no pair to compare, so the unresolvable
        `file` is never consulted: `UNMAPPABLE` is about citations that
        claimed a hash, not about every odd key in an envelope.
        """
        envelope = {"schema_version": 2,
                    "file": {"path": None, "scope": "external"}}
        files = {ERC: json.dumps(envelope).encode()}
        with _repo(files, {"11": {"file": ERC}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("0 recorded artifact hash(es)", out)


class ListValuedEvidenceEntryTest(unittest.TestCase):
    """An item whose evidence is a list of citations (item 11, #302).

    `klt signoff` accepts a list for a multi-envelope item. The checker used
    to skip any non-dict entry, so item 11 contributed 0 pairs while the
    summary line still read clean — the silent-skip failure this fixes.
    """

    def _item_11(self):
        gds, layout, reference = b"GDS-BYTES\n", b"* layout\n", b"* reference\n"
        files = {ERC: _erc_envelope(gds), GDS: gds,
                 LVS: _lvs_envelope(layout, reference),
                 "layout/temp_por_top/temp_por_top.spice": layout,
                 "layout/temp_por_top/temp_por_top.ref.spice": reference}
        return files, gds, layout, reference

    def test_every_citation_in_the_list_is_counted(self):
        files, _gds, _layout, _reference = self._item_11()
        entry = [{"file": ERC}, {"file": LVS}]
        with _repo(files, {"11": entry}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        # erc.json's artifact pair plus both halves of lvs.json's compare.
        self.assertIn("3 recorded artifact hash(es)", out)

    def test_a_stale_second_citation_is_reported(self):
        files, _gds, layout, _reference = self._item_11()
        files["layout/temp_por_top/temp_por_top.ref.spice"] = b"* regenerated\n"
        entry = [{"file": ERC}, {"file": LVS}]
        with _repo(files, {"11": entry}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        lines = [ln for ln in err.splitlines() if "STALE" in ln]
        self.assertEqual(len(lines), 1, err)
        self.assertIn("compare-reference", lines[0])
        self.assertIn(LVS, lines[0])

    def test_both_citations_are_walked_not_just_the_first(self):
        """One STALE line per drifted artifact, from both envelopes.

        A loop that stopped at the first citation — or that checked only the
        last — would report one line here, not two.
        """
        files, _gds, _layout, _reference = self._item_11()
        files[GDS] = b"REDRAWN\n"
        files["layout/temp_por_top/temp_por_top.spice"] = b"* re-extracted\n"
        entry = [{"file": ERC}, {"file": LVS}]
        with _repo(files, {"11": entry}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        lines = [ln for ln in err.splitlines() if "STALE" in ln]
        self.assertEqual(len(lines), 2, err)
        self.assertTrue(any(ERC in ln and "artifact" in ln for ln in lines))
        self.assertTrue(any(LVS in ln and "compare-layout" in ln for ln in lines))

    def test_a_single_citation_object_still_works(self):
        """The dict form is unchanged: normalization must not require a list."""
        gds = b"GDS-BYTES\n"
        files = {DRC: _drc_envelope(gds), GDS: gds}
        with _repo(files, {"3": {"file": DRC}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("1 recorded artifact hash(es)", out)


class UnmappableEntryTest(unittest.TestCase):
    """A manifest entry the checker cannot map fails loudly (#302, AC 2).

    `.loom/docs/ci-principles.md`: a check that cannot run must never look
    like one that passed. These shapes are repo-controlled and few, so
    failing is cheap and silence is not.
    """

    def test_empty_list_entry_fails_rather_than_counting_zero(self):
        gds = b"GDS-BYTES\n"
        files = {DRC: _drc_envelope(gds), GDS: gds}
        with _repo(files, {"3": {"file": DRC}, "11": []}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("UNMAPPABLE", err)
        self.assertIn("item 11", err)
        self.assertIn("empty list", err)

    def test_scalar_entry_is_unmappable(self):
        with _repo({}, {"11": DRC}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("UNMAPPABLE", err)
        self.assertIn("item 11", err)
        self.assertIn("str", err)

    def test_citation_without_a_string_file_is_unmappable(self):
        """The exact shape the old `isinstance(entry.get("file"), str)` hid."""
        with _repo({}, {"11": {"content_hash": _sha(b"x")}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("UNMAPPABLE", err)
        self.assertIn("item 11", err)
        self.assertIn("no string `file`", err)

    def test_non_dict_citation_inside_a_list_is_unmappable(self):
        gds = b"GDS-BYTES\n"
        files = {ERC: _erc_envelope(gds), GDS: gds}
        with _repo(files, {"11": [{"file": ERC}, "layout/stray.json"]}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("UNMAPPABLE", err)
        self.assertIn("item 11", err)

    def test_unmappable_is_not_reported_as_stale(self):
        """Nothing drifted, so the remedy is not "re-render the evidence"."""
        with _repo({}, {"11": 11}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertNotIn("STALE", err)
        self.assertNotIn("re-render the evidence", err)


class ManifestPinTest(unittest.TestCase):
    """The manifest's own `content_hash` pin is checked (issue #389).

    `klt signoff` grades the pin only by degrading the item to `unmet` /
    `stale_evidence`; the byte-compared report then faithfully renders the
    mis-pin, so nothing else in CI fails.
    """

    GDS_BYTES = b"GDS-BYTES\n"

    def _drc(self):
        return {DRC: _drc_envelope(self.GDS_BYTES), GDS: self.GDS_BYTES}

    def test_matching_pin_passes_and_is_counted(self):
        pin = _sha(self.GDS_BYTES)
        with _repo(self._drc(), {"3": {"file": DRC, "content_hash": pin}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("1 manifest pin(s)", out)

    def test_bare_pin_equals_prefixed_envelope_hash(self):
        pin = hashlib.sha256(self.GDS_BYTES).hexdigest()
        with _repo(self._drc(), {"3": {"file": DRC, "content_hash": pin}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 0, err)

    def test_mismatched_pin_is_mispinned_not_stale(self):
        """The #385 shape: pinned to something other than provenance.input."""
        envelope = self._drc()[DRC]
        wrong = _sha(envelope)  # the envelope's own file hash
        with _repo(self._drc(), {"9": {"file": DRC, "content_hash": wrong}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        lines = [ln for ln in err.splitlines() if "MISPINNED" in ln]
        self.assertEqual(len(lines), 1, err)
        self.assertIn("item 9", lines[0])
        self.assertIn(DRC, lines[0])
        self.assertIn(wrong[len("sha256:"):], lines[0])
        self.assertIn(_sha(self.GDS_BYTES)[len("sha256:"):], lines[0])
        self.assertNotIn("STALE", err)

    def test_pin_with_no_envelope_hash_fails_closed(self):
        envelope = json.dumps({"schema_version": 1, "status": "clean"}).encode()
        with _repo({DRC: envelope},
                   {"3": {"file": DRC, "content_hash": _sha(b"x")}}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("MISPINNED", err)
        self.assertIn("cannot be validated", err)

    def test_citation_without_a_pin_is_not_pin_checked(self):
        """LVS shape with no manifest pin stays green, though its envelope
        carries a provenance.input.content_hash (the skip keys on the pin)."""
        layout, reference = b"* layout\n", b"* reference\n"
        envelope = json.loads(_lvs_envelope(layout, reference))
        envelope["provenance"] = {"input": {"content_hash": _sha(layout)}}
        files = {LVS: json.dumps(envelope).encode(),
                 "layout/temp_por_top/temp_por_top.spice": layout,
                 "layout/temp_por_top/temp_por_top.ref.spice": reference}
        with _repo(files, {"4": {"file": LVS}}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("0 manifest pin(s)", out)

    def test_list_entry_with_one_pinned_and_one_unpinned_citation(self):
        layout, reference = b"* layout\n", b"* reference\n"
        files = {ERC: _erc_envelope(self.GDS_BYTES), GDS: self.GDS_BYTES,
                 LVS: _lvs_envelope(layout, reference),
                 "layout/temp_por_top/temp_por_top.spice": layout,
                 "layout/temp_por_top/temp_por_top.ref.spice": reference}
        entry = [{"file": ERC, "content_hash": _sha(self.GDS_BYTES)},
                 {"file": LVS}]
        with _repo(files, {"11": entry}):
            rc, out, err = _run()
        self.assertEqual(rc, 0, err)
        self.assertIn("1 manifest pin(s)", out)

    def test_mispin_in_a_list_entry_is_reported(self):
        files = {ERC: _erc_envelope(self.GDS_BYTES), GDS: self.GDS_BYTES}
        entry = [{"file": ERC, "content_hash": _sha(b"other")}]
        with _repo(files, {"11": entry}):
            rc, _out, err = _run()
        self.assertEqual(rc, 1)
        self.assertIn("MISPINNED", err)


class RealManifestTest(unittest.TestCase):
    """The committed manifest's own shapes, not a synthetic fixture."""

    # every DR-003 envelope: the bias_core check (DR-009), the sensor's two
    # EN orderings (DR-011), the POR signal path (DR-012) and the assembled
    # block (DR-013), each cited under both ratified rows
    DR003_ENVELOPES = (
        "sim/dr003-rows-startup-check/netlist-snapshots/20261203-234637-e3587f4a/batch/klt-report.json",
        ("sim/dr003-rows-temp-core-startup-check/netlist-snapshots/"
         "20261223-165349-a5fb4721/batch/klt-report.json"),
        ("sim/dr003-rows-temp-core-startup-en-delayed-check/netlist-snapshots/"
         "20261223-165349-a5fb4721/batch/klt-report.json"),
        "sim/dr003-rows-por-chain-check/netlist-snapshots/20261223-174640-91caca65/batch/klt-report.json",
        ("sim/supply-ramp-top/netlist-snapshots/"
         "20261223-171102-137b59ea-endpoints/batch/klt-report.json"),
    )

    def test_dr003_freshness_command_checks_the_preserved_netlist(self):
        root = Path(__file__).resolve().parent.parent
        inventory = json.loads((root / "manifests/inventories/item-8.json").read_text())
        manifest = json.loads((root / "manifests" / "sky130-temp-por.json").read_text())
        cited = {c["file"]: c["rows"] for c in manifest["evidence"]["5"]}
        for report in self.DR003_ENVELOPES:
            with self.subTest(report=report):
                for row in ("operating-temperature", "supply"):
                    self.assertIn(report, inventory["citations"][row])
                self.assertEqual(cited[report], ["operating-temperature", "supply"])
                argv = inventory["envelope_checks"][report]["argv"]
                self.assertEqual(argv[1:3], ["-I", "manifests/check-sim-netlist.py"])

                with tempfile.TemporaryDirectory() as tmp:
                    checkout = Path(tmp)
                    (checkout / "manifests").symlink_to(root / "manifests", target_is_directory=True)
                    snapshot = checkout / report
                    snapshot.parent.mkdir(parents=True)
                    snapshot.symlink_to(root / report)
                    netlist = snapshot.with_name("netlist.spice")
                    netlist.write_bytes((root / report).with_name("netlist.spice").read_bytes())
                    subprocess.run(argv, cwd=checkout, check=True, capture_output=True)

                    netlist.write_bytes(netlist.read_bytes() + b"\n")
                    changed = subprocess.run(argv, cwd=checkout, capture_output=True, text=True)
                    self.assertNotEqual(changed.returncode, 0)
                    self.assertIn("netlist.spice", changed.stderr)
                    netlist.unlink()
                    missing = subprocess.run(argv, cwd=checkout, capture_output=True, text=True)
                    self.assertNotEqual(missing.returncode, 0)
                    self.assertIn("netlist.spice", missing.stderr)

    def test_every_cited_envelope_has_a_freshness_command_and_vice_versa(self):
        """One `envelope_checks` entry per cited envelope: no citation without a check,
        no check without a citation (#459)."""
        root = Path(__file__).resolve().parent.parent
        inventory = json.loads((root / "manifests/inventories/item-8.json").read_text())
        cited = {e for rows in inventory["citations"].values() for e in rows}
        self.assertEqual(set(inventory["envelope_checks"]), cited)

    def test_item_11_is_a_list_and_erc_records_a_dict_file(self):
        """Pins why both branches above exist, against the real files.

        If the manifest or `klt erc`'s envelope shape ever changes, this
        fails here rather than silently making the new branches dead code.
        """
        root = Path(__file__).resolve().parent.parent
        manifest = json.loads((root / "manifests" / "sky130-temp-por.json").read_text())
        entry = manifest["evidence"]["11"]
        self.assertIsInstance(entry, list)
        self.assertEqual([c["file"] for c in entry], [ERC, LVS])
        erc = json.loads((root / ERC).read_text())
        self.assertIsInstance(erc["file"], dict)
        self.assertEqual(erc["file"]["scope"], "repo")

    def test_committed_pins_match_their_envelopes(self):
        """`main`'s six pins are checked, so the pin branch cannot go dead."""
        root = Path(__file__).resolve().parent.parent
        previous = Path.cwd()
        os.chdir(root)
        try:
            out, err = io.StringIO(), io.StringIO()
            saved = sys.stdout, sys.stderr
            sys.stdout, sys.stderr = out, err
            try:
                rc = cc.main(["check-citations.py",
                              "manifests/sky130-temp-por.json"])
            finally:
                sys.stdout, sys.stderr = saved
        finally:
            os.chdir(previous)
        self.assertEqual(rc, 0, err.getvalue())
        self.assertIn("6 manifest pin(s)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
