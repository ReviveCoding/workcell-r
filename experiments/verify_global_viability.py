"""Replay portable per-parent digests and independently check continuous exclusion witnesses."""
import argparse
from decimal import Decimal, localcontext
import gzip
import json
import math
from pathlib import Path

from run_global_viability import (
    EMPTY, GRIDS, ROOT, digest, fixtures, index_row, promising, registration,
    roster, run_parent, seed_audit, source_manifest, summary,
)
from workcell_r_v12.global_viability import ENVELOPE, UNKNOWN, VIABLE
from workcell_r_v08.runtime import Observation
from workcell_r_v12.state_bounds import build_state


def require(condition, message):
    if not condition:
        raise ValueError(message)


def D(x):
    return Decimal(str(x))


def check_cut(t, dwell):
    cut = t["cut"]
    if cut is None:
        return
    # Both rest-to-rest moves hit the 1.6 m/s cap. Compute the optimistic
    # arrival and return crossing independently of motion_duration and NumPy.
    with localcontext() as ctx:
        ctx.prec = 50
        cap, a = D(1.6), D(8)
        at = D(t["at"])
        lifted = at + D(.02) + D(.53)/cap + cap/a + D(dwell)
        if cut["kind"] == "deadline":
            home = lifted + D(.9)/cap + cap/a
            require(home > 5 and abs(home-D(cut["earliest_home"])) < D(1e-12), "bad deadline cut")
        elif cut["kind"] == "invalid_evidence":
            require(not t["valid"] and t["support"] is None, "invalid gate cut")
        else:
            require(cut["kind"] == "mandatory_return_crossing" and t["valid"], "unknown cut")
            z = D(cut["z"])
            require(z in (0, D(.2), D(.35)), "not a mandatory crossing")
            accel_distance = cap*cap/(2*a)
            climb = (2*z/a).sqrt() if z <= accel_distance else cap/a+(z-accel_distance)/cap
            earliest = lifted + climb
            require(abs(earliest-D(cut["earliest"])) < D(1e-12), "invalid crossing time")
            s = t["support"]
            require(s["at"] == t["at"] and 0 <= s["speed"] <= 4 and s["gap"] >= 0, "invalid support")
            speed = D(s["speed"])
            elapsed = earliest - at
            ramp = min(elapsed, (4-speed)/16)
            gap = max(D(0), D(s["gap"]) - speed*ramp - 8*ramp*ramp - 4*(elapsed-ramp))
            vertical = max(D(0), z-D(.08))
            exact = (gap*gap + vertical*vertical).sqrt()
            require(exact <= D(cut["distance_upper"]) < D(.405), "invalid distance witness")


def check_original_balls(t, packets):
    cut = t["cut"]
    witness = t.get("original_ball_witness")
    if not (cut and cut["kind"] == "mandatory_return_crossing" and cut["z"] == 0):
        require(witness is None, "unexpected work-plane witness")
        return
    require(witness is not None and 0 < cut["earliest"]-witness["from_time"] < 2e-9
            and witness["through"] == 5., "origin witness interval")
    observations = [Observation(p["id"], p["captured_at"], p["available_at"], p["position"],
                                p["inflated_radius"]) for p in packets]
    state = build_state(observations, t["at"], speed_bound=4., acceleration_bound=16., slab_bound=.08)
    at = D(witness["from_time"])
    def norm(coords):
        return sum(x*x for x in coords).sqrt()
    slacks = [D(o.error_radius)+4*(at-D(o.captured_at))-norm(map(D, o.position)) for o in observations]
    growth = [D(4)]
    for v in state.velocity_balls:
        dt = at-D(v.at)
        center = [D(x)+dt*D(speed) for x,speed in zip(state.latest.position, v.center)]
        slacks.append(D(state.latest.error_radius)+dt*D(v.radius)+8*dt*dt-norm(center))
        growth.append(D(v.radius)+16*dt-norm(map(D, v.center)))
    require(witness["balls"] == len(slacks) and
            abs(min(slacks)-D(witness["min_slack"])-D(1e-9)) < D(1e-12) and
            abs(min(growth)-D(witness["min_growth"])-D(1e-9)) < D(1e-12), "ball witness arithmetic")
    require(witness["verified"] == (witness["min_slack"] >= 0 and witness["min_growth"] >= 0),
            "ball witness sign")


