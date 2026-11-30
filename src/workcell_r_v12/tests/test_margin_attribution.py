from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from workcell_r_v08.environment import generate_episode
from workcell_r_v12 import feasibility_v12 as formal
from workcell_r_v12.controller import evaluate_episode
from workcell_r_v12.margin_attribution import compare_event, retained_packets, shadow_state


@pytest.fixture(scope="module")
def snapshot():
    import sys
    from unittest.mock import patch
    with patch.object(sys, "path", [str(Path(__file__).resolve().parents[3] / "experiments"), *sys.path]):
        from capture_margin_rejections import FirstRejections, check_frozen, known_parents
    (domain, parent), frozen = next(iter(known_parents().items()))
    episode = generate_episode(parent, domain, with_labels=False)
    cfg = formal.config(domain, expanded=False)
    args = dict(start_override=episode.query_starts[0] + cfg.planning_budget_s,
                observations_override=formal.obs_global(episode))
    collector = FirstRejections()
    for observer in (None, collector):
        result = evaluate_episode(episode, 0, cfg, "joint_schedule_retry", rejection_observer=observer, **args)
        assert check_frozen(frozen["F0_global_reference"], episode, result) == {}
    event, = collector.records()
    return cfg, event


def test_original_decision_and_full_catalog_are_distinct(snapshot):
    cfg, event = snapshot
    assert set(event["roles"]) == {"first_clearance", "first_monitor_clearance", "first_monitor_reject"}
    variants = {v["variant"]: v for v in compare_event(event, cfg)}
    fast = variants["actuator"]
    assert len(variants["global"]["models"]) == 4
    assert len(fast["models"]) == 1
    assert event["decision"]["catalog_evaluated"] == 1
    assert fast["margin_m"] == event["decision"]["lower_margin"]
    assert variants["global"]["margin_m"] < fast["margin_m"] < cfg.required_margin
    assert variants["MA-T"]["allowed"]


def test_sensor_and_map_change_separate_uncertainties(snapshot):
    cfg, event = snapshot
    packets = retained_packets(event)
    sensor = shadow_state(packets, event["at"], cfg, ("sensor",))
    ideal_map = shadow_state(packets, event["at"], cfg, ("map",))
    for old, reduced, exact in zip(packets, sensor.packets, ideal_map.packets, strict=True):
        assert old.map_version == reduced.map_version == exact.map_version
        for new in (reduced, exact):
            assert old.observation.capture_id == new.observation.capture_id
            assert old.observation.captured_at == new.observation.captured_at
            assert old.observation.available_at == new.observation.available_at
            np.testing.assert_array_equal(old.observation.position, new.observation.position)
        assert old.residual_radius - reduced.residual_radius == pytest.approx(formal.SENSOR_INFLATION / 2)
        np.testing.assert_array_equal(old.map_influence, reduced.map_influence)
        assert old.residual_radius == exact.residual_radius
        assert not exact.map_influence.any()
        assert exact.observation.error_radius == old.residual_radius


def test_corrupt_pairing_is_detected(snapshot):
    cfg, event = snapshot
    with pytest.raises(ValueError, match="Candidate hash"):
        compare_event(dict(event, plan_hash="different"), cfg)
    with pytest.raises(ValueError, match="chronology"):
        retained_packets(dict(event, at=-100.))
    original = dict(event["decision"], allowed=True)
    with pytest.raises(ValueError, match="original decision"):
        compare_event(dict(event, decision=original), cfg)


def test_observer_cannot_affect_a_measured_watchdog(snapshot):
    cfg, _ = snapshot
    with pytest.raises(ValueError, match="reserved-time"):
        evaluate_episode(None, 0, replace(cfg, enforce_compute_budget=True), rejection_observer=lambda *args: None)
