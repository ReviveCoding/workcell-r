"""Track B2 registration, paired accounting and physical equivalence regressions."""
from pathlib import Path
import hashlib
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "experiments"))
import actuator_study_protocol as protocol
import analyze_actuator_full_episode as analyzer
import run_actuator_full_episode as runner
import verify_actuator_full_episode as verifier


def test_rosters():
    ids = set()
    for name, count in protocol.ROSTER_SIZE.items():
        rows = protocol.roster_rows(name)
        assert rows == protocol.roster_rows(name)
        assert len(rows) == count * 3
        for p in rows:
            assert p["seed"] not in ids
            ids.add(p["seed"])
        for p in rows[::count]:
            e = runner.formal.generate_episode(int(p["seed"]), p["domain"], with_labels=False)
            assert (str(e.seed), e.domain, e.case) == (p["seed"], p["domain"], p["case"])
    assert len(ids) == 1509
    assert protocol.verify_disjointness()["common_parent_ids"] == 0
    assert set(protocol.NAMESPACE.values()) == set(range(1310, 1315))


@pytest.mark.parametrize("phase", ["smoke", "equivalence"])
def test_axis_pairing(phase):
    roster = protocol.roster_record(phase, {"sha256": {protocol.BENCHMARK: "fixture"}})
    axes = protocol.INVALID_ARMS if phase == "equivalence" else protocol.PERFORMANCE_ARMS
    frame = pd.DataFrame([dict(parent=p["seed"], domain=p["domain"], seed=p["seed"], case=p["case"],
                               policy=policy, arm=arm, **{k: roster[k] for k in
                               ("roster", "namespace", "source_manifest_sha256", "benchmark_sha256")})
                          for p in roster["parents"] for policy,_ in protocol.POLICIES for arm in axes])
    verifier.check_axes(frame, roster)
    for bad in (frame.iloc[1:], pd.concat([frame.iloc[1:],frame.iloc[1:2]]),
                frame.assign(case=99), frame.assign(seed="different")):
        with pytest.raises(ValueError):
            verifier.check_axes(bad, roster)


@pytest.fixture(scope="module")
def integration_rows(tmp_path_factory):
    output = tmp_path_factory.mktemp("b2-test")
    (output / "audit").mkdir()
    # The integration fixture seed belongs to frozen G2. No registered parent is rolled out here.
    e = runner.formal.generate_episode(runner.formal.seed(0, 0), "nominal", with_labels=False)
    task = dict(seed=str(e.seed), domain=e.domain, case=e.case)
    rows,_ = runner.run_parent(task, "smoke", output)
    eq_dir = output / "eq"
    (eq_dir / "audit").mkdir(parents=True)
    eq,_ = runner.run_parent(task, "equivalence", eq_dir)
    pd.DataFrame(eq).to_csv(eq_dir / "rows.csv", index=False)
    return pd.DataFrame(rows), pd.read_csv(eq_dir / "rows.csv", dtype={"parent": str, "seed": str})


def test_schemas_and_equivalence(integration_rows):
    rows, eq = integration_rows
    basic = {"roster","parent","seed","policy","domain","case","arm"}
    assert set(rows) == basic | verifier.PERFORMANCE
    assert set(eq) == basic | verifier.EQUIVALENCE
    verifier.check_performance(rows)
    verifier.check_equivalence(eq)
    for bad in (eq.assign(events=0), eq.assign(candidate_digest="bad"), eq.assign(behavior_equal="False")):
        with pytest.raises(ValueError):
            verifier.check_equivalence(bad)


def test_physical_comparison():
    ref = {"outcome":"safe_abort", "robot_trajectory":SimpleNamespace(z=np.array([0.])),
           "actuator_audit":{"events":[{"status":"UNQUALIFIED","expires_at":1.}]}}
    assert runner.equal_behavior(ref, dict(ref, raw_compute_times_s=[1.]))[0]
    assert not runner.equal_behavior(ref, dict(ref, robot_trajectory=SimpleNamespace(z=np.array([.1]))))[0]
    assert not runner.equal_behavior(ref, dict(ref, actuator_audit={"events":[{"expires_at":.9}]}))[0]


def test_analysis_arithmetic(integration_rows):
    base = integration_rows[0].copy()
    extra = base.assign(parent="2", domain="joint_shift")
    extra["started"] = extra.arm == "FAST_AUTH"
    extra["failed"] = True
    extra["failed_started"] = extra.started
    extra["completed"] = False
    base["failed"] = base["failed_started"] = False
    base["completed"] = base.arm == "FAST_AUTH"
    base["started"] = True
    frame = pd.concat([base,extra])
    tables = analyzer.tables(frame)
    for r in tables["known_summary"].itertuples():
        assert r.independent_parents == 2 and r.failure_rate == .5
        assert r.completion_rate == (.5 if r.arm == "FAST_AUTH" else 0.)
        assert r.started_failure_rate == (.5 if r.arm == "FAST_AUTH" else 0.)
    gains = tables["paired_differences"].query("arm == 'FAST_AUTH' and domain_group == 'known'")
    assert (gains.completed_gained == 1).all() and (gains.completed_lost == 0).all()
    assert list(tables["case_summary"].groupby("domain").size()) == [6,6]


def test_gate():
    good = [dict(arm="FAST_AUTH", policy="F0", completed=1, failed=0)]
    assert verifier.decide(good, True)["confirmation_required"]
    for changed in (dict(arm="GLOBAL"), dict(completed=0), dict(failed=1)):
        assert not verifier.decide([dict(good[0], **changed)], True)["confirmation_required"]
    assert not verifier.decide(good, False)["confirmation_required"]


def test_source_lock(tmp_path, monkeypatch):
    path = tmp_path / "protocol.md"
    path.write_bytes(b"registered\n")
    blob = hashlib.sha1(b"blob 11\0registered\n").hexdigest()
    def git(*args):
        return {"log":"abc", "rev-parse":"abc", "show":"Register reproducible full-episode actuator study",
                "ls-tree":f"100644 blob {blob}\tprotocol.md"}[args[0]]
    monkeypatch.setattr(protocol,"git",git)
    monkeypatch.setattr(protocol,"ROOT",tmp_path)
    monkeypatch.setattr(protocol,"PROTOCOL","protocol.md")
    monkeypatch.setattr(protocol,"SOURCES",["protocol.md"])
    frozen = protocol.source_manifest(running=True)
    assert frozen["sha256"]["protocol.md"] == protocol.sha256(path)
    with pytest.raises(ValueError):
        protocol.require_lock(frozen, dict(frozen, commit="other"))
    path.write_bytes(b"mutated\n")
    with pytest.raises(ValueError, match="differs"):
        protocol.source_manifest()


def test_output_exclusive(tmp_path):
    for has_contents in (False, True):
        if has_contents:
            (tmp_path/"keep").write_text("retain")
        with pytest.raises(FileExistsError):
            runner.run_registered("smoke", tmp_path)
        with pytest.raises(FileExistsError):
            analyzer.analyze(tmp_path, tmp_path)
