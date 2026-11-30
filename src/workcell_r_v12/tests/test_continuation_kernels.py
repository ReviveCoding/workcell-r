"""Decision parity, certificate conservatism and snapshot ownership checks."""
from dataclasses import replace
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "experiments"))
from actuator_study_protocol import seed_for
from continuation_kernels import (PreparedNative, prepared_joint,
    refine_distance_lower_fast, rank_schedules, warmup)
from priority_kernels import Prepared
from workcell_r_v08.environment import generate_episode
from workcell_r_v12 import geometry, planning, supervisor
from workcell_r_v12.global_viability import CFG, ENVELOPE
from workcell_r_v12.priority_control import Transport, run_controller, context, coupled
from workcell_r_v12.contracts import PermitLease


@pytest.fixture(scope="module", autouse=True)
def compile_kernels():
    warmup()


@pytest.mark.parametrize("count,points", [(1,1),(2,8),(10,48),(55,36)])
def test_dual_certificate_and_reference_values(count, points):
    rng = np.random.default_rng(183000+count)
    witness = rng.normal(size=(points,3)) * .02
    centers = witness[None,:,:] + rng.normal(size=(count,points,3)) * .25
    radii = np.linalg.norm(centers-witness[None,:,:],axis=-1) + rng.uniform(.02,.2,(count,points))
    robot = rng.normal(size=(points,3)) * .6
    kw = dict(blocking_distance=float("inf"),max_sweeps=4,max_points=32)
    ref, rs = geometry.refine_distance_lower(robot,centers,radii,.08,**kw)
    fast, fs = refine_distance_lower_fast(robot,centers,radii,.08,**kw)
    np.testing.assert_allclose(fast,ref,rtol=0,atol=2e-12)
    assert np.all(fast <= np.linalg.norm(robot-witness,axis=-1)+2e-12)
    for key in ("points","refined_points","verified_support_points",
                "proved_empty_support_points","untouched_support_points","dual_sweeps"):
        assert fs[key] == rs[key]


@pytest.mark.parametrize("separation,radius", [(1.,.1),(.2,.1),(0.,0.),(.199999999,.1)])
def test_empty_and_thin_support_never_grants_new_permissions(separation, radius):
    c = np.array([[[0.,0.,0.]],[[separation,0.,0.]]])
    r = np.ones((2,1))*radius
    p = np.array([[.2,.1,.4]])
    ref, rs = geometry.refine_distance_lower(p,c,r,.08,blocking_distance=10.)
    fast, fs = refine_distance_lower_fast(p,c,r,.08,blocking_distance=10.)
    np.testing.assert_array_equal(np.isneginf(fast),np.isneginf(ref))
    np.testing.assert_allclose(fast,ref,rtol=0,atol=2e-12)
    assert fs["proved_empty_support_points"] == rs["proved_empty_support_points"]


@pytest.mark.parametrize("bad", [np.nan,np.inf,-1.])
def test_bad_support_rejected(bad):
    with pytest.raises(ValueError):
        refine_distance_lower_fast([[0.,0.,0.]],[[[0.,0.,0.]]],[[bad]],.08)


