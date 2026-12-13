"""Missing pose outputs reduce coverage, without implying a zero paired error."""
import gzip
import json
from pathlib import Path

import numpy as np


def run(tmp_path, monkeypatch, rows):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "experiments"))
    from priority_rgbd_paired import main

    with gzip.open(tmp_path / "poses.json.gz", "wt") as f:
        json.dump(rows, f)
    main(tmp_path, tmp_path)
    return json.loads((tmp_path / "paired.json").read_text())


def test_empty_outputs(tmp_path, monkeypatch):
    results = run(tmp_path, monkeypatch, [])
    assert len(results) == 6
    for result in results.values():
        assert result["input_frames"] == result["shared_gt"] == result["shared_poses"] == 0
        assert result["output_rate"] == result["paired_translation_rmse_m"] == {
            "previous": None, "keyframes": None,
        }


def test_one_missing_policy_does_not_stop_later_scene(tmp_path, monkeypatch):
    gt = tmp_path / "rgbd_dataset_freiburg2_desk"
    gt.mkdir()
    (gt / "groundtruth.txt").write_text("1 0 0 0 0 0 0 1\n2 0 0 0 0 0 0 1\n")
    rows = [dict(scene=scene, policy=arm, gap=0., capture=t, pose=np.eye(4).tolist(), source="origin")
            for scene in ("fr1_xyz", "fr2_desk") for arm in ("previous", "keyframes")
            for t in (1., 2.) if scene == "fr2_desk" or arm == "keyframes"]
    results = run(tmp_path, monkeypatch, rows)
    first = results["fr1_xyz_0.0"]
    assert first["output_rate"] == {"previous": 0., "keyframes": 1.}
    assert first["shared_poses"] == 0
    assert all(v is None for v in first["paired_translation_rmse_m"].values())
    later = results["fr2_desk_0.0"]
    assert later["shared_gt"] == 2
    assert later["paired_translation_rmse_m"] == {"previous": 0., "keyframes": 0.}
