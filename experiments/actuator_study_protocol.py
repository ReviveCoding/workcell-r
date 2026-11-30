"""Registration, source identity and deterministic sampling for the B2 development study."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VERSION = "workcell-r-b2-study-v2"
PROTOCOL = "experiments/ACTUATOR_FULL_EPISODE_PROTOCOL.md"
BENCHMARK = "configs/frozen_v12_global_g2.json"
STUDY = ROOT / "experiment_runs/actuator-full-episode/study-v2"
DOMAINS = ("nominal", "joint_shift", "out_of_bounds")
POLICIES = (("F0_global_reference", False), ("FEXP_expanded_library", True))
PERFORMANCE_ARMS = ("GLOBAL", "FAST_AUTH", "PARTIAL_AUTH")
INVALID_ARMS = ("FAST_STATISTICAL_ONLY", "FAST_EXPIRED", "FAST_OUT_OF_SUPPORT", "FAST_PROVENANCE_MISMATCH")
ROSTER_SIZE = {"smoke": 3, "pilot": 60, "development": 200, "equivalence": 40, "confirmation": 200}
NAMESPACE = dict(zip(ROSTER_SIZE, range(1310, 1315), strict=True))
THREADS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")
SOURCES = sorted([
    PROTOCOL, BENCHMARK, "requirements.txt",
    *("experiments/" + name + ".py" for name in ("actuator_study_protocol", "run_actuator_full_episode",
       "analyze_actuator_full_episode", "verify_actuator_full_episode")),
    *("src/workcell_r_v08/" + name + ".py" for name in ("physics", "runtime", "environment")),
    *("src/workcell_r_v10/" + name + ".py" for name in ("__init__", "contracts", "state_bounds")),
    *("src/workcell_r_v12/" + name + ".py" for name in ("__init__", "actuator_episode",
       "actuator_qualification", "supervisor", "controller", "contracts", "geometry", "specialty",
       "state_bounds", "planning", "feasibility_v12", "tests/test_actuator_study_protocol")),
])


def json_text(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(json_text(value).encode()).hexdigest()


def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2, allow_nan=False)
        handle.write("\n")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def source_manifest(*, running=False):
    # The addition of the version-specific protocol anchors registration even after the results commit.
    commit = git("log", "-1", "--diff-filter=A", "--format=%H", "--", PROTOCOL)
    if not commit or git("show", "-s", "--format=%s", commit) != "Register reproducible full-episode actuator study":
        raise ValueError("Missing B2 registration commit")
    if running and git("rev-parse", "HEAD") != commit:
        raise ValueError("Registered run requires registration HEAD")
    blobs = dict()
    for entry in git("ls-tree", "-r", commit, "--", *SOURCES).splitlines():
        meta, path = entry.split("\t", 1)
        blobs[path] = meta.split()[2]
    if set(blobs) != set(SOURCES):
        raise ValueError("Incomplete registered source tree")
    hashes = {}
    for path in SOURCES:
        raw = (ROOT / path).read_bytes()
        normalized = raw.replace(b"\r\n", b"\n")
        blob = hashlib.sha1(b"blob " + str(len(normalized)).encode() + b"\0" + normalized).hexdigest()
        if blob != blobs[path]:
            raise ValueError(f"Source differs from registration: {path}")
        hashes[path] = hashlib.sha256(raw).hexdigest()
    return dict(protocol_version=VERSION, commit=commit, sha256=hashes)


def require_lock(expected, actual):
    if actual != expected:
        raise ValueError("Source manifest mismatch")


def seed_for(namespace, domain_index, index):
    words = np.random.SeedSequence([20261127, namespace, domain_index, index]).generate_state(2)
    return (int(words[0]) << 32) | int(words[1])


def roster_rows(roster):
    rows = []
    for di, domain in enumerate(DOMAINS):
        for index in range(ROSTER_SIZE[roster]):
            seed = seed_for(NAMESPACE[roster], di, index)
            # First draw of the path stream in environment.generate_episode / _obstacle.
            path_rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(1)[0])
            rows.append(dict(domain_index=di, domain=domain, index=index, seed=str(seed),
                             case=int(path_rng.integers(0, 4))))
    return rows


def roster_record(name, manifest):
    record = dict(roster=name, namespace=NAMESPACE[name], per_domain=ROSTER_SIZE[name],
                  source_manifest_sha256=digest(manifest), benchmark_sha256=manifest["sha256"][BENCHMARK],
                  parents=roster_rows(name))
    return dict(record, roster_sha256=digest(record))


def baseline_snapshot():
    base = ROOT / "baselines/v0.12_g2_extended"
    return {p.relative_to(base).as_posix(): dict(sha256=sha256(p), mtime_ns=p.stat().st_mtime_ns)
            for p in sorted(base.rglob("*")) if p.is_file()}


def verify_disjointness():
    all_ids = [p["seed"] for phase in ROSTER_SIZE for p in roster_rows(phase)]
    reserved = set(all_ids)
    if len(reserved) != len(all_ids):
        raise ValueError("Repeated registered parent")
    older = {str(seed_for(ns, d, i)) for ns in range(1209, 1213) for d in range(3) for i in range(200)}
    historical = STUDY.parent
    for roster in (historical / "study-v1").glob("*/roster.json"):
        older.update(str(p["seed"]) for p in read_json(roster)["parents"])
    files = list((ROOT / "baselines/v0.12_g2_extended/results").rglob("*.csv"))
    b2b = historical / "b2b/pilot/rows.csv"
    if b2b.exists():
        files.append(b2b)
    for path in files:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                older.update(row[k] for k in ("parent", "seed") if k in row)
    if reserved & older:
        raise ValueError("Registered parent overlaps historical seeds")
    return dict(reserved_parents=len(reserved), historical_ids_checked=len(older),
                common_parent_ids=0, namespaces=NAMESPACE)
