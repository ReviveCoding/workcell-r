"""Causal adapter checks; never use a ground-truth trajectory as policy input."""
from dataclasses import replace
from pathlib import Path
import csv
import tempfile
import unittest

import numpy as np

from pose_replay import PoseEvent, PoseTimeline, PoseLedgerBridge, from_vo_log, replay_diagnostics


def event(index=0, captured=0., available=.05, valid=True):
    return PoseEvent(f"e{index}", f"c{index}", captured, available, available,
                     available, 0, tuple(np.eye(4).ravel()), valid, index)


class PoseReplayTests(unittest.TestCase):
    def test_future_result_is_unavailable_and_age_is_capture_age(self):
        e = event(captured=1., available=1.3)
        timeline = PoseTimeline([e])
        self.assertIsNone(timeline.lookup(1.299))
        self.assertEqual(timeline.lookup(1.3), e)
        self.assertAlmostEqual(e.age(1.3), .3)
        self.assertIsNone(timeline.usable(1.3, max_age=.2))

    def test_reinterpretation_preserves_capture_and_old_view(self):
        original = event()
        pose = np.eye(4); pose[0, 3] = 2.
        revised = original.reinterpret(event_id="revision", pose=pose,
                                        map_revision=1, at=.4)
        timeline = PoseTimeline([original, revised])
        self.assertEqual(timeline.lookup(.399), original)
        self.assertEqual(timeline.lookup(.4), revised)
        self.assertEqual(revised.captured_at, original.captured_at)
        self.assertEqual(revised.capture_available_at, original.capture_available_at)
        self.assertAlmostEqual(revised.age(.4), .4)
        matrix = revised.matrix(); matrix[0, 3] = 100.
        self.assertEqual(revised.matrix()[0, 3], 2.)
        self.assertEqual(original.matrix()[0, 3], 0.)

    def test_capture_provenance_cannot_be_reset(self):
        first = event()
        changed = replace(first, event_id="bad", captured_at=.01,
                          map_revision=1, recomputed_at=.2, available_at=.2)
        with self.assertRaises(ValueError):
            PoseTimeline([first, changed])

    def test_revision_without_initial_capture_publication_is_rejected(self):
        revised = event().reinterpret(event_id="revision", pose=np.eye(4), map_revision=1, at=.4)
        with self.assertRaises(ValueError):
            PoseTimeline([revised])

    def test_latest_tracking_failure_does_not_reuse_older_valid_pose(self):
        first = event()
        second = event(1, .1, .15, False)
        timeline = PoseTimeline([first, second])
        self.assertEqual(timeline.lookup(.15), second)
        self.assertIsNone(timeline.usable(.15, max_age=1.))

    def test_late_revision_of_old_capture_does_not_replace_newer_capture(self):
        first = event()
        second = event(1, .1, .15)
        revised = first.reinterpret(event_id="old_revision", pose=np.eye(4), map_revision=2, at=.2)
        timeline = PoseTimeline([first, second, revised])
        self.assertEqual(timeline.lookup(.2), second)
        self.assertEqual(timeline.lookup(.2, capture_id="c0"), revised)

    def test_new_pose_invalidates_prepared_permit(self):
        first = event()
        second = event(1, .1, .15)
        bridge = PoseLedgerBridge(PoseTimeline([first, second]))
        bridge.publish_pose_claim(.05, max_age=1.)
        permit = bridge.gate.prepare("task", ["pose_available"], required_cut=1,
                                     now=.05, start_before=1., finish_before=2., max_duration=.1)
        bridge.advance(.15)
        self.assertFalse(bridge.gate.claim_start(permit, .15))
        bridge.publish_pose_claim(.15, max_age=1.)
        renewed = bridge.gate.prepare("task", ["pose_available"], required_cut=2,
                                      now=.15, start_before=1., finish_before=2., max_duration=.1)
        self.assertTrue(bridge.gate.claim_start(renewed, .15))

    def test_stale_pose_publishes_unknown_and_cannot_prepare(self):
        bridge = PoseLedgerBridge(PoseTimeline([event()]))
        claim = bridge.publish_pose_claim(.5, max_age=.2)
        self.assertEqual(claim.value, bridge.contracts.TruthValue.UNKNOWN)
        with self.assertRaises(bridge.contracts.ContractViolation):
            bridge.gate.prepare("task", ["pose_available"], required_cut=1,
                                now=.5, start_before=1., finish_before=2., max_duration=.1)

    def test_fifo_uses_both_sensor_arrivals_and_accumulates_queue(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            np.savez(root / "estimated.npz", timestamps=[100., 100.1],
                     camera_to_first=np.repeat(np.eye(4)[None], 2, axis=0), tracking_valid=[True, True])
            with (root / "tracking.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["frame_index", "rgb_timestamp", "depth_timestamp",
                                                            "runtime_seconds", "tracking_valid"])
                writer.writeheader()
                writer.writerow(dict(frame_index=0, rgb_timestamp=100., depth_timestamp=100.02,
                                     runtime_seconds=.2, tracking_valid=True))
                writer.writerow(dict(frame_index=1, rgb_timestamp=100.1, depth_timestamp=100.09,
                                     runtime_seconds=.2, tracking_valid=True))
            replay = from_vo_log(root / "estimated.npz", root / "tracking.csv")
            self.assertAlmostEqual(replay.events[0].available_at, .22)
            self.assertAlmostEqual(replay.events[1].available_at, .42)
            self.assertAlmostEqual(replay.events[1].age(.42), .32)

    def test_ground_truth_archive_schema_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            np.savez(root / "bad.npz", timestamps=[0.], camera_to_first=np.eye(4)[None],
                     tracking_valid=[True], gt_c2world=np.eye(4)[None])
            with self.assertRaises(ValueError):
                from_vo_log(root / "bad.npz", root / "absent.csv")

    def test_frozen_real_vo_log_schema_and_causality(self):
        root = Path(__file__).resolve().parent.parent / "workcell_r_v07" / "results" / "rgbd_v07"
        if not (root / "estimated_trajectory.npz").exists():
            self.skipTest("Frozen v0.7 VO fixture is not installed")
        diagnostics = replay_diagnostics(root / "estimated_trajectory.npz", root / "tracking_log.csv")
        self.assertEqual(diagnostics["frame_count"], 792)
        self.assertEqual(diagnostics["asof_before_arrival_checks"], 792)
        self.assertFalse(diagnostics["ground_truth_read"])
        self.assertEqual(diagnostics["ledger_watermark"], 792)
        self.assertGreater(diagnostics["virtual_last_available_seconds"], diagnostics["capture_span_seconds"])


if __name__ == "__main__":
    unittest.main()