def audit(record):
    require(digest({k:v for k,v in record.items() if k != "certificate_digest"})
            == record["certificate_digest"], "certificate digest")
    trace = record["trace"]
    require(bool(trace), "missing clock")
    last_lease = None
    for k, t in enumerate(trace):
        require(abs(t["at"]-(record["start"]+.12*k)) < 1e-12, "missing inspection")
        require(t["actuator_support"] == ENVELOPE.digest, "catalog identity")
        used = [record["packets"][key] for key in t["packets"]]
        check_original_balls(t, used)
        if "latest_arrival_used_by_estimator" in t:
            used.append(t["latest_arrival_used_by_estimator"])
        require(all(p["captured_at"] <= p["available_at"] <= t["at"] for p in used), "future evidence")
        check_cut(t, record["dwell"])
        for g in t["guards"]:
            if g["allowed"]:
                family = [(b["delay"], b["amax"]) for b in g["backup_family"]]
                require(tuple(family) == ENVELOPE.actuator_models and
                        all(b["lower_margin"] >= .005 and b["home_at"] <= 5+1e-10
                            for b in g["backup_family"]), "incomplete physical permit")
                require(g["release"] <= g["next_inspection"] <= g["fallback_issue"]
                        <= g["evidence_expiry"] and g["plan"] in record["paths"], "lease identity")
                if last_lease is not None:
                    require(t["at"] <= last_lease["next_inspection"]+1e-12, "uncovered nominal interval")
                last_lease = g
        if "fallback_command" in t:
            require(last_lease and abs(t["fallback_command"]-last_lease["fallback_issue"]) < 1e-12,
                    "untimely fallback")
    if record["classification"] == EMPTY:
        require(all(t["cut"] for t in trace) and trace[-1]["cut"]["kind"] == "deadline",
                "uncovered commit opportunity")
    elif record["classification"] == VIABLE:
        require(record["outcome"] == "completed" and record["earliest_viable_commit"] is not None
                and record["task_finished_at"] <= 5 and last_lease is not None and
                record["task_finished_at"] <= last_lease["next_inspection"] + 1e-12, "missing complete path")
    else:
        require(record["classification"] == UNKNOWN, "unknown classification")


def verify(receipt, raw=None):
    lock = source_manifest()
    require(receipt["source_sha256_lf"] == lock and receipt["source_digest"] == digest(lock), "source lock")
    require(digest(receipt["registration"]) == digest(registration(GRIDS["primary"])), "registration")
    require(receipt["fixtures"] == fixtures() and receipt["seed_audit"] == seed_audit(), "fixtures or roster")
    pilot = receipt["phases"]["pilot-primary"]["summary"]
    expanded = promising(pilot)
    expected = ["smoke-primary", "pilot-primary", "pilot-coarse", "pilot-fine"]
    if expanded:
        expected.append("formal_parents-primary")
    require(receipt["expanded_run"] == expanded and set(receipt["phases"]) == set(expected), "phase gate")
    require(receipt["certified_pilot_parents"] == pilot["classifications"].get(EMPTY, 0), "certificate count")
    if raw:
        require(json.loads((raw/"source-lock.json").read_text()) == lock, "raw source lock")
    for key in expected:
        phase, name = key.split("-")
        result = receipt["phases"][key]
        require(result["before"] == result["after"] == digest(lock), "phase source hash")
        ids = [(i["domain"], int(i["parent"])) for i in result["certificates"]]
        require(ids == roster(phase) and len({s for _,s in ids}) == len(ids), "roster mismatch")
        records = []
        for (domain, seed), index in zip(ids, result["certificates"], strict=True):
            replay = run_parent(domain, seed, name)
            audit(replay["record"])
            require(index_row(replay) == index, f"replay mismatch {seed}")
            if raw:
                with gzip.open(raw/key/f"{seed}.json.gz", "rt", encoding="utf-8") as f:
                    cached = json.load(f)
                audit(cached["record"])
                require(index_row(cached) == index and len(cached["controller_s"]) == len(cached["record"]["trace"])
                        and all(math.isfinite(t) and t >= 0 for t in cached["controller_s"]), "raw mismatch")
                records.append(cached)
            else:
                records.append(replay)
        groups = {domain: [r for r in records if r["record"]["domain"] == domain] for domain, _ in ids}
        require(set(groups) == set(result["by_domain"]), "domain summaries")
        for rows, reported in [(records, result["summary"]), *((v, result["by_domain"][k]) for k,v in groups.items())]:
            actual = summary(rows)
            for field, value in actual.items():
                if raw or field not in ("controller_ms", "controller_over_20ms"):
                    require(value == reported[field], f"{key} summary {field}")
        print(f"Verified {key}, {len(ids)} parent certificates", flush=True)
    require(source_manifest() == lock, "source changed during replay")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, default=ROOT/"experiments/receipts/global-viability-v2.json")
    parser.add_argument("--raw", type=Path, help="Also verify archived timings and raw certificates")
    args = parser.parse_args()
    verify(json.loads(args.receipt.read_text()), args.raw)
