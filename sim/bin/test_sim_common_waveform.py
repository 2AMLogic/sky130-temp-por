#!/usr/bin/env python3
"""Parity tests for the shared waveform primitives (issue #170). Stdlib only, no SPICE.

The ``_ref_*`` functions are frozen copies of the pre-consolidation checker
implementations (ramp: t > 0 / LOW-initial; brown-out: t_from / init_high).

Run: python3 -I sim/bin/test_sim_common_waveform.py
"""
from __future__ import annotations

import gzip
import hashlib
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_common as sc  # noqa: E402


def _ref_cross(t0, y0, t1, y1, level):
    if y1 == y0:
        return t1
    return t0 + (level - y0) * (t1 - t0) / (y1 - y0)


def _ref_crossings(t, y, level, direction, t_from=0.0):
    out = []
    for i in range(1, len(t)):
        if t[i] <= t_from:
            continue
        a, b = y[i - 1], y[i]
        if direction == "rise" and a < level <= b:
            out.append(_ref_cross(t[i - 1], a, t[i], b, level))
        elif direction == "fall" and a > level >= b:
            out.append(_ref_cross(t[i - 1], a, t[i], b, level))
    return out


def _ref_schmitt(t, y, lo, hi, init_high, t_from):
    state = init_high
    rises, falls = [], []
    for i in range(1, len(t)):
        if t[i] <= t_from:
            continue
        a, b = y[i - 1], y[i]
        if not state and b >= hi:
            rises.append(_ref_cross(t[i - 1], a, t[i], b, hi) if a < hi else t[i])
            state = True
        elif state and b <= lo:
            falls.append(_ref_cross(t[i - 1], a, t[i], b, lo) if a > lo else t[i])
            state = False
    return rises, falls


def _ref_interp_at(t, y, when):
    if when <= t[0]:
        return y[0]
    if when >= t[-1]:
        return y[-1]
    for k in range(len(t) - 1):
        if t[k] <= when < t[k + 1]:
            lo, hi = k, k + 1
            break
    return y[lo] + (when - t[lo]) * (y[hi] - y[lo]) / (t[hi] - t[lo]) if t[hi] != t[lo] else y[hi]


