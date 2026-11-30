"""Build/recheck the Track B1 receipt against the original Track B first-monitor diagnostic."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import re

from actuator_qualification_fixture import ROOT, diagnosis, model_metrics, POLICIES
from workcell_r_v12.actuator_qualification import FIXTURE

RECEIPT = ROOT/"experiments/receipts/actuator-qualification-hardening-v1.json"
PRIOR_RECEIPT = "experiments/receipts/actuator-qualification-v1.json"
MARGIN_RECEIPT = "experiments/receipts/g2-known-margin-attribution-v1.json"
FILES = (
    "src/workcell_r_v12/actuator_qualification.py", "src/workcell_r_v12/supervisor.py",
    "src/workcell_r_v12/contracts.py", "src/workcell_r_v12/specialty.py",
    "src/workcell_r_v12/controller.py", "src/workcell_r_v08/physics.py",
    "src/workcell_r_v12/margin_attribution.py", "src/workcell_r_v12/feasibility_v12.py",
    "experiments/analyze_margin_rejections.py", "experiments/capture_margin_rejections.py",
    "src/workcell_r_v12/tests/test_actuator_qualification.py",
    "src/workcell_r_v12/tests/test_v12_contracts.py",
    "experiments/actuator_qualification_fixture.py", "experiments/verify_actuator_qualification.py",
    "experiments/ACTUATOR_QUALIFICATION_HARDENING.md",
    MARGIN_RECEIPT, PRIOR_RECEIPT,
    "baselines/v0.12_g2_extended/verification/portable_result_verification.json",
)


def hashes():
    return {p:hashlib.sha256((ROOT/p).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in FILES}


def read_validation(directory):
    logs = {}
    for name in ("preflight", "test", "verify-baseline"):
        data = (directory/(name+".log")).read_bytes()
        log = data.decode("utf-8")
        if not log.rstrip().endswith("exit_code=0"):
            raise ValueError(f"Missing successful {name} exit")
        entry = {"exit_code":0, "log_sha256":hashlib.sha256(data).hexdigest()}
        if name == "test":
            match = re.search(r"(\d+) passed, (\d+) subtests passed", log)
            if not match or int(match[1]) <= 88 or int(match[2]) < 9:
                raise ValueError("Missing complete test result")
            entry.update(passed=int(match[1]), subtests=int(match[2]))
        elif name == "verify-baseline":
            if not re.search(r'"checks":\s*28,\s*"files":\s*31',log):
                raise ValueError("Baseline metrics mismatch")
            entry.update(checks=28, files=31)
        elif '"status": "PASS"' not in log:
            raise ValueError("Preflight did not pass")
        logs[name] = entry
    return logs


def compare(expected, actual):
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            raise ValueError("Receipt fields differ")
        for k, v in expected.items():
            compare(v,actual[k])
    elif isinstance(expected, float):
        if not math.isclose(expected, actual, rel_tol=1e-9, abs_tol=1e-12):
            raise ValueError("Fixture metric mismatch")
    elif expected != actual:
        raise ValueError("Receipt value mismatch")


def verify(receipt, replay=None, workers=5):
    if (receipt["diagnostic_id"] != "v0.12-track-b1-actuator-qualification-hardening-v1"
            or receipt["source_benchmark"] != "v0.12-g2-global"
            or receipt["status"] != FIXTURE or receipt["qualification_status"] != "BLOCKED_REAL_ACTUATOR_EVIDENCE"
            or any(receipt[k] != 0 for k in ("real_devices","real_sessions","physical_authorizations"))
            or hashes() != receipt["source_sha256_lf"]):
        raise ValueError("Evidence classification or source digest mismatch")
    recorded, fresh = deepcopy(receipt["statistics"]), model_metrics()
    for models in (recorded["models"],fresh["models"]):
        for model in models.values():
            elapsed = model.pop("prediction_and_bound_runtime_s")
            if not math.isfinite(elapsed) or elapsed < 0:
                raise ValueError("Invalid runtime")
    compare(recorded, fresh)
    diagnostic = receipt["diagnostic"]
    compare(json.loads((ROOT/PRIOR_RECEIPT).read_text())["diagnostic"], diagnostic)
    frozen = json.loads((ROOT/MARGIN_RECEIPT).read_text())
    checks = receipt["validation"]
    if (any(checks[name]["exit_code"] for name in ("test","preflight","verify-baseline"))
            or checks["test"]["passed"] <= 88 or checks["test"]["subtests"] < 9
            or (checks["verify-baseline"]["checks"],checks["verify-baseline"]["files"]) != (28,31)):
        raise ValueError("Incomplete repository validation")
    if (diagnostic["independent_parents"], diagnostic["decisions_per_case"], diagnostic["replay_sha256"]) != (
            400,800,frozen["replay_sha256"]):
        raise ValueError("Frozen roster or replay digest mismatch")
    fallback = diagnostic["global_catalog_fallback_counts"]
    for policy in POLICIES:
        outcomes = diagnostic["first_monitor_pass"][policy]
        original = frozen["results"][policy]["first_monitor_clearance"]["actuator"]["allowed"]
        if outcomes["fast"] != original or outcomes.keys() != fallback.keys():
            raise ValueError("Frozen fast-monitor count mismatch")
        for mode, count in fallback.items():
            if count != (0 if mode in ("fast","partial") else 800) or count and outcomes[mode]:
                raise ValueError("Invalid fallback evidence")
    if replay:
        compare(diagnostic, diagnosis(replay, workers))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, default=RECEIPT)
    parser.add_argument("--fixture", type=Path, help="create a new receipt from this fixture run")
    parser.add_argument("--validation", type=Path, help="directory with fresh command logs")
    parser.add_argument("--replay", type=Path, help="independently re-evaluate all seven supervisor cases")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    if args.fixture:
        if not args.validation:
            parser.error("--fixture requires --validation")
        result = json.loads(args.fixture.read_text())
        result.update(diagnostic_id="v0.12-track-b1-actuator-qualification-hardening-v1", source_benchmark="v0.12-g2-global",
                      source_sha256_lf=hashes(), validation=read_validation(args.validation),
                      limitations=["Mock authorization is a separate software test vector.",
                                   "One-sided statistical coverage concerns simulated mean braking targets.",
                                   "First-monitor approval measures one decision; no task completion was evaluated.",
                                   "Physical use requires independently authorized full-retreat evidence."])
    else:
        result = json.loads(args.receipt.read_text())
        if args.validation:
            compare(result["validation"],read_validation(args.validation))
    verify(result, args.replay, args.workers)
    if args.fixture:
        with args.receipt.open("x",encoding="utf-8",newline="\n") as stream:
            json.dump(result,stream,indent=2,allow_nan=False)
            stream.write("\n")
    print("PASS", result["status"], result["qualification_status"], result["diagnostic"]["first_monitor_pass"])
