"""Causal pose-log adapter for the frozen v0.7 real RGB-D VO outputs.

This adapter reads estimated poses and measured per-frame service times only.
It does not read ground truth.  Availability is a *virtual FIFO replay* driven
by the recorded service times and sensor timestamps, not a measured live
sensor-to-actuator latency.  These logs contain VO, not loop-closing SLAM.

Capture provenance is immutable.  Later map interpretations can arrive as new
events without changing capture age.  Tracking-invalid latest events remain
visible: callers must not silently substitute an older valid pose.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import csv
import hashlib
import importlib.util
import math
from pathlib import Path
import sys
from typing import Iterable

import numpy as np


def _finite(value: float, name: str) -> float:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    return value


def _pose_tuple(value: Iterable[float]) -> tuple[float, ...]:
    pose = np.asarray(value, dtype=float).reshape(4, 4)
    if not np.all(np.isfinite(pose)):
        raise ValueError("Pose must be finite")
    if not np.allclose(pose[3], [0, 0, 0, 1], atol=1e-10, rtol=0):
        raise ValueError("Pose must be homogeneous")
    rotation = pose[:3, :3]
    if (not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-7, rtol=0)
            or not np.isclose(np.linalg.det(rotation), 1., atol=1e-7, rtol=0)):
        raise ValueError("Pose rotation must be proper orthogonal")
    return tuple(float(v) for v in pose.ravel())


@dataclass(frozen=True)
class PoseEvent:
    event_id: str
    capture_id: str
    captured_at: float
    capture_available_at: float
    recomputed_at: float
    available_at: float
    map_revision: int
    camera_to_map: tuple[float, ...]
    tracking_valid: bool
    source_index: int

    def __post_init__(self) -> None:
        if not self.event_id or not self.capture_id:
            raise ValueError("Event and capture identifiers are required")
        for key in ("captured_at", "capture_available_at", "recomputed_at", "available_at"):
            object.__setattr__(self, key, _finite(getattr(self, key), key))
        if not self.captured_at <= self.capture_available_at <= self.recomputed_at <= self.available_at:
            raise ValueError("Pose timing violates capture/availability/recomputation order")
        if not isinstance(self.map_revision, int) or isinstance(self.map_revision, bool) or self.map_revision < 0:
            raise ValueError("Map revision must be a nonnegative integer")
        if not isinstance(self.source_index, int) or isinstance(self.source_index, bool) or self.source_index < 0:
            raise ValueError("Source index must be a nonnegative integer")
        if not isinstance(self.tracking_valid, (bool, np.bool_)):
            raise ValueError("Tracking validity must be a Boolean")
        object.__setattr__(self, "tracking_valid", bool(self.tracking_valid))
        object.__setattr__(self, "camera_to_map", _pose_tuple(self.camera_to_map))

    def matrix(self) -> np.ndarray:
        # A new array prevents callers from mutating the stored event.
        return np.asarray(self.camera_to_map).reshape(4, 4).copy()

    def age(self, now: float) -> float:
        now = _finite(now, "now")
        if now < self.available_at:
            raise ValueError("Pose interpretation is not yet available")
        return now - self.captured_at

    def reinterpret(self, *, event_id: str, pose: Iterable[float],
                    map_revision: int, at: float) -> "PoseEvent":
        at = _finite(at, "at")
        if map_revision <= self.map_revision or at < self.available_at:
            raise ValueError("Map revision and interpretation time must advance")
        return replace(self, event_id=event_id, camera_to_map=_pose_tuple(pose),
                       map_revision=map_revision, recomputed_at=at, available_at=at)


class PoseTimeline:
    """Read-only events with as-of lookup by availability, then capture age."""

    def __init__(self, events: Iterable[PoseEvent], *, metadata: dict | None = None):
        ordered = tuple(sorted(events, key=lambda e: (e.available_at, e.event_id)))
        if len({e.event_id for e in ordered}) != len(ordered):
            raise ValueError("Duplicate pose event identifier")
        captures: dict[str, PoseEvent] = {}
        for event in ordered:
            previous = captures.get(event.capture_id)
            if previous is None:
                if not event.capture_available_at == event.recomputed_at == event.available_at:
                    raise ValueError("A timeline must include a capture's initial publication before its revisions")
            else:
                if (event.captured_at != previous.captured_at or
                        event.capture_available_at != previous.capture_available_at or
                        event.source_index != previous.source_index):
                    raise ValueError("Capture provenance cannot change during reinterpretation")
                if event.map_revision <= previous.map_revision:
                    raise ValueError("A capture reinterpretation must advance map revision")
            captures[event.capture_id] = event
        self.events = ordered
        self.metadata = dict(metadata or {})

    def lookup(self, now: float, *, capture_id: str | None = None) -> PoseEvent | None:
        now = _finite(now, "now")
        candidates = [e for e in self.events if e.available_at <= now and
                      (capture_id is None or e.capture_id == capture_id)]
        if not candidates:
            return None
        return max(candidates, key=lambda e: (e.captured_at, e.map_revision, e.available_at))

    def usable(self, now: float, *, max_age: float,
               capture_id: str | None = None) -> PoseEvent | None:
        max_age = _finite(max_age, "max_age")
        if max_age < 0:
            raise ValueError("Maximum age cannot be negative")
        event = self.lookup(now, capture_id=capture_id)
        if event is None or not event.tracking_valid or event.age(now) > max_age:
            return None
        return event


def from_vo_log(trajectory_path: Path | str, tracking_log_path: Path | str) -> PoseTimeline:
    """Build an explicit single-worker FIFO replay from the v0.7 VO logs.

    Service cannot start before BOTH associated RGB and depth frames exist.
    Per-frame runtime includes recorded image I/O and tracking computation.
    The previous service must finish before the next begins.  Relative time
    zero is the first RGB timestamp.  No map revision is invented for this VO.
    """
    trajectory_path, tracking_log_path = Path(trajectory_path), Path(tracking_log_path)
    with np.load(trajectory_path, allow_pickle=False) as data:
        expected = {"timestamps", "camera_to_first", "tracking_valid"}
        if set(data.files) != expected:
            raise ValueError("Expected an estimated-only VO archive with the exact supported schema")
        timestamps = data["timestamps"].copy()
        poses = data["camera_to_first"].copy()
        valid = data["tracking_valid"].copy()
    with tracking_log_path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    n = len(timestamps)
    if n == 0 or poses.shape != (n, 4, 4) or valid.shape != (n,) or len(rows) != n:
        raise ValueError("Pose archive and tracking log dimensions disagree")
    if not np.all(np.isfinite(timestamps)) or np.any(np.diff(timestamps) <= 0):
        raise ValueError("Capture timestamps must be finite and strictly increasing")
    origin = float(timestamps[0])
    events, previous_finish, services = [], -math.inf, []
    for index, row in enumerate(rows):
        if int(row["frame_index"]) != index:
            raise ValueError("Tracking rows must preserve complete frame order")
        rgb = _finite(row["rgb_timestamp"], "rgb_timestamp")
        depth = _finite(row["depth_timestamp"], "depth_timestamp")
        if not np.isclose(rgb, timestamps[index], atol=1e-6, rtol=0):
            raise ValueError("Tracking timestamp does not match estimated trajectory")
        row_valid = row["tracking_valid"].lower()
        if row_valid not in {"true", "false"} or (row_valid == "true") != bool(valid[index]):
            raise ValueError("Tracking validity disagrees across inputs")
        service = _finite(row["runtime_seconds"], "runtime_seconds")
        if service < 0:
            raise ValueError("A measured service duration cannot be negative")
        captured = rgb - origin
        ready = max(rgb, depth) - origin
        finish = max(ready, previous_finish) + service
        events.append(PoseEvent(f"vo:{index}:r0", f"rgbd:{index}", captured,
                                finish, finish, finish, 0, tuple(poses[index].ravel()),
                                bool(valid[index]), index))
        previous_finish = finish
        services.append(service)
    return PoseTimeline(events, metadata={
        "scope": "estimated real RGB-D VO log adapter; not full SLAM or end-to-end task evaluation",
        "availability_model": "single-worker FIFO replay using measured service demand; not measured live latency",
        "ground_truth_read": False,
        "timestamp_origin_rgb": origin,
        "source_trajectory_sha256": hashlib.sha256(trajectory_path.read_bytes()).hexdigest(),
        "source_log_sha256": hashlib.sha256(tracking_log_path.read_bytes()).hexdigest(),
        "service_seconds_sum": float(sum(services)),
        "frame_count": n,
    })


def _contracts_module():
    name = "_workcell_v07_contracts_for_pose_replay"
    if name not in sys.modules:
        path = Path(__file__).resolve().parent.parent / "workcell_r_v07" / "contracts.py"
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise ImportError("Frozen v0.7 contracts module is required")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


class PoseLedgerBridge:
    """Feed causal pose events into the preserved v0.7 dependency ledger.

    The published claim means only that a valid, sufficiently recent pose is
    available.  It is not a claim of free space or task/robot safety.
    """

    def __init__(self, timeline: PoseTimeline):
        self.timeline = timeline
        self.contracts = _contracts_module()
        self.ledger = self.contracts.EvidenceLedger()
        self.gate = self.contracts.StartGate(self.ledger)
        self._index = 0
        self._sequence = 0
        self._views = {}
        self._last_now = -math.inf

    def advance(self, now: float) -> None:
        now = _finite(now, "now")
        if now < self._last_now:
            raise ValueError("Replay clock cannot go backwards")
        self._last_now = now
        C = self.contracts
        while self._index < len(self.timeline.events):
            event = self.timeline.events[self._index]
            if event.available_at > now:
                break
            if event.capture_id not in self._views:
                self._sequence += 1
                dependencies = frozenset({"pose:camera", "map:world"})
                obs = C.Observation(event.capture_id, event.capture_id, event.captured_at,
                                    event.capture_available_at, dependencies)
                self.ledger.receive(self._sequence, dependencies, event.capture_available_at,
                                    capture_id=event.capture_id, observed_at=event.captured_at)
                self.ledger.complete(self._sequence, C.EventStatus.APPLIED,
                                     event.available_at, observation=obs)
                self._views[event.capture_id] = C.EvidenceView(obs, event.map_revision,
                                                              event.recomputed_at)
            else:
                self.ledger.revise_dependency("map:world", event.available_at)
                self._views[event.capture_id] = self._views[event.capture_id].reinterpret(
                    event.map_revision, event.recomputed_at)
            self._index += 1

    def publish_pose_claim(self, now: float, *, max_age: float, claim_id: str = "pose_available"):
        self.advance(now)
        event = self.timeline.usable(now, max_age=max_age)
        C = self.contracts
        supports = () if event is None else (self._views[event.capture_id],)
        return self.ledger.publish_claim(claim_id, {"pose:camera", "map:world"}, supports,
                                        value=C.TruthValue.UNKNOWN if event is None else C.TruthValue.TRUE,
                                        published_at=now)


def replay_diagnostics(trajectory_path: Path | str, tracking_log_path: Path | str) -> dict:
    timeline = from_vo_log(trajectory_path, tracking_log_path)
    ages = np.array([event.age(event.available_at) for event in timeline.events])
    before_arrival = 0
    for event in timeline.events:
        prior = timeline.lookup(np.nextafter(event.available_at, -math.inf))
        if prior is not None and prior.source_index >= event.source_index:
            raise AssertionError("Future pose leaked into as-of lookup")
        before_arrival += 1
        assert timeline.lookup(event.available_at) == event
    bridge = PoseLedgerBridge(timeline)
    for event in timeline.events:
        bridge.publish_pose_claim(event.available_at, max_age=0.20)
    true_count = sum(1 for event in timeline.events if event.tracking_valid and
                     event.age(event.available_at) <= .20)
    return {**timeline.metadata,
            "asof_before_arrival_checks": before_arrival,
            "capture_span_seconds": timeline.events[-1].captured_at - timeline.events[0].captured_at,
            "virtual_last_available_seconds": timeline.events[-1].available_at,
            "age_at_availability_seconds_quantiles": {
                str(q): float(np.quantile(ages, q)) for q in [0., .5, .95, 1.]},
            "max_age_0p20_seconds_valid_pose_count": true_count,
            "max_age_0p20_seconds_unknown_count": len(timeline.events) - true_count,
            "ledger_watermark": bridge.ledger.watermark,
            "claims_scope": "pose availability/age and dependency consistency only; no physical task claim"}
