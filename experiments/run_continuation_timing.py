"""Registered paired arithmetic and host timing study. Never issues hardware commands."""
import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

for key in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS","NUMBA_NUM_THREADS"):
    os.environ[key] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"src"),str(ROOT/"experiments")]
import numpy as np

from actuator_study_protocol import seed_for
from continuation_kernels import PreparedNative, rank_schedules, warmup, HAVE_NUMBA
from priority_kernels import Prepared
from workcell_r_v08.environment import generate_episode
from workcell_r_v12 import planning, supervisor
from workcell_r_v12.contracts import PermitLease
from workcell_r_v12.global_viability import CFG, ENVELOPE
from workcell_r_v12.priority_control import Transport, context, run_controller
from workcell_r_v12.global_viability_episode import score
from run_priority_g2 import task_dwell, aggregate
from test_priority_timing import signature, observed_deadlines
from continuation_physical_timing import inspect_measurements

PROTOCOL = ROOT/"experiments/registrations/continuation-timing-v2.json"


def clean(value):
    if isinstance(value, dict):
        return {k:clean(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):
        return [clean(v) for v in value]
    if isinstance(value,np.generic):
        return clean(value.item())
    if isinstance(value,float) and not math.isfinite(value):
        return {"nonfinite":str(value)}
    return value


def write(path, obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as handle:
        json.dump(clean(obj),handle,indent=2,allow_nan=False)
        handle.write("\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lock():
    paths = list((ROOT/"src").rglob("*.py"))+list((ROOT/"experiments").rglob("*.py"))
    paths += [ROOT/"requirements.txt",ROOT/"requirements-kernels.txt",ROOT/"configs/frozen_v12_global_g2.json"]
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes().replace(b"\r\n",b"\n").replace(b"\r",b"\n")).hexdigest() for p in sorted(paths)}


def roster(namespace,n):
    return [dict(index=i,domain=("nominal","joint_shift")[i%2],
                 seed=str(seed_for(namespace,i%2,i//2))) for i in range(n)]


def register():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    protocol = dict(protocol="continuation-timing-v2",
        created_utc=datetime.now(timezone.utc).isoformat(),
        parent_commit=subprocess.check_output(["git","-c","safe.directory="+str(ROOT),"rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
        evidence="registered synthetic parity and host-only timing",
        source_lock=lock(),source_hash_policy="UTF-8 source with CRLF/CR normalized to LF; artifacts remain raw bytes",
        physical_config=asdict(CFG),envelope=asdict(ENVELOPE),
        rosters=dict(functional=roster(1831,4),qualification=roster(1832,12)),
        excluded_diagnostic_namespaces=[1720,1830],
        decision_tolerance_m=1e-10,utility_tolerance=2e-12,
        budget_ms=20.,methods=["prepared_reference","native_serial"],
        order="reference/native on even parent index; native/reference on odd",
        workload="one worker, serial kernels, all four actuators, fresh snapshot per decision",
        hardware_dispatch_measured=False,
        stages=dict(functional="parity only; timings excluded from qualification",
                    qualification="held-out host timing; not hardware or real-time certification"),
        advance_rule="all structural decisions equal, margins within tolerance, no changed support or future reads",
        qualification_rule="all measured planning decisions within 20 ms and complete physical timing evidence",
        final_test_used=False)
    write(PROTOCOL,protocol)
    print(json.dumps(dict(registered=str(PROTOCOL),source_files=len(protocol["source_lock"])),indent=2))


def stats(values):
    a=np.asarray(values,float)
    if not len(a):
        return dict(n=0,p50=None,p95=None,p99=None,maximum=None,over20=0)
    return dict(n=len(a),p50=float(np.percentile(a,50)),p95=float(np.percentile(a,95)),
        p99=float(np.percentile(a,99)),maximum=float(a.max()),over20=int(np.sum(a>20.)))


def dispatch_job(episode, method, rank):
    now=.4
    transport=Transport(episode.observations_for_action(0))
    state=transport.at(now,method)
    options=rank(state,now,float(episode.dwell),CFG.candidate_speeds,CFG)
    attempts=[];lease=None;plan=None
    for opt in options:
        plan=opt["nominal_plan"]
        candidate,guard=supervisor.evaluate_with_guard(context(state),plan,now,CFG,ENVELOPE)
        attempts.append(dict(path=supervisor.plan_hash(plan),guard=guard))
        if isinstance(candidate,PermitLease):
            lease=candidate
            break
    live=transport.at(now+CFG.planning_budget_s,method)
    permitted=lease is not None and supervisor.permit_is_current(
        lease,context(live),plan,now+CFG.planning_budget_s)
    return dict(candidates=[dict(profile=v["profile"],release=v["release_at"],
        path=supervisor.plan_hash(v["nominal_plan"]),cost=v["utility_cost"],
        monitor_margin=v["predicted_monitor_margin"]) for v in options],
        attempts=attempts,model_permission=permitted,
        selected_path=lease.plan_hash if lease is not None else None,
        fresh_valid=bool(live.valid),fresh_epoch=context(live).map_epoch,
        catalog_evaluated=lease.catalog_evaluated if lease is not None else 0)


def compare_dispatch(a,b,tolerance):
    for key in ("model_permission","selected_path","fresh_valid","fresh_epoch","catalog_evaluated"):
        if a[key]!=b[key]:
            raise AssertionError("Dispatch parity: "+key)
    if len(a["candidates"])!=len(b["candidates"]) or len(a["attempts"])!=len(b["attempts"]):
        raise AssertionError("Candidate/guard counts differ")
    for first,second in zip(a["candidates"],b["candidates"],strict=True):
        for key in ("profile","release","path"):
            if first[key]!=second[key]:
                raise AssertionError("Candidate order differs")
        for key in ("cost","monitor_margin"):
            np.testing.assert_allclose(first[key],second[key],rtol=0,atol=2e-12)
    max_error=0.
    for first,second in zip(a["attempts"],b["attempts"],strict=True):
        if first["path"]!=second["path"]:
            raise AssertionError("Guard path differs")
        x,y=first["guard"],second["guard"]
        for key in ("allowed","reason","catalog_evaluated","catalog_total","exhaustive","cells","refined_cells"):
            if x[key]!=y[key]:
                raise AssertionError("Guard parity: "+key)
        if x["lower_margin"] is not None:
            np.testing.assert_allclose(x["lower_margin"],y["lower_margin"],rtol=0,atol=tolerance)
            max_error=max(max_error,abs(x["lower_margin"]-y["lower_margin"]))
    return max_error


def summary_of(records,dispatch,watchdog,cold,stage,physical,protocol):
    output=dict(protocol=protocol["protocol"],stage=stage,
        evidence=protocol["stages"][stage],independent_parents=len(protocol["rosters"][stage]),
        cold_kernel_compilation_s=cold,physical_dispatch=physical,
        final_test_used=False,model_timing_reservation_s=CFG.planning_budget_s,
        snapshot_cache_scope="one arrived snapshot, at most 32 entries per cache",
        numerical_fastmath=False,kernel_threads=1,methods={})
    for mode in ("prepared_reference","native_serial"):
        rows=[r for r in records if r["method"]==mode]
        outcome=aggregate(rows)
        times=[r["wall_ms"] for r in dispatch if r["method"]==mode]
        output["methods"][mode]=dict(controller=outcome,
            sensor_to_dispatch_ms=stats(times),
            modeled_permissions=sum(r["result"]["model_permission"] for r in dispatch if r["method"]==mode),
            timely_modeled_permissions=sum(r["result"]["model_permission"] and r["wall_ms"]<=20.
                for r in dispatch if r["method"]==mode))
    output["watchdog"]={}
    for kind in sorted({r["kind"] for r in watchdog}):
        rows=[r for r in watchdog if r["kind"]==kind]
        fires=[r for r in rows if r["action"]=="fallback"]
        output["watchdog"][kind]=dict(n=len(rows),fired=len(fires),
            missed=sum(r["late_planner"] and r["action"]!="fallback" for r in rows),
            cancellation_or_dispatch_races=sum(not r["late_planner"] and r["action"]=="fallback" for r in rows),
            software_dispatch_lateness_ms=stats([r["async_late_ms"] for r in fires]),
            planner_ms=stats([r["planner_ms"] for r in rows]))
    ref=output["methods"]["prepared_reference"];fast=output["methods"]["native_serial"]
    output["relative"]=dict(
        controller_p95_speedup=ref["controller"]["wall_ms"]["p95"]/fast["controller"]["wall_ms"]["p95"],
        sensor_to_dispatch_p95_speedup=ref["sensor_to_dispatch_ms"]["p95"]/fast["sensor_to_dispatch_ms"]["p95"])
    output["decision"]="PARITY_VERIFIED_DEVELOPMENT_ONLY" if stage=="functional" else "TIMING_NOT_PHYSICALLY_QUALIFIED"
    output["qualification_failures"]=[]
    if fast["controller"]["over20"]:
        output["qualification_failures"].append("controller decisions exceeded 20 ms")
    if fast["sensor_to_dispatch_ms"]["over20"]:
        output["qualification_failures"].append("sensor-to-dispatch computations exceeded 20 ms")
    if physical["status"]!="MEASURED_OFFLINE_ONLY":
        output["qualification_failures"].append("physical dispatch/brake evidence unavailable")
    output["qualification_failures"].append("finite host observations provide no hard real-time bound")
    return output


def run(stage,out,physical_path=None):
    protocol=json.loads(PROTOCOL.read_text(encoding="utf-8"))
    if protocol["source_lock"]!=lock():
        raise RuntimeError("Registered source lock changed; preserve run and register a new version")
    if not HAVE_NUMBA:
        raise RuntimeError("Pinned optional native runtime absent")
    out.mkdir(parents=True,exist_ok=False)
    write(out/"registration.json",protocol)
    import numba,llvmlite
    host=dict(platform=platform.platform(),python=sys.version,numpy=np.__version__,
        numba=numba.__version__,llvmlite=llvmlite.__version__,
        git_head=subprocess.check_output(["git","-c","safe.directory="+str(ROOT),"rev-parse","HEAD"],cwd=ROOT,text=True).strip())
    write(out/"host.json",host)
    begin=perf_counter();warmup();cold=perf_counter()-begin
    records=[];dispatch=[];parity=[];episodes=[]
    for item in protocol["rosters"][stage]:
        j=item["index"]
        e=generate_episode(int(item["seed"]),item["domain"],with_labels=False)
        episodes.append(e)
        methods=(("prepared_reference",Prepared,planning.rank_schedules),
                 ("native_serial",PreparedNative,rank_schedules))
        if j%2:
            methods=tuple(reversed(methods))
        pair={};dpair={}
        for name,method,rank in methods:
            record,plan=run_controller(e.observations_for_action(0),
                float(e.query_starts[0])+.02,float(e.dwell),method,"rolling")
            record.update(parent=item["seed"],domain=item["domain"],method=name,
                dwell=float(e.dwell),full_dwell=task_dwell(plan),home=float(plan.position(CFG.horizon)[2]))
            score(record,plan,e.obstacle,(.04,8.))
            records.append(record);pair[name]=record
            start=perf_counter();result=dispatch_job(e,method,rank);wall=(perf_counter()-start)*1000
            dispatch.append(dict(parent=item["seed"],method=name,wall_ms=wall,result=result))
            dpair[name]=result
        a,b=pair["prepared_reference"],pair["native_serial"]
        if signature(a)!=signature(b):
            raise AssertionError("Whole-controller release/path parity")
        for key in ("started","committed","outcome","fallback_command","task_finished_at","home","full_dwell"):
            if a[key]!=b[key]:
                raise AssertionError("Whole-controller terminal parity: "+key)
        av=[t["min_margin"] for t in a["trace"] if t["min_margin"] is not None]
        bv=[t["min_margin"] for t in b["trace"] if t["min_margin"] is not None]
        np.testing.assert_allclose(av,bv,rtol=0,atol=protocol["decision_tolerance_m"])
        maximum=max([abs(x-y) for x,y in zip(av,bv,strict=True)]+[0.])
        maximum=max(maximum,compare_dispatch(dpair["prepared_reference"],dpair["native_serial"],
            protocol["decision_tolerance_m"]))
        parity.append(dict(parent=item["seed"],decisions=len(a["trace"]),max_margin_error_m=maximum,
            structural_mismatches=0))
        write(out/("parent-"+str(j).zfill(2)+".json"),dict(parent=item,records=pair,dispatch=dpair,parity=parity[-1]))
        print(json.dumps(dict(done=j+1,total=len(protocol["rosters"][stage]),stage=stage)),flush=True)
    watchdog=[]
    if stage=="qualification":
        jobs=[("native_sensor_to_dispatch",lambda e=e:dispatch_job(e,PreparedNative,rank_schedules))
              for e in episodes]
        from time import sleep
        jobs += [("forced_45ms",lambda:sleep(.045)) for _ in range(6)]
        jobs += [("early_3ms",lambda:sleep(.003)) for _ in range(6)]
        watchdog=observed_deadlines(jobs)
    physical=inspect_measurements(physical_path)
    summary=summary_of(records,dispatch,watchdog,cold,stage,physical,protocol)
    summary["parity"]=dict(parents=len(parity),decisions=sum(p["decisions"] for p in parity),
        structural_mismatches=0,max_margin_error_m=max(p["max_margin_error_m"] for p in parity),
        allowable_margin_error_m=protocol["decision_tolerance_m"])
    if lock()!=protocol["source_lock"]:
        raise RuntimeError("Source changed during run")
    write(out/"records.json",dict(controller=records,dispatch=dispatch,watchdog=watchdog,parity=parity))
    write(out/"summary.json",summary)
    write(out/"artifact_manifest.json",{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()})
    print(json.dumps(summary,indent=2),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--register",action="store_true")
    parser.add_argument("--stage",choices=("functional","qualification"))
    parser.add_argument("--out",type=Path)
    parser.add_argument("--physical-measurements",type=Path)
    args=parser.parse_args()
    if args.register:
        register()
    elif args.stage and args.out:
        run(args.stage,args.out,args.physical_measurements)
    else:
        parser.error("Use --register, or --stage and --out")
