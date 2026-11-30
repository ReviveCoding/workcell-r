"""Seal the completed 2026-11-30 checkpoint; never rerun experiments or overwrite outputs."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

BRANCHES = {name: f"exp/continuation-{name}-20261130" for name in ("control", "timing", "native")}
REPORTS = (
    "docs/CONTINUATION_20261130_RESULTS.md",
    "docs/CONTINUATION_20261130_RECOVERY.md",
    "docs/CONTINUATION_20261130_REVIEW.md",
    "docs/CONTINUATION_CONTROL_20261130.md",
    "docs/NATIVE_CONTINUATION_20261130.md",
    "docs/NATIVE_CONTINUATION_RESULTS_20261130.json",
    "experiments/CONTINUATION_TIMING.md",
)


def require(value, message):
    if not value:
        raise RuntimeError(message)


def relative(name):
    p = PurePosixPath(name)
    require(name and not p.is_absolute() and ".." not in p.parts
            and "\\" not in name and ":" not in name and p.as_posix() == name,
            f"Unsafe relative path: {name!r}")
    return p


def within(base, name):
    p = (base / Path(*relative(name).parts)).resolve()
    require(p.is_relative_to(base.resolve()), f"Path escapes {base}: {name}")
    return p


def sha(path):
    require(path.is_file() and not path.is_symlink(), f"Missing regular file: {path}")
    before = path.stat()
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    after = path.stat()
    require((before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns),
            f"File changed while hashing: {path}")
    return h.hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-c", "maintenance.auto=false", "-c", "gc.auto=0",
         "-c", f"safe.directory={repo.as_posix()}", "-C", str(repo), *args],
        text=True, encoding="utf-8").strip()


def source_state(repo):
    require(not git(repo, "status", "--porcelain=v1", "--untracked-files=all"),
            "Commit the final checkpoint and leave its worktree clean first")
    require(git(repo, "branch", "--show-current") == "checkpoint/continuation-20261130",
            "Expected the final checkpoint branch")
    return {"head": git(repo, "rev-parse", "HEAD"),
            "branches": {k: {"branch": b, "head": git(repo, "rev-parse", "refs/heads/" + b)}
                         for k, b in BRANCHES.items()}}


def validated_source(repo, receipt):
    flags = ("pass", "source_files_unchanged_during_validation",
             "source_baseline_bytes_and_mtimes_unchanged",
             "source_git_state_unchanged_during_validation")
    require(all(receipt.get(k) is True for k in flags), "Validation did not preserve source/baseline/Git")
    names = {n for n in git(repo, "ls-files", "-z").split("\0") if n}
    old = receipt["validated_source_sha256"]
    current = {n: sha(within(repo, n)) for n in sorted(names)}
    changes = []
    for name in sorted(set(old) | names):
        if old.get(name) == current.get(name):
            continue
        p = relative(name)
        documentation = name == "README.md" or (p.parts[0] == "docs" and p.suffix == ".md")
        require(documentation, f"Non-documentation bytes or inventory changed after validation: {name}")
        changes.append({"path": name, "validated_sha256": old.get(name),
                        "final_sha256": current.get(name)})
    baseline = repo / "baselines/v0.12_g2_extended"
    disk = {p.relative_to(repo).as_posix() for p in baseline.rglob("*") if p.is_file()}
    require(len(disk) == receipt["source_baseline_file_count"] and
            disk == {n for n in names if n.startswith("baselines/v0.12_g2_extended/")} and
            all(old.get(n) == current[n] for n in disk), "Frozen baseline inventory or bytes changed")
    checks = receipt["checks"]
    require({"native_kernel_runtime", "full_suite", "baseline", "preflight"}.issubset({c["name"] for c in checks})
            and all(c["returncode"] == 0 for c in checks), "Required validation checks incomplete")
    return current, changes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--checkpoint", type=Path, required=True)
    ap.add_argument("--repo", type=Path, required=True)
    a = ap.parse_args()
    root, checkpoint, repo = a.root.resolve(), a.checkpoint.resolve(), a.repo.resolve()
    require(repo.is_relative_to(root) and checkpoint.is_relative_to(root), "Paths must stay under project root")
    bundle = checkpoint / "after/workcell_after.bundle"
    receipt_path = checkpoint / "checkpoint_receipt.json"
    compact = checkpoint / "Workcell_R_20261130_checkpoint.zip"
    sidecar = compact.with_suffix(".zip.sha256")
    for p in (bundle, receipt_path, compact, sidecar):
        require(not p.exists(), f"Refusing existing output: {p}")
    state = source_state(repo)
    members, artifacts = {}, {}

    def artifact(path, expected=None, member=None):
        path = path.resolve()
        require(path.is_relative_to(root), f"Artifact outside authorized project: {path}")
        digest = sha(path)
        require(expected is None or digest == expected, f"SHA-256 mismatch: {path}")
        record = {"original_path": str(path), "bytes": path.stat().st_size, "sha256": digest,
                  "mtime_ns": path.stat().st_mtime_ns, "included_in_compact": member is not None}
        if member:
            relative(member)
            require(member not in members, f"Duplicate package member: {member}")
            members[member] = path
            record["compact_member"] = member
        artifacts[str(path)] = record
        return record

    validation_path = checkpoint / "validation/validation_receipt.json"
    validation = load(validation_path)
    current_source, doc_changes = validated_source(repo, validation)
    require(Path(validation["source_repo"]).resolve() == repo, "Validation belongs to another source worktree")
    artifact(validation_path, member="validation/validation_receipt.json")
    for check in validation["checks"]:
        path = Path(check["log"]).resolve()
        require(path.is_relative_to(checkpoint / "validation") and
                "shadow" not in path.relative_to(checkpoint / "validation").parts, "Unexpected validation log path")
        artifact(path, check["log_sha256"], "validation/" + path.relative_to(checkpoint / "validation").as_posix())
    integrity_path = checkpoint / "before_integrity_receipt.json"
    restore_path = checkpoint / "restore_verification_receipt.json"
    integrity, restore = load(integrity_path), load(restore_path)
    require(integrity.get("pass") is True and integrity.get("original_files_matched") == 3192,
            "Original 3,192-file integrity check incomplete")
    require(restore.get("pass") is True and restore.get("restored_files") == 3192,
            "Independent 3,192-file restoration incomplete")
    artifact(integrity_path, member=integrity_path.name)
    artifact(restore_path, member=restore_path.name)
    failed_restore = checkpoint / "restoration_attempt1.json"
    if failed_restore.exists():
        artifact(failed_restore, member=failed_restore.name)

    manifests = {}
    for phase in ("before", "after"):
        folder = checkpoint / phase
        mp, rp = folder / f"{phase}_evidence_manifest.json", folder / f"{phase}_checkpoint_receipt.json"
        manifest, rec = load(mp), load(rp)
        require(manifest["phase"] == rec["phase"] == phase and
                Path(manifest["source_root"]).resolve() == root, "Evidence phase/root mismatch")
        artifact(mp, rec["manifest_sha256"], f"{phase}/{mp.name}")
        artifact(rp, member=f"{phase}/{rp.name}")
        require(Path(rec["manifest_path"]).resolve() == mp, "Manifest receipt points elsewhere")
        files = manifest["files"]
        by_name = {r["path"]: r for r in files}
        require(len(by_name) == len(files) == manifest["file_count"] == rec["file_count"],
                "Evidence inventory count mismatch")
        for name in by_name:
            relative(name)
        archive = manifest["archive"]
        require(rec["archive"] == archive and archive["verified_members"] == len(files),
                "Full raw archive has not completed member verification")
        path = Path(archive["path"]).resolve()
        require(path == folder / f"{phase}_raw_evidence.zip" and
                not path.with_suffix(".zip.partial").exists(), "Raw archive incomplete or at wrong path")
        record = artifact(path, archive["sha256"])
        require(record["bytes"] == archive["bytes"], "Raw archive size mismatch")
        manifests[phase] = by_name
    require(len(manifests["before"]) == 3192, "Unexpected historical denominator")
    for name, prior in manifests["before"].items():
        now = manifests["after"].get(name)
        require(now and all(now[k] == prior[k] for k in ("sha256", "bytes", "mtime_ns")),
                f"Historical evidence changed: {name}")
    artifact(checkpoint / "before/workcell_before.bundle")

    def archived(path, expected=None, member=None):
        record = artifact(path, expected, member)
        rel = path.resolve().relative_to(root).as_posix()
        saved = manifests["after"].get(rel)
        require(saved and saved["sha256"] == record["sha256"] and saved["bytes"] == record["bytes"],
                f"Named artifact missing or different in completed raw archive: {rel}")
        return record

    control_path = repo / "experiments/receipts/continuation-control-1841-receipt.json"
    control = load(control_path)
    known = control["pilot"]["known"]["brake_resume"]
    require(control.get("source_locked") is True and control["independent"]["status"] == "PASS"
            and control["eligible"] is False and control["formal"] is None
            and known["parents"] == 16 and known["completed"] == 0 and known["failed"] == 0,
            "Known control gate differs from the completed negative study")
    control_raw = root / "worktrees/continuation-control/experiment_runs/continuation-control-1841-v1/receipt.json"
    require(load(control_raw) == control, "Tracked control receipt differs from its raw study")
    archived(control_raw)

    timing_path = repo / "experiments/receipts/continuation-timing-v2.json"
    timing = load(timing_path)
    require(timing["decision"] == "TIMING_NOT_PHYSICALLY_QUALIFIED" and
            timing["independent_recount"]["status"] == "VERIFIED" and
            timing["summary"]["parity"]["structural_mismatches"] == 0 and
            timing["physical_intake"]["physical_authorizations"] == 0 and
            timing["summary"]["final_test_used"] is False, "Timing receipt is not the completed negative qualification")
    timing_root = root / "worktrees/continuation-timing"
    qualification = within(timing_root, timing["qualification_path"])
    sealed = load(qualification / "artifact_manifest.json")
    require(sealed == timing["artifact_manifest"], "Timing sealed inventory mismatch")
    archived(qualification / "artifact_manifest.json", timing["artifact_manifest_sha256"])
    for name, digest in sealed.items():
        archived(within(qualification, name), digest)
    archived(timing_root / "local/qualification_independent_recount.json", timing["independent_recount_sha256"])

    native_root = root / "worktrees/continuation-native/experiment_runs"
    matrix, build = native_root / "native-matrix-20261130", native_root / "native-build-20261130"
    native = load(repo / "docs/NATIVE_CONTINUATION_RESULTS_20261130.json")
    require(native["status"] == "COMPLETE_AUDITED_NATIVE_MATRIX" and native["native_runs"] == 60
            and native["independent_scenes"] == 2 and native["repeats"] == 2
            and native["all_raw_audits_pass"] is True, "Native report is incomplete")
    for name, key in (("execution.json", "execution_sha256"), ("evaluation.json", "evaluation_sha256"),
                      ("protocol.json", "protocol_sha256"),
                      ("frozen_source_verification.json", "frozen_source_verification_sha256")):
        archived(matrix / name, native[key],
                 "native/" + name if name in ("protocol.json", "frozen_source_verification.json") else None)
    execution, evaluation, protocol = (load(matrix / n) for n in ("execution.json", "evaluation.json", "protocol.json"))
    runs, results = execution["runs"], evaluation["results"]
    require(execution["status"] == "NATIVE_RUNS_COMPLETE_AWAITING_EVALUATION" and
            execution["native_runs"] == len(runs) == 60 and all(r["returncode"] == 0 for r in runs),
            "Native execution did not complete all sixty runs")
    require(evaluation["status"] == "NATIVE_TRACKING_METRICS_COMPLETE" and
            evaluation["native_run_count"] == len(results) == 60 and evaluation["independent_scene_count"] == 2
            and all(r["operational"]["checks"] == "PASS" for r in results)
            and len({r["name"] for r in runs}) == 60
            and {r["name"] for r in runs} == {r["run"] for r in results}, "Native audit or run inventory mismatch")
    require(load(matrix / "frozen_source_verification.json")["status"] == "PASS", "Native frozen-source audit failed")
    archived(build / "workcell_rgbd_replay_v11", native["binary_sha256"])
    archived(build / "libORB_SLAM3.so", native["producer_library_sha256"])
    archived(build / "producer_patch/atomic_publication.patch", native["patch_sha256"])
    for name in ("build_receipt.json", "preservation_receipt.json", "environment_packages.json"):
        archived(build / name, member="native/build/" + name)
    queue_path = native_root / "native-postmatrix-validation-20261130/queue_assertions_receipt.json"
    queue = load(queue_path)
    require(queue["status"] == "ASSERTION_ENABLED_QUEUE_TEST_PASS" and
            all(s["returncode"] == 0 for s in queue["steps"]) and
            queue["registered_wrapper_sha256_before"] == queue["registered_wrapper_sha256_after"] ==
            native["binary_sha256"], "Assertion-enabled queue check or registered wrapper identity failed")
    archived(queue_path, native["post_matrix_queue_validation"]["receipt_sha256"],
             "native/queue_assertions_receipt.json")

    for name in REPORTS:
        artifact(within(repo, name), member=name)
    for path in sorted((repo / "experiments/receipts").glob("continuation-*")):
        require(path.is_file(), f"Unexpected receipt directory: {path}")
        artifact(path, member=path.relative_to(repo).as_posix())
    for name in sorted(current_source):
        p = PurePosixPath(name)
        if name.startswith("baselines/") and ("manifest" in p.name or "receipt" in p.name):
            artifact(within(repo, name), member=name)

    # Git writes the bundle to an exclusively created stream; a failed partial is retained.
    command = ["git", "-c", "maintenance.auto=false", "-c", "gc.auto=0",
               "-c", f"safe.directory={repo.as_posix()}", "-C", str(repo)]
    with bundle.open("xb") as out:
        subprocess.run(command + ["bundle", "create", "-", "--all"], stdout=out, check=True)
    verified = subprocess.run(command + ["bundle", "verify", str(bundle)],
                              capture_output=True, text=True, check=True)
    heads = {ref: commit for commit, ref in
             (line.split(" ", 1) for line in git(repo, "bundle", "list-heads", str(bundle)).splitlines())}
    require(heads.get("refs/heads/checkpoint/continuation-20261130") == state["head"]
            and all(heads.get("refs/heads/" + b["branch"]) == b["head"]
                    for b in state["branches"].values()), "Bundle branch identities differ")
    require(source_state(repo) == state, "Source refs changed during finalization")
    artifact(bundle, member="after/workcell_after.bundle")
    with bundle.open("rb") as f:
        require(f.readline().startswith(b"# v"), "Invalid bundle header")
        for line in f:
            if line == b"\n":
                break
            require(not line.startswith(b"-"), "Final bundle has external history prerequisites")
    for record in artifacts.values():
        stat = Path(record["original_path"]).stat()
        require((stat.st_size, stat.st_mtime_ns) == (record["bytes"], record["mtime_ns"]),
                "A sealed artifact changed during finalization: " + record["original_path"])
    included_paths = {str(p) for p in members.values()}
    excluded = [dict(original_path=str(within(root, n)), bytes=r["bytes"], sha256=r["sha256"],
                     included_in_compact=False)
                for n, r in manifests["after"].items()
                if (n.startswith("worktrees/continuation-native/experiment_runs/native-build-20261130/")
                    or n.startswith("worktrees/continuation-native/experiment_runs/native-postmatrix-validation-20261130/")
                    or n.startswith("worktrees/continuation-timing/local/runtime/"))
                and str(within(root, n)) not in included_paths]
    receipt = {
        "schema": "workcell-continuation-final-checkpoint-v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(), "status": "SOURCE_AND_EVIDENCE_VERIFIED",
        "root": str(root), "source_repo": str(repo), "final_source": state,
        "validation_source_commit": validation["source_commit"],
        "validation_index_tree": validation["source_index_tree"],
        "documentation_only_changes_after_validation": doc_changes,
        "runtime_and_baseline_bytes_and_inventory_match_validation": True,
        "source_scope": "All Git refs and history in the final bundle; no experiment rerun or physical certification.",
        "original_files_matched": 3192, "restored_files": 3192,
        "after_manifest_files": len(manifests["after"]),
        "gates": {"known_control_completed": known["completed"], "known_control_parents": known["parents"],
                  "formal_control_ran": False, "timing": timing["decision"],
                  "native_runs": 60, "native_independent_scenes": 2, "physical_authorization": False},
        "dataset_scope": {
            "image_bytes_included": False, "datasets_rehashed_by_finalizer": False,
            "scenes": protocol["manifest"]["scenes"],
            "registered_input_and_runtime_paths_sha256": protocol["preflight"]["present_sha256"],
            "provenance": "Original paths and recorded digests from the archived native protocol. Images remain in original dataset storage.",
        },
        "artifacts": list(artifacts.values()),
        "excluded_native_and_third_party_inventory": excluded,
        "excluded_scope": "Full before/after raw ZIPs, native executables, third-party source/binaries/runtime and RGB-D images are not in the compact ZIP. Preserved E-drive paths and hashes are recorded above or in the included after manifest.",
        "bundle_verification": {"returncode": 0, "output": verified.stdout + verified.stderr},
        "compact_archive": {"path": str(compact), "sha256_sidecar": str(sidecar),
                            "members": sorted(members) + ["checkpoint_receipt.json"],
                            "completion_evidence": "The SHA-256 sidecar is created only after every compact member is verified.",
                            "self_hash_note": "The archive contains this receipt; its own digest is stored externally to avoid a circular hash."},
    }
    with receipt_path.open("x", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2, allow_nan=False)
        f.write("\n")
    members["checkpoint_receipt.json"] = receipt_path
    expected = {name: sha(path) for name, path in members.items()}
    for name, path in members.items():
        if name != "checkpoint_receipt.json":
            require(expected[name] == artifacts[str(path)]["sha256"],
                    f"Package member changed after its recorded digest: {name}")
    with zipfile.ZipFile(compact, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, path in sorted(members.items()):
            relative(name)
            z.write(path, name)
    with zipfile.ZipFile(compact) as z:
        require(len(z.namelist()) == len(expected) and set(z.namelist()) == set(expected), "Compact member inventory mismatch")
        for name, digest in expected.items():
            with z.open(name) as f:
                h = hashlib.file_digest(f, "sha256").hexdigest()
            require(h == digest, f"Compact member hash mismatch: {name}")
    require(source_state(repo) == state, "Source refs changed during packaging")
    digest = sha(compact)
    with sidecar.open("x", encoding="ascii") as f:
        f.write(f"{digest}  {compact.name}\n")
    print(json.dumps({"status": "COMPLETE", "checkpoint_receipt": str(receipt_path),
                      "checkpoint_receipt_sha256": sha(receipt_path),
                      "compact_archive": str(compact), "compact_bytes": compact.stat().st_size,
                      "compact_sha256": digest, "final_head": state["head"]}, indent=2))


if __name__ == "__main__":
    main()
