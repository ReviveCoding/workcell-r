"""Analyze paired full-episode actuator-qualification results."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from actuator_study_protocol import write_json, read_json

KNOWN = ("nominal", "joint_shift")
AUTHORIZED = ("FAST_AUTH", "PARTIAL_AUTH")


def scalar(value):
    if isinstance(value, np.generic):
        return value.item()
    if pd.isna(value):
        return None
    return value


def aggregate(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    grouped = frame.groupby(keys, dropna=False)
    out = grouped.agg(
        rows=("parent", "size"),
        independent_parents=("parent", "nunique"),
        started=("started", "sum"),
        completed=("completed", "sum"),
        failed=("failed", "sum"),
        safe_abort=("safe_abort", "sum"),
        deferred=("deferred", "sum"),
        work_arrival=("work_arrival", "sum"),
        dwell_complete=("dwell_complete", "sum"),
        home_return=("home_return", "sum"),
        first_attempt_completion=("first_attempt_completion", "sum"),
        retry_completion=("retry_completion", "sum"),
        mean_attempts=("attempts", "mean"),
        mean_observations=("observations_used", "mean"),
        observations=("observations_used", "sum"),
        guards=("guard_checks", "sum"),
        failed_started=("failed_started", "sum"),
        retries=("retries", "sum"),
        permit_reuse=("permit_reuse", "sum"),
        permit_revalidations=("permit_revalidations", "sum"),
        mean_guards=("guard_checks", "mean"),
        qualified_decisions=("qualified_decisions", "sum"),
        global_decisions=("global_decisions", "sum"),
        permit_issues=("permit_issues", "sum"),
        permit_invalidations=("permit_invalidations", "sum"),
        fallback_count=("fallback_count", "sum"),
        actual_actuator_breach_events=("actual_actuator_breach_events", "sum"),
        breached_permits=("breached_permits", "sum"),
        controller_over_20ms=("controller_over_20ms", "sum"),
    ).reset_index()
    samples = grouped["controller_samples_s"].apply(
        lambda values: np.concatenate([np.asarray(json.loads(v)) for v in values]) * 1000.)
    for percentile in (50, 95, 99):
        out[f"controller_p{percentile}_ms"] = [np.percentile(v, percentile) for v in samples]
    out["completion_rate"] = out["completed"] / out["independent_parents"]
    out["failure_rate"] = out["failed"] / out["independent_parents"]
    out["started_failure_rate"] = out["failed_started"] / out["started"].replace(0, np.nan)
    out["start_rate"] = out["started"] / out["independent_parents"]
    return out


def paired(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    compare_fields = ("started", "completed", "failed", "safe_abort", "deferred", "work_arrival", "dwell_complete")
    for policy in sorted(frame.policy.unique()):
        base = frame[(frame.policy == policy) & (frame.arm == "GLOBAL")].set_index(["domain", "parent"])
        for arm in AUTHORIZED:
            current = frame[(frame.policy == policy) & (frame.arm == arm)].set_index(["domain", "parent"])
            joined = base[list(compare_fields)].join(current[list(compare_fields)], lsuffix="_global", rsuffix="_arm", how="outer", validate="one_to_one")
            if joined.isna().any().any():
                raise ValueError("Missing paired parent")
            for domain_group, subset in (("known", joined.loc[joined.index.get_level_values("domain").isin(KNOWN)]),
                                         ("out_of_bounds", joined.loc[joined.index.get_level_values("domain") == "out_of_bounds"]),
                                         ("all", joined)):
                row = {"policy": policy, "arm": arm, "domain_group": domain_group, "parents": len(subset)}
                for field in compare_fields:
                    global_values = subset[f"{field}_global"].astype(int)
                    arm_values = subset[f"{field}_arm"].astype(int)
                    row[f"{field}_global"] = int(global_values.sum())
                    row[f"{field}_arm"] = int(arm_values.sum())
                    row[f"{field}_difference"] = int((arm_values - global_values).sum())
                    row[f"{field}_gained"] = int(((arm_values == 1) & (global_values == 0)).sum())
                    row[f"{field}_lost"] = int(((arm_values == 0) & (global_values == 1)).sum())
                rows.append(row)
    return pd.DataFrame(rows)


def tables(frame):
    return {
        "domain_summary": aggregate(frame, ["policy", "arm", "domain"]),
        "case_summary": aggregate(frame, ["policy", "arm", "domain", "case"]),
        "known_summary": aggregate(frame[frame.domain.isin(KNOWN)], ["policy", "arm"]),
        "all_summary": aggregate(frame, ["policy", "arm"]),
        "paired_differences": paired(frame),
    }


def analysis_record(frame, runtime, summaries):
    return dict(roster=runtime["roster"], rows=len(frame), independent_parents=int(frame.parent.nunique()),
                source_manifest_sha256=runtime["source_manifest_sha256"], rows_sha256=runtime["rows_sha256"],
                **{key: [{k: scalar(v) for k,v in record.items()} for record in table.to_dict("records")]
                   for key, table in summaries.items()})


def analyze(phase_dir, output):
    from verify_actuator_full_episode import checked_rows
    if output.exists():
        raise FileExistsError(output)
    frame, runtime = checked_rows(phase_dir)
    summaries = tables(frame)
    payload = analysis_record(frame, runtime, summaries)
    output.mkdir(parents=True, exist_ok=False)
    for key, table in summaries.items():
        table.to_csv(output / f"{key}.csv", index=False, lineterminator="\n")
    write_json(output / "analysis.json", payload)
    print(f"Analyzed {len(frame)} rows on {payload['independent_parents']} independent parents")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    analyze(args.phase_dir, args.output)


if __name__ == "__main__":
    main()
