"""Run the registered radial-snapshot analysis and retain each parent certificate."""
import argparse
from collections import Counter
import csv
import gzip
import json
import os
from pathlib import Path
import sys

for variable in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[variable] = "1"

import numpy as np

from actuator_study_protocol import ROOT, digest, roster_rows, ROSTER_SIZE, seed_for, write_json
sys.path.insert(0, str(ROOT / "src"))
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v12.global_viability import EMPTY, Grid, Support, edge_status, registration
from workcell_r_v12.global_viability_episode import rollout, score

RUNS = ROOT / "experiment_runs/global-viability-v2"
FORMAL = ROOT / "baselines/v0.12_g2_extended/results/g2_feasibility_formal/feasibility_rows.csv"
GRIDS = dict(primary=Grid(), coarse=Grid(.02, .2, .04), fine=Grid(.005, .05, .01))
SOURCES = [
    "requirements.txt", "configs/frozen_v12_global_g2.json",
    "experiments/actuator_study_protocol.py", "experiments/run_global_viability.py",
    "experiments/verify_global_viability.py",
    *["src/workcell_r_v08/" + f + ".py" for f in ("physics", "runtime", "environment")],
    "src/workcell_r_v10/state_bounds.py",
    *["src/workcell_r_v12/" + f + ".py" for f in (
        "contracts", "controller", "geometry", "planning", "actuator_qualification",
        "actuator_episode", "supervisor", "state_bounds", "feasibility_v12",
        "global_viability", "global_viability_episode", "tests/test_global_viability")],
]


def source_manifest():
    import hashlib
    return {p: hashlib.sha256((ROOT/p).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in SOURCES}


def roster(phase):
    if phase == "formal_parents":
        with FORMAL.open(newline="") as f:
            return [(r["domain"], int(r["parent"])) for r in csv.DictReader(f)
                    if r["policy"] == "F0_global_reference"]
    ns, count = {"smoke": (1450, 2), "pilot": (1451, 12)}[phase]
    return [(domain, seed_for(ns, di, i)) for di, domain in enumerate(("nominal", "joint_shift"))
            for i in range(count)]


def seed_audit():
    historic = {int(p["seed"]) for stage in ROSTER_SIZE for p in roster_rows(stage)}
    for path in FORMAL.parents[1].rglob("*.csv"):
        with path.open(newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                historic.update(int(row[k]) for k in ("parent", "seed") if row.get(k))
    fresh = [s for phase in ("smoke", "pilot") for _, s in roster(phase)]
    if len(set(fresh)) != len(fresh) or set(fresh) & historic:
        raise ValueError("Seed collision")
    return dict(fresh=len(fresh), historical_checked=len(historic), overlap=0,
                namespaces=dict(smoke=1450, pilot=1451))


def fixtures():
    results = []
    for name, grid in GRIDS.items():
        for z in (.484, .485, .488, .51):
            path = PiecewiseTrajectory.stationary(0., .2, [0., 0., z])
            stats = dict(cells=0, refined_cells=0)
            status = edge_status(path, Support(0., 0., 4.), grid, stats)
            if (status == "safe" and z < .485) or (status == "blocked" and z >= .485):
                raise ValueError("Fixture violated one-sided bound")
            results.append(dict(grid=name, z=z, status=status, **stats))
    return results


def run_parent(domain, seed, name):
    e = generate_episode(seed, domain, with_labels=False)
    rec, robot, timings = rollout(e.observations_for_action(0), float(e.query_starts[0])+.02,
                                 float(e.dwell), GRIDS[name])
    rec.update(parent=str(seed), domain=domain)
    plant = (.10, 4.) if domain == "out_of_bounds" else (.04, 8.)
    score(rec, robot, e.obstacle, plant)
    return dict(record=rec, controller_s=timings)


def summary(raw):
    rows = [r["record"] for r in raw]
    n = len(rows)
    started = sum(r["started"] for r in rows)
    counts = Counter(r["outcome"] for r in rows)
    samples = np.array([t*1000 for row in raw for t in row["controller_s"]])
    if len(set(r["parent"] for r in rows)) != n:
        raise ValueError("Duplicate independent parent")
    trace = [t for r in rows for t in r["trace"]]
    future = sum(r["packets"][key][field] > t["at"] for r in rows for t in r["trace"]
                 for key in t["packets"] for field in ("available_at", "captured_at"))
    return dict(parents=n, started=started, **{k:counts[k] for k in ("completed","failed","safe_abort","deferred")},
                completion_rate=counts["completed"]/n, failure_rate=counts["failed"]/n,
                started_failure_rate=counts["failed"]/started if started else None,
                classifications=dict(Counter(r["classification"] for r in rows)),
                distinct_captures_summed=sum(len({p["id"] for p in r["packets"].values()}) for r in rows),
                guards=sum(len(t["guards"]) for t in trace), future_information_uses=int(future),
                controller_samples=len(samples), controller_ms=dict(zip(("p50", "p95", "p99"),
                    np.percentile(samples, (50, 95, 99)).tolist())), controller_over_20ms=int(sum(samples > 20)),
                selector=dict(calls=0, p50_ms=None, p95_ms=None, p99_ms=None, deadline_misses=0),
                original_ball_witnesses=sum(t.get("original_ball_witness", {}).get("verified", False)
                                            for t in trace),
                cut_counts=dict(Counter(t["cut"]["kind"] if t["cut"] else "open" for t in trace)))


def index_row(row):
    r = row["record"]
    return {k:r[k] for k in ("parent", "domain", "classification", "outcome", "certificate_digest")}


def promising(pilot):
    return pilot["completed"] >= 1 and pilot["failed"] == 0 and pilot["future_information_uses"] == 0


def run_phase(out, phase, name, lock):
    if source_manifest() != lock:
        raise ValueError("Source changed before phase")
    target = out / f"{phase}-{name}"
    target.mkdir()
    raw = []
    for domain, seed in roster(phase):
        row = run_parent(domain, seed, name)
        with gzip.open(target / f"{seed}.json.gz", "xt", encoding="utf-8") as f:
            json.dump(row, f, allow_nan=False, separators=(",", ":"))
        raw.append(row)
    if source_manifest() != lock:
        raise ValueError("Source changed during phase")
    result = dict(before=digest(lock), after=digest(source_manifest()), summary=summary(raw),
                  by_domain={d:summary([r for r in raw if r["record"]["domain"] == d])
                             for d in sorted({r["record"]["domain"] for r in raw})},
                  certificates=[index_row(r) for r in raw])
    write_json(target/"summary.json", result)
    print(phase, name, result["summary"], flush=True)
    return result


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    lock = source_manifest()
    write_json(out/"source-lock.json", lock)
    results = {}
    receipt = dict(evidence="synthetic development", registration=registration(Grid()),
                   source_sha256_lf=lock, source_digest=digest(lock), seed_audit=seed_audit(),
                   fixtures=fixtures(), phases=results)
    for phase, name in (("smoke", "primary"), ("pilot", "primary"), ("pilot", "coarse"), ("pilot", "fine")):
        results[f"{phase}-{name}"] = run_phase(out, phase, name, lock)
    pilot = results["pilot-primary"]["summary"]
    if promising(pilot):
        results["formal_parents-primary"] = run_phase(out, "formal_parents", "primary", lock)
    receipt["expanded_run"] = promising(pilot)
    receipt["certified_pilot_parents"] = pilot["classifications"].get(EMPTY, 0)
    write_json(out/"receipt.json", receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=RUNS/"verified-study")
    run(parser.parse_args().output)
