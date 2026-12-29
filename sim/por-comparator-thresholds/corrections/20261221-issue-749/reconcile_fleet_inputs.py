#!/usr/bin/env python3
"""Compare what each fleet job of record 999676dc was actually given with the committed plan.

Usage: reconcile_fleet_inputs.py <dir>, where <dir>/<tag>/ holds that job's
inputs/netlist.cir, inputs/request.json and job.json, downloaded from
s3://<batch job bucket>/jobs/<job_id>/ (the job ids are in the record). Stdlib only.
Writes fleet-inputs.json beside this script.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = HERE.parents[1]
RECORD = "20261221-225231-999676dc-real-bias-core-mismatch-mc"
# the fields the submit path rewrites between the planned request and the one the runner reads
TRANSPORT = ("netlist", "backend", "batch")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def body(request: dict) -> dict:
    return {k: v for k, v in request.items() if k not in TRANSPORT}


def derived(base: int, *parts) -> int:
    """klt's `derive_mc_seed` (sim_monte_carlo.py, klt 0.10.11.dev49+g1eeaac579d13)."""
    text = ":".join(str(p) for p in (base, *parts)).encode()
    return int.from_bytes(hashlib.sha256(text).digest()[:4], "big") % 2_147_483_647


def request_matches(ran: dict, planned: dict) -> bool:
    """The request the runner read is the planned one.

    A `mismatch_scale` request is expanded by the client before upload: `corners` and
    `monte_carlo` are replaced by one `_explicit_points` entry per sample. Each point is
    checked against the plan and the seeds re-derived from the planned base seed."""
    points = ran.get("_explicit_points")
    if points is None:
        return body(ran) == body(planned)
    mc, corners = planned["monte_carlo"], planned["corners"]
    rest = {k: v for k, v in body(ran).items() if k != "_explicit_points"}
    if rest != {k: v for k, v in body(planned).items() if k not in ("corners", "monte_carlo")}:
        return False
    if len(points) != mc["n"] or mc["vary"] != "mismatch":
        return False
    for i, pt in enumerate(points):
        ps, ms = derived(mc["seed"], "process", 0, "fixed"), derived(mc["seed"], "mismatch", 0, i)
        want = {"process_seed": ps, "mismatch_seed": ms, "rndseed": derived(mc["seed"], "rndseed", ps, ms) or 1,
                "mismatch_scale": mc["mismatch_scale"], "mismatch_param": "mc_mm_switch"}
        if (pt["sample_index"] != i or pt["mc_seed"] != want or [pt["process"]] != corners["process"]
                or pt["supply_v"] != {"vset": corners["supply_v"]["vset"][0]}
                or [pt["temperature_c"]] != corners["temperature_c"]
                or any(pt[k] for k in ("process_sections", "process_section_libs", "variant", "mc_injected", "supply_waveforms"))):
            return False
    return True


CLIENT_VERSION = re.compile(r"0\.10\.11\.dev\d+\+g[0-9a-f]+")


def command_sha(job: dict) -> str:
    """Digest of the job's command with the submitting klt client's version string masked."""
    return sha(CLIENT_VERSION.sub("<client-klt>", job["cmd"]).encode())


def main(inputs: Path) -> int:
    record = json.loads((BENCH / "records" / f"{RECORD}.json").read_text())
    snaps = BENCH / "netlist-snapshots" / RECORD
    jobs = []
    for q in record["requests"] + record["control"]["requests"]:
        tag, got = q["tag"], inputs / q["tag"]
        deck = (got / "netlist.cir").read_bytes()
        ran = json.loads((got / "request.json").read_text())
        planned = json.loads((snaps / f"{tag}.request.json").read_text())
        jobs.append({
            "tag": tag, "job_id": q["job_id"], "submit_git": q["submit_git"],
            "netlist_sha256": sha(deck),
            "netlist_matches_snapshot": deck == (snaps / f"{tag}.netlist.spice").read_bytes(),
            "request_sha256": sha((got / "request.json").read_bytes()),
            "request_matches_snapshot": request_matches(ran, planned),
            "job_command_sha256_client_version_masked": command_sha(json.loads((got / "job.json").read_text())),
            "client_klt_versions_in_job_command": sorted(set(CLIENT_VERSION.findall(json.loads((got / "job.json").read_text())["cmd"]))),
        })
    clean_cmds = {j["job_command_sha256_client_version_masked"] for j in jobs if "DIRTY" not in j["submit_git"]}
    for j in jobs:
        j["job_command_matches_a_clean_job"] = j["job_command_sha256_client_version_masked"] in clean_cmds
    out = {"record_id": RECORD, "compared_fields_excluded_from_request": list(TRANSPORT), "jobs": jobs}
    (HERE / "fleet-inputs.json").write_text(json.dumps(out, indent=2) + "\n")
    bad = [j["tag"] for j in jobs if not (j["netlist_matches_snapshot"] and j["request_matches_snapshot"]
                                          and j["job_command_matches_a_clean_job"])]
    print(f"{len(jobs)} jobs, {sum('DIRTY' in j['submit_git'] for j in jobs)} dirty submissions, "
          f"netlist digests {len({j['netlist_sha256'] for j in jobs})}, "
          f"job commands {len({j['job_command_sha256_client_version_masked'] for j in jobs})}, mismatches: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
