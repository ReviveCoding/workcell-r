"""Read-only recount of sealed paired host timing observations."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import numpy as np


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def normalized_sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n",b"\n").replace(b"\r",b"\n")).hexdigest()


def stats(values):
    a=np.asarray(values,float)
    if not len(a):
        return dict(n=0,p50=None,p95=None,p99=None,maximum=None,over20=0)
    return dict(n=len(a),p50=float(np.percentile(a,50)),p95=float(np.percentile(a,95)),
        p99=float(np.percentile(a,99)),maximum=float(a.max()),over20=int(np.sum(a>20.)))


def same_number(a,b):
    if a is None or b is None:
        assert a is b
    else:
        assert abs(float(a)-float(b))<=max(1e-10,abs(float(a))*1e-12),(a,b)


def verify(run,root):
    run,root=Path(run),Path(root)
    summary=json.loads((run/"summary.json").read_text())
    data=json.loads((run/"records.json").read_text())
    protocol=json.loads((run/"registration.json").read_text())
    manifest=json.loads((run/"artifact_manifest.json").read_text())
    for name,digest in manifest.items():
        path=(run/name).resolve()
        assert path.is_relative_to(run.resolve()) and path.is_file(),name
        assert sha(path)==digest,name
    for name,digest in protocol["source_lock"].items():
        path=root/name
        assert path.is_file() and normalized_sha(path)==digest,name
    parents={r["seed"]:r["domain"] for r in protocol["rosters"][summary["stage"]]}
    assert len(parents)==summary["independent_parents"]
    modes=("prepared_reference","native_serial")
    by_mode={m:{} for m in modes}
    for row in data["controller"]:
        assert row["parent"] in parents and row["domain"]==parents[row["parent"]]
        assert row["parent"] not in by_mode[row["method"]]
        by_mode[row["method"]][row["parent"]]=row
    assert all(set(by_mode[m])==set(parents) for m in modes)
    total=0;maximum=0.
    terminal=("started","committed","outcome","fallback_command","task_finished_at","home","full_dwell")
    structure=("t","phase","permitted","path","last_guard","fallback","models","new_arrivals",
               "fresh_valid","new_epoch","release")
    for seed in parents:
        a,b=(by_mode[m][seed] for m in modes)
        assert all(a[k]==b[k] for k in terminal),seed
        assert len(a["trace"])==len(b["trace"])
        total+=len(a["trace"])
        for x,y in zip(a["trace"],b["trace"],strict=True):
            assert all(x.get(k)==y.get(k) for k in structure),seed
            assert x["min_margin"] is None and y["min_margin"] is None or (
                x["min_margin"] is not None and y["min_margin"] is not None)
            if x["min_margin"] is not None:
                err=abs(x["min_margin"]-y["min_margin"])
                assert err<=protocol["decision_tolerance_m"]
                maximum=max(maximum,err)
            for t in (x,y):
                assert not t["permitted"] or (t["models"]==4 and t["fresh_valid"] and not t["new_epoch"])
                assert t["available"] is None or t["available"]<=t["t"]
                assert t["latest_release_available"] is None or t["latest_release_available"]<=t["t"]+.02+1e-10
    recounted={}
    for mode in modes:
        rows=list(by_mode[mode].values())
        traces=[t for row in rows for t in row["trace"]]
        claimed=summary["methods"][mode]["controller"]
        outcomes=Counter(row["outcome"] for row in rows)
        for key in ("completed","failed","safe_abort","deferred"):
            assert outcomes[key]==claimed[key]
        assert sum(row["started"] for row in rows)==claimed["started"]
        assert len(traces)==claimed["inspections"]
        assert sum(t["permitted"] for t in traces)==claimed["permits"]
        measured=stats([t["wall_ms"] for t in traces])
        for key in ("p50","p95","p99"):
            same_number(measured[key],claimed["wall_ms"][key])
        assert measured["over20"]==claimed["over20"]
        dispatch=[r for r in data["dispatch"] if r["method"]==mode]
        assert len(dispatch)==len(parents) and {r["parent"] for r in dispatch}==set(parents)
        dstat=stats([r["wall_ms"] for r in dispatch])
        for key,value in dstat.items():
            same_number(value,summary["methods"][mode]["sensor_to_dispatch_ms"][key])
        assert sum(r["result"]["model_permission"] and r["wall_ms"]<=20.
            for r in dispatch)==summary["methods"][mode]["timely_modeled_permissions"]
        recounted[mode]=dict(parents=len(rows),outcomes=dict(outcomes),
            decisions=len(traces),controller_ms=measured,sensor_to_dispatch_ms=dstat)
    for seed in parents:
        first,second=[next(r["result"] for r in data["dispatch"] if r["parent"]==seed and r["method"]==m) for m in modes]
        for key in ("model_permission","selected_path","fresh_valid","fresh_epoch","catalog_evaluated"):
            assert first[key]==second[key]
        assert len(first["candidates"])==len(second["candidates"])
        for a,b in zip(first["candidates"],second["candidates"],strict=True):
            assert all(a[k]==b[k] for k in ("profile","release","path"))
            for k in ("cost","monitor_margin"):
                same_number(a[k],b[k])
    assert total==summary["parity"]["decisions"]
    same_number(maximum,summary["parity"]["max_margin_error_m"])
    for kind,claimed in summary["watchdog"].items():
        rows=[r for r in data["watchdog"] if r["kind"]==kind]
        fires=[r for r in rows if r["action"]=="fallback"]
        assert len(rows)==claimed["n"] and len(fires)==claimed["fired"]
        assert sum(r["late_planner"] and r["action"]!="fallback" for r in rows)==claimed["missed"]
        for k,v in stats([r["async_late_ms"] for r in fires]).items():
            same_number(v,claimed["software_dispatch_lateness_ms"][k])
    physical=summary["physical_dispatch"]
    if physical["status"]=="BLOCKED_PHYSICAL_DISPATCH_DATA":
        assert physical["independent_trials"]==0 and not physical["physical_dispatch_measured"]
        assert physical["total_dispatch_ms"] is None and physical["physical_authorizations"]==0
    assert not summary["final_test_used"]
    return dict(status="VERIFIED",source_files=len(protocol["source_lock"]),
        sealed_artifacts=len(manifest),independent_parents=len(parents),
        paired_decisions=total,maximum_margin_difference_m=maximum,recounted=recounted,
        timing_certificate_issued=False,physical_authorizations=0)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",type=Path,required=True)
    parser.add_argument("--source-tree",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    report=verify(args.run,args.source_tree)
    rendered=json.dumps(report,indent=2)+"\n"
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        with args.out.open("x",encoding="utf-8") as handle:
            handle.write(rendered)
    print(rendered)