def snapshot(index=0, t=.4):
    e = generate_episode(seed_for(1830,index%3,index//3),
        ("nominal","joint_shift","out_of_bounds")[index%3],with_labels=False)
    return e,Transport(e.observations_for_action(0)).at(t,lambda s:s)


def test_cache_is_owned_by_snapshot_and_preserves_all_support():
    e, base = snapshot()
    one, two = PreparedNative(base), PreparedNative(base)
    times = np.array([base.now+.02,base.now+.12,base.now+.24])
    rp = np.zeros((3,3))
    c,r = one.centers_radii(times)
    reference = Prepared(base)
    rc,rr = reference.centers_radii(times)
    np.testing.assert_array_equal(c,rc)
    np.testing.assert_array_equal(r,rr)
    a = one.distance_lower(rp,times)
    assert len(two.cached_distance)==0
    assert not a.flags.writeable and not c.flags.writeable and not r.flags.writeable
    for i in range(40):
        one.centers_radii(times+i*.001)
    assert len(one.cached_sets)<=32
    with pytest.raises(ValueError):
        one.distance_lower([[0.,0.,0.]],[base.now-.01])
    invalid = replace(base,valid=False,reason="test-invalid")
    with pytest.raises(ValueError):
        PreparedNative(invalid)


@pytest.mark.parametrize("index", range(6))
def test_ranking_and_full_catalog_guard_parity(index):
    e, base = snapshot(index)
    if not base.valid:
        pytest.skip("The registered case has no arrived valid snapshot")
    ref, fast = Prepared(base), PreparedNative(base)
    for t in (.4,.64):
        opts1 = planning.rank_schedules(ref,t,float(e.dwell),CFG.candidate_speeds,CFG)
        opts2 = rank_schedules(fast,t,float(e.dwell),CFG.candidate_speeds,CFG)
        assert len(opts1)==len(opts2)
        for a,b in zip(opts1,opts2):
            assert a["profile"]==b["profile"] and a["release_at"]==b["release_at"]
            for key in ("utility_cost","predicted_distance_margin","predicted_monitor_margin"):
                np.testing.assert_allclose(a[key],b[key],rtol=0,atol=2e-12)
        if not opts1:
            continue
        l1,g1 = supervisor.evaluate_with_guard(context(ref),opts1[0]["nominal_plan"],.4,CFG,ENVELOPE)
        l2,g2 = supervisor.evaluate_with_guard(context(fast),opts2[0]["nominal_plan"],.4,CFG,ENVELOPE)
        assert isinstance(l1,PermitLease)==isinstance(l2,PermitLease)
        assert (g1["reason"],g1["catalog_evaluated"],g1["catalog_total"]) == (
            g2["reason"],g2["catalog_evaluated"],g2["catalog_total"])
        np.testing.assert_allclose(g1["lower_margin"],g2["lower_margin"],rtol=0,atol=1e-10)
        if isinstance(l2,PermitLease):
            assert l2.catalog_evaluated==4 and l2.catalog_total==4
            assert l1.plan_hash==l2.plan_hash
            assert l1.fallback_issue_deadline==l2.fallback_issue_deadline


def test_projected_support_composition_preserves_base_and_projection():
    _, base = snapshot(1)
    a,b = coupled(base),prepared_joint(base)
    times = base.now + np.linspace(.02,.8,15)
    robot = np.zeros((15,3))
    robot[:,2] = np.linspace(.0,.9,15)
    np.testing.assert_allclose(a.distance_lower(robot,times),b.distance_lower(robot,times),rtol=0,atol=1e-10)


def test_missing_physical_data_remains_explicitly_unmeasured():
    from continuation_physical_timing import inspect_measurements
    result=inspect_measurements()
    assert result["status"]=="BLOCKED_PHYSICAL_DISPATCH_DATA"
    assert result["independent_trials"]==0
    assert result["total_dispatch_ms"] is None
    assert result["physical_authorizations"]==0


@pytest.mark.parametrize("fault", ["none","timestamp_order","synthetic","duplicate","raw_mismatch","digest"])
def test_physical_timing_intake_checks_original_capture(tmp_path,fault):
    import hashlib,json
    from continuation_physical_timing import inspect_measurements,SCHEMA
    row=dict(trial_id="measured-test",kind="watchdog_fallback",clock_id="clock-1",
        calibration_id="cal-1",planning_started_s=1.,deadline_s=1.02,
        command_issued_s=1.0202,controller_received_s=1.021,brake_onset_s=1.024)
    # A serialization fixture exercises the intake; it is never research evidence.
    if fault=="timestamp_order":
        row["brake_onset_s"]=1.019
    raw=tmp_path/"capture.json"
    raw.write_text(json.dumps(dict(schema="workcell-dispatch-capture-v1",**row)),encoding="utf-8")
    row.update(raw_source=raw.name,raw_sha256=hashlib.sha256(raw.read_bytes()).hexdigest())
    doc=dict(schema=SCHEMA,evidence_kind="measured",trials=[row])
    if fault=="synthetic":
        doc["evidence_kind"]="synthetic"
    if fault=="duplicate":
        doc["trials"].append(dict(row))
    if fault=="raw_mismatch":
        row["command_issued_s"]=1.0204
    if fault=="digest":
        row["raw_sha256"]="0"*64
    manifest=tmp_path/"manifest.json"
    manifest.write_text(json.dumps(doc),encoding="utf-8")
    if fault=="none":
        result=inspect_measurements(manifest)
        assert result["status"]=="MEASURED_OFFLINE_ONLY"
        assert result["physical_authorizations"]==0
        assert result["deadline_misses"]==1
        assert result["independent_trials"]==1
    else:
        with pytest.raises(ValueError):
            inspect_measurements(manifest)
