"""Offline validation of measured command-to-brake timing, never authorization."""
import hashlib
import json
import math
from pathlib import Path

SCHEMA = "workcell-physical-dispatch-v1"
FIELDS = ("trial_id","kind","clock_id","calibration_id","raw_source","raw_sha256",
    "planning_started_s","deadline_s","command_issued_s","controller_received_s","brake_onset_s")


def inspect_measurements(path=None):
    if path is None or not Path(path).is_file():
        return dict(status="BLOCKED_PHYSICAL_DISPATCH_DATA",schema=SCHEMA,
            independent_trials=0,physical_dispatch_measured=False,
            command_to_receipt_ms=None,receipt_to_brake_ms=None,total_dispatch_ms=None,
            deadline_misses=None,physical_authorizations=0,
            required_fields=list(FIELDS),
            reason="No independently recorded dispatch, receipt and brake-onset observations supplied")
    path=Path(path).resolve()
    document=json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema")!=SCHEMA or not isinstance(document.get("trials"),list) or not document["trials"]:
        raise ValueError("Nonempty registered physical timing manifest required")
    if document.get("evidence_kind")!="measured":
        raise ValueError("Synthetic timing cannot be physical evidence")
    rows=document["trials"];seen=set()
    values={k:[] for k in ("command_to_receipt_ms","receipt_to_brake_ms","total_dispatch_ms","command_lateness_ms")}
    for row in rows:
        if any(k not in row for k in FIELDS):
            raise ValueError("Missing physical timing field")
        if row["trial_id"] in seen:
            raise ValueError("Repeated independent trial")
        seen.add(row["trial_id"])
        if row["kind"] not in ("permit","watchdog_fallback") or not row["clock_id"] or not row["calibration_id"]:
            raise ValueError("Unknown command kind or missing clock provenance")
        raw=(path.parent/row["raw_source"]).resolve()
        if not raw.is_relative_to(path.parent) or not raw.is_file():
            raise ValueError("Raw observations must exist inside the measurement bundle")
        raw_bytes=raw.read_bytes()
        raw_record=json.loads(raw_bytes)
        if raw_record.get("schema")!="workcell-dispatch-capture-v1":
            raise ValueError("Registered raw capture schema required")
        for key in FIELDS:
            if key not in ("raw_source","raw_sha256") and raw_record.get(key)!=row[key]:
                raise ValueError("Manifest differs from raw capture: "+key)
        if hashlib.sha256(raw_bytes).hexdigest()!=row["raw_sha256"]:
            raise ValueError("Raw observation digest mismatch")
        t=[row[k] for k in ("planning_started_s","deadline_s","command_issued_s","controller_received_s","brake_onset_s")]
        if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in t):
            raise ValueError("Finite measured timestamps required")
        start,deadline,issue,receipt,brake=t
        if not (start<deadline and start<=issue<=receipt<=brake):
            raise ValueError("Measured clock ordering invalid")
        values["command_to_receipt_ms"].append((receipt-issue)*1000)
        values["receipt_to_brake_ms"].append((brake-receipt)*1000)
        values["total_dispatch_ms"].append((brake-issue)*1000)
        values["command_lateness_ms"].append((issue-deadline)*1000)
    import numpy as np
    stats=lambda x:dict(n=len(x),p50=float(np.percentile(x,50)),
        p95=float(np.percentile(x,95)),p99=float(np.percentile(x,99)),maximum=float(max(x)))
    return dict(status="MEASURED_OFFLINE_ONLY",schema=SCHEMA,independent_trials=len(rows),
        physical_dispatch_measured=True,source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        **{k:stats(v) for k,v in values.items()},
        deadline_misses=sum(x>0 for x in values["command_lateness_ms"]),
        physical_authorizations=0,
        scope="Finite measured observations; no deterministic timing bound or physical authorization")