T = [-1.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
Y = [0.0, 0.0, 1.0, 2.0, 2.0, 2.0, 0.5, 0.0]  # flat head, ramp, flat plateau, fall


class CrossingsTest(unittest.TestCase):
    def test_known_values(self):
        self.assertEqual(sc.crossings(T, Y, 1.5, "rise"), [1.5])
        self.assertEqual(sc.crossings(T, Y, 1.0, "fall"), [4.0 + (1.0 - 2.0) / (0.5 - 2.0)])

    def test_default_excludes_t_le_zero(self):
        # the sample at t == 0 is skipped; the rise happens later so crossing at 1.5 only
        self.assertEqual(sc.crossings([0.0, 0.0, 1.0], [0.0, 1.0, 1.0], 0.5, "rise"), [])
        self.assertEqual(sc.crossings([-1.0, 1.0], [0.0, 1.0], 0.5, "rise"), [0.0])

    def test_nonzero_t_from_boundary_strict(self):
        # segment ending exactly at t_from is skipped; next segment kept
        self.assertEqual(sc.crossings(T, Y, 1.5, "rise", 3.0), [])
        self.assertEqual(sc.crossings(T, Y, 1.5, "rise", 1.0), [1.5])
        self.assertEqual(sc.crossings(T, Y, 1.5, "rise", 2.0), [])

    def test_level_on_sample_and_flat(self):
        self.assertEqual(sc.crossings(T, Y, 2.0, "rise"), [2.0])  # b == level, a < level
        self.assertEqual(sc.crossings(T, Y, 2.0, "fall"), [])  # a > level required
        self.assertEqual(sc.interp_cross(0.0, 1.0, 2.0, 1.0, 1.0), 2.0)  # flat -> t1

    def test_parity_random(self):
        rng = random.Random(170)
        for _ in range(300):
            n = rng.randint(2, 12)
            t = sorted(rng.choice([-1.0, 0.0, 0.5, 1.0, 2.0, 3.0, 4.0]) + k * 1e-3 * rng.randint(0, 1) for k in range(n))
            y = [rng.choice([0.0, 0.5, 1.0, 1.5, 2.0]) for _ in range(n)]
            for lvl in (0.5, 1.0, 1.5):
                for d in ("rise", "fall"):
                    for tf in (0.0, 0.5, 1.0, 2.5):
                        self.assertEqual(sc.crossings(t, y, lvl, d, tf), _ref_crossings(t, y, lvl, d, tf))
                    self.assertEqual(sc.crossings(t, y, lvl, d), _ref_crossings(t, y, lvl, d, 0.0))


class InterpAtTest(unittest.TestCase):
    def test_boundaries_and_flat(self):
        self.assertEqual(sc.interp_at(T, Y, -5.0), Y[0])
        self.assertEqual(sc.interp_at(T, Y, T[0]), Y[0])
        self.assertEqual(sc.interp_at(T, Y, T[-1]), Y[-1])
        self.assertEqual(sc.interp_at(T, Y, 99.0), Y[-1])
        self.assertEqual(sc.interp_at(T, Y, 3.5), 2.0)  # flat segment
        self.assertEqual(sc.interp_at(T, Y, 1.5), 1.5)
        self.assertEqual(sc.interp_at(T, Y, 2.0), 2.0)  # exactly on an interior sample

    def test_duplicate_time_step(self):
        t, y = [0.0, 1.0, 1.0, 2.0], [0.0, 0.0, 5.0, 5.0]
        for w in (0.5, 1.0, 1.5):
            self.assertEqual(sc.interp_at(t, y, w), _ref_interp_at(t, y, w) if w != 1.0 else sc.interp_at(t, y, w))
        self.assertEqual(sc.interp_at(t, y, 1.0), 5.0)

    def test_parity_grid(self):
        for k in range(-20, 80):
            w = k * 0.1
            self.assertEqual(sc.interp_at(T, Y, w), _ref_interp_at(T, Y, w))


class SchmittTest(unittest.TestCase):
    def test_default_is_low_initial_t_gt_zero(self):
        self.assertEqual(sc.schmitt(T, Y, 0.4, 1.6), _ref_schmitt(T, Y, 0.4, 1.6, False, 0.0))
        r, f = sc.schmitt(T, Y, 0.4, 1.6)
        self.assertEqual(r, [1.6])
        self.assertAlmostEqual(f[0], 5.2)  # 0.5 -> 0.0 crosses 0.4 at 5.2
        self.assertEqual(len(f), 1)

    def test_init_high_first_event_is_fall(self):
        r, f = sc.schmitt(T, Y, 0.4, 1.6, True, 0.0)
        self.assertEqual(r, [])
        self.assertEqual(len(f), 1)

    def test_init_low_vs_high_differ_on_high_start(self):
        t, y = [0.0, 1.0, 2.0, 3.0], [2.0, 2.0, 0.0, 2.0]
        self.assertEqual(sc.schmitt(t, y, 0.5, 1.5, False, 0.0)[0], [1.0, 2.75])  # a >= hi -> t[i]; re-arms after fall
        r, f = sc.schmitt(t, y, 0.5, 1.5, True, 0.0)
        self.assertEqual((len(r), len(f)), (1, 1))

    def test_nonzero_t_from(self):
        r, f = sc.schmitt(T, Y, 0.4, 1.6, True, 4.0)
        self.assertEqual((r, len(f)), ([], 1))
        self.assertEqual(sc.schmitt(T, Y, 0.4, 1.6, False, 5.0), ([], []))

    def test_parity_random(self):
        rng = random.Random(171)
        for _ in range(400):
            n = rng.randint(2, 14)
            t = sorted(rng.choice([-1.0, 0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0]) for _ in range(n))
            y = [rng.choice([0.0, 0.3, 1.0, 1.7, 2.0]) for _ in range(n)]
            for ih in (False, True):
                for tf in (0.0, 0.5, 2.0, 3.5):
                    self.assertEqual(sc.schmitt(t, y, 0.4, 1.6, ih, tf), _ref_schmitt(t, y, 0.4, 1.6, ih, tf))
            self.assertEqual(sc.schmitt(t, y, 0.4, 1.6), _ref_schmitt(t, y, 0.4, 1.6, False, 0.0))


class WriteGzRowsTest(unittest.TestCase):
    def test_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sub" / "x.csv.gz"
            sc.write_gz_rows(p, "# h", [[0.0, 1.23456789], [1e-3, 2.0]])
            with gzip.open(p, "rt") as fh:
                self.assertEqual(fh.read(), "# h\n0,1.23457\n0.001,2\n")


def _ref_write_wave_fixture_gz(path, doc):
    """Frozen copy of write_wave_fixture() as it stood before the suffix dispatch
    (ea999aa7..f8c1f3ca): gzip-only.  The brown-out and glitch fixtures committed
    under sim/*/selftest/ were written by this, so the gzip branch must keep
    reproducing its bytes exactly or those fixtures move."""
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(json.dumps(doc, separators=(",", ":")).encode())


def _ref_decimate(cols, keep_dt, thresholds):
    """Frozen selection semantics of the pre-consolidation write_trace loop (pre-1e17ab35):
    keep the first and last sample, plus any sample whose dt from the last kept row is
    >= keep_dt or whose threshold column moved by >= its threshold.  n == 0 -> no rows,
    n == 1 -> that one row exactly once (the old call sites wrote header-only / one-row
    traces and never duplicated the sole sample)."""
    n = len(cols[0])
    if n == 0:
        return []
    trig = [(k, th) for k, th in enumerate(thresholds) if k and th is not None]
    rows = [[c[0] for c in cols]]
    last = rows[0]
    for i in range(1, n - 1):
        cur = [c[i] for c in cols]
        if cur[0] - last[0] >= keep_dt or any(abs(cur[k] - last[k]) >= th for k, th in trig):
            rows.append(cur)
            last = cur
    if n > 1:
        rows.append([c[n - 1] for c in cols])
    return rows


class DecimateTest(unittest.TestCase):
    """decimate() contract: short waves keep the old per-call-site behavior (n == 0 -> [],
    n == 1 -> one row, never the double-append the loop form produced), n >= 2 stays
    first+last+change-triggered (issue #341 review)."""

    def test_edge_lengths(self):
        cols = [[0.0, 1e-3, 2e-3], [0.0, 1.0, 2.0], [3.3, 3.3, 1.1]]
        self.assertEqual(sc.decimate([[], [], []], 0.2e-3, [None, 0.002, 0.002]), [])
        single = [[0.0], [1.0], [3.3]]
        self.assertEqual(sc.decimate(single, 0.2e-3, [None, 0.002, 0.002]), [[0.0, 1.0, 3.3]])
        self.assertEqual(sc.decimate(cols, 1.0, [None, None, None]),
                         [[0.0, 0.0, 3.3], [2e-3, 2.0, 1.1]])

    def test_keep_at_and_threshold_move(self):
        cols = [[0.0, 1e-4, 2e-4, 3e-4], [0.0, 0.0, 1.0, 1.0]]
        self.assertEqual(sc.decimate(cols, 1.0, [None, None], keep_at=lambda t: t >= 2e-4),
                         [[0.0, 0.0], [2e-4, 1.0], [3e-4, 1.0]])
        self.assertEqual(sc.decimate(cols, 1.0, [None, 0.5]),
                         [[0.0, 0.0], [2e-4, 1.0], [3e-4, 1.0]])

    def test_parity_random(self):
        rng = random.Random(341)
        for _ in range(300):
            n = rng.randint(0, 400)
            dt = rng.choice([1e-5, 0.2e-3, 5e-4, 1e-3])
            t = [k * dt * rng.choice([0.0, 0.5, 1.0]) for k in range(n)]
            cols = [t] + [[rng.choice([0.0, 0.5, 1.0, 3.3]) for _ in range(n)] for _ in range(rng.randint(1, 4))]
            th = [None] + [rng.choice([None, 0.002, 0.5]) for _ in range(len(cols) - 1)]
            self.assertEqual(sc.decimate(cols, 0.2e-3, th), _ref_decimate(cols, 0.2e-3, th))


DOC = {"plotname": "Synthetic (controlled) -- test", "stimulus": {"vf": 3.3},
       "variables": [{"index": 0, "name": "time"}, {"index": 1, "name": "V(VDD)"}],
       "points": [[0.0, 0.0], [1e-06, 1.5], [2e-06, 3.3]]}
COMPACT = json.dumps(DOC, separators=(",", ":")).encode()


class WriteWaveFixtureTest(unittest.TestCase):
    """write_wave_fixture() dispatches on the `.gz` suffix exactly as load_wave() does."""

    def test_plain_suffix_is_compact_json_with_no_trailing_newline(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.wave.json"
            sc.write_wave_fixture(p, DOC)
            self.assertEqual(p.read_bytes(), COMPACT)
            self.assertFalse(p.read_bytes().endswith(b"\n"))

    def test_gz_suffix_is_gzip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.wave.json.gz"
            sc.write_wave_fixture(p, DOC)
            self.assertEqual(p.read_bytes()[:2], b"\x1f\x8b")
            with gzip.open(p, "rb") as fh:
                self.assertEqual(fh.read(), COMPACT)

    def test_gz_branch_is_byte_identical_to_the_frozen_gzip_only_writer(self):
        # Locks the committed brown-out / glitch fixtures in place.  Both writers
        # get the SAME basename: GzipFile(fileobj=...) stores fileobj.name in the
        # gzip header, so a fixture's bytes are a function of its name as well as
        # its content.
        with tempfile.TemporaryDirectory() as d:
            now, ref = Path(d) / "now" / "x.wave.json.gz", Path(d) / "ref" / "x.wave.json.gz"
            for q in (now, ref):
                q.parent.mkdir()
            sc.write_wave_fixture(now, DOC)
            _ref_write_wave_fixture_gz(ref, DOC)
            self.assertEqual(now.read_bytes(), ref.read_bytes())

    def test_both_branches_are_deterministic_across_runs(self):
        # mtime=0 in the gzip header; no clock or dict reordering in either branch.
        # Same basename in two directories, for the header reason above.
        with tempfile.TemporaryDirectory() as d:
            for suffix in (".wave.json", ".wave.json.gz"):
                a, b = Path(d) / "a" / f"x{suffix}", Path(d) / "b" / f"x{suffix}"
                for q in (a, b):
                    q.parent.mkdir(exist_ok=True)
                sc.write_wave_fixture(a, DOC)
                sc.write_wave_fixture(b, DOC)
                self.assertEqual(a.read_bytes(), b.read_bytes(), suffix)

    def test_both_branches_round_trip_through_load_wave(self):
        with tempfile.TemporaryDirectory() as d:
            for suffix in (".wave.json", ".wave.json.gz"):
                p = Path(d) / f"x{suffix}"
                sc.write_wave_fixture(p, DOC)
                self.assertEqual(sc.load_wave(p), {"time": [0.0, 1e-06, 2e-06], "v(vdd)": [0.0, 1.5, 3.3]}, suffix)


def _raw_cols(seed=7, n=1500, nv=5):
    """A non-uniform transient: time steps alternate short/long, the vectors are mixed-case names."""
    rng = random.Random(seed)
    names = ["time", "i(BVDD)", "v(vdd)", "v(xdut.por_raw)", "i(v.xdut.vstemp)"]
    cols = {nm: [] for nm in names}
    t = 0.0
    for k in range(n):
        cols["time"].append(t)
        cols["i(BVDD)"].append(-2e-5 * (1 + 1e-3 * rng.random()))
        cols["v(vdd)"].append(min(3.3, 1e4 * t))
        cols["v(xdut.por_raw)"].append(3.3 if t > 1e-3 else 0.0)
        cols["i(v.xdut.vstemp)"].append(-9e-6 * (1 + 1e-9 * k))
        t += 1e-7 if k % 3 else 2.5e-6
    return cols


def _doc(cols):
    names = list(cols)
    return {"plotname": "Transient Analysis", "variables": [{"index": i, "name": nm, "type": "time" if i == 0 else "x"} for i, nm in enumerate(names)],
            "points": [[cols[nm][k] for nm in names] for k in range(len(cols["time"]))]}


class RawReaderTest(unittest.TestCase):
    """raw_header() / iter_raw_batches() are the streaming twin of load_wave() over an ASCII rawfile."""

    def _stream(self, path, **kw):
        cols = None
        got = []
        for n, vals in sc.iter_raw_batches(path, **kw):
            self.assertGreaterEqual(n, 1)
            got.append((n, vals))
        return got

    def test_header(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "w.raw"
            cols = _raw_cols(n=1500)
            sc.write_raw_fixture(p, cols)
            names, npts = sc.raw_header(p)
            self.assertEqual(names, [nm.lower() for nm in cols])
            self.assertEqual(npts, 1500)

    def test_batches_reassemble_to_exactly_load_wave_of_the_json_twin(self):
        # whatever the batch size, the streamed values are the JSON's doubles, in order
        with tempfile.TemporaryDirectory() as d:
            p, j = Path(d) / "w.raw", Path(d) / "w.json"
            cols = _raw_cols()
            sc.write_raw_fixture(p, cols)
            sc.write_wave_fixture(j, _doc(cols))
            want = sc.load_wave(j)
            names = [nm.lower() for nm in cols]
            for bp in (1, 7, 250, 2048, 5000):
                flat = []
                for n, vals in self._stream(p, batch_points=bp):
                    self.assertEqual(len(vals), n * len(names))
                    flat.extend(vals)
                got = {nm: flat[i::len(names)] for i, nm in enumerate(names)}
                self.assertEqual(got, want, bp)

    def test_hasher_sees_every_byte_of_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "w.raw"
            sc.write_raw_fixture(p, _raw_cols())
            h = hashlib.sha256()
            list(self._stream(p, batch_points=13, hasher=h))
            self.assertEqual(h.hexdigest(), hashlib.sha256(p.read_bytes()).hexdigest())

    def test_columns_keep_the_scale_and_only_the_named_vectors(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "w.raw"
            cols = _raw_cols()
            sc.write_raw_fixture(p, cols)
            flat = []
            for n, vals in self._stream(p, batch_points=64, columns=[4, 2, 999, 0]):
                flat.extend(vals)
            got = {"time": flat[0::3], "v(vdd)": flat[1::3], "i(v.xdut.vstemp)": flat[2::3]}
            want = {nm.lower(): v for nm, v in cols.items() if nm.lower() in got}
            self.assertEqual(got, want)

    def test_non_numeric_token_is_a_value_error_naming_the_vector(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "w.raw"
            sc.write_raw_fixture(p, _raw_cols(n=12))
            lines = p.read_text().split("\n")
            lines[lines.index("Values:") + 4] = "\tabc"  # the first point's v(xdut.por_raw) value line
            p.write_text("\n".join(lines))
            with self.assertRaisesRegex(ValueError, r"malformed waveform row 0: non-numeric value b'abc' for v\(xdut\.por_raw\)"):
                list(self._stream(p))

    def test_non_finite_sample_is_an_invalid_input_value_error(self):
        with tempfile.TemporaryDirectory() as d:
            for tok in ("nan", "inf", "-inf", "NaN"):
                p = Path(d) / f"w-{tok}.raw"
                cols = _raw_cols(n=12)
                sc.write_raw_fixture(p, cols)
                lines = p.read_text().split("\n")
                lines[lines.index("Values:") + 3] = f"\t{tok}"  # the first point's v(vdd) value line
                p.write_text("\n".join(lines))
                with self.assertRaisesRegex(ValueError, "invalid input: non-finite or non-numeric sample"):
                    list(self._stream(p))

    def test_non_finite_spellings_and_an_overflowing_exponent_are_invalid_input(self):
        with tempfile.TemporaryDirectory() as d:
            for tok in ("nan", "inf", "-inf", "NaN", "Infinity", "1e999"):  # the last parses to inf, no "inf" in the text
                p = Path(d) / "w.raw"
                sc.write_raw_fixture(p, _raw_cols(n=12))
                lines = p.read_text().split("\n")
                lines[lines.index("Values:") + 3] = f"\t{tok}"  # the first point's v(vdd) value line
                p.write_text("\n".join(lines))
                with self.assertRaisesRegex(ValueError, "invalid input: non-finite or non-numeric sample"):
                    list(self._stream(p))

    @staticmethod
    def _cut(p, point, col):
        """Remove the ``col`` value line of ``point`` (the fixture ends every point with a blank line)."""
        lines = p.read_text().split("\n")
        del lines[lines.index("Values:") + 1 + point * 6 + col]
        p.write_text("\n".join(lines))

    def test_short_point_is_refused_wherever_it_sits(self):
        with tempfile.TemporaryDirectory() as d:
            for bp in (2, 2048):  # inside a batch that two later points would otherwise complete, or the first
                p = Path(d) / f"w-{bp}.raw"
                sc.write_raw_fixture(p, _raw_cols(n=60))
                self._cut(p, point=2, col=1)
                with self.assertRaisesRegex(ValueError, r"malformed waveform row 2: 4 value\(s\) for 5 variables"):
                    list(self._stream(p, batch_points=bp))

    def test_point_without_its_scale_line_is_a_value_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "w.raw"
            sc.write_raw_fixture(p, _raw_cols(n=12))
            self._cut(p, point=3, col=0)  # the fourth point's first line
            with self.assertRaisesRegex(ValueError, "malformed waveform row 3: a point does not start with the scale time"):
                list(self._stream(p))

    def test_truncated_point_is_a_value_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "w.raw"
            sc.write_raw_fixture(p, _raw_cols(n=12))
            lines = p.read_text().split("\n")
            del lines[lines.index("Values:") + 8]  # drop one value line of the first point
            p.write_text("\n".join(lines))
            with self.assertRaisesRegex(ValueError, "malformed waveform"):
                list(self._stream(p))

    def test_header_without_values_or_with_too_few_names_is_a_value_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "w.raw"
            p.write_text("Title: x\nNo. Variables: 2\nNo. Points: 1\nVariables:\n\t0\ttime\ttime\n")
            with self.assertRaisesRegex(ValueError, "malformed rawfile header"):  # fewer names than No. Variables
                sc.raw_header(p)
            p.write_text("Title: x\nNo. Variables: 1\nNo. Points: 1\nVariables:\n\t0\ttime\ttime\n")
            self.assertEqual(sc.raw_header(p), (["time"], 1))
            with self.assertRaisesRegex(ValueError, "malformed rawfile: no Values section"):
                list(sc.iter_raw_batches(p))


    def test_crlf_rawfile_streams_with_bounded_memory_and_matches_lf(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            lf, crlf = Path(d) / "lf.raw", Path(d) / "crlf.raw"
            sc.write_raw_fixture(lf, _raw_cols(n=1500))
            crlf.write_bytes(lf.read_bytes().replace(b"\n", b"\r\n"))
            self.assertEqual(sc.raw_header(crlf), sc.raw_header(lf))
            h = hashlib.sha256()
            self.assertEqual(self._stream(crlf, hasher=h, batch_points=64), self._stream(lf, batch_points=64))
            self.assertEqual(h.hexdigest(), hashlib.sha256(crlf.read_bytes()).hexdigest())
            # the body offset the one header parser reports is just past the CRLF `Values:` line
            raw = crlf.read_bytes()
            with open(crlf, "rb") as fh:
                _, _, body = sc._scan_raw_header(fh)
            self.assertEqual(body, raw.index(b"Values:\r\n") + len(b"Values:\r\n"))

    def test_rawfile_without_values_line_is_refused_for_both_endings(self):
        with tempfile.TemporaryDirectory() as d:
            for eol in ("\n", "\r\n"):
                p = Path(d) / "w.raw"
                p.write_bytes(eol.join(["Title: x", "No. Variables: 1", "No. Points: 1", "Variables:", "\t0\ttime\ttime", ""]).encode())
                with self.assertRaisesRegex(ValueError, "no Values section"):
                    list(sc.iter_raw_batches(p))


if __name__ == "__main__":
    unittest.main()
