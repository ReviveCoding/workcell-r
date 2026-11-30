"""Preserve research evidence without modifying its source artifacts.

This distribution collects the research paths listed below. Earlier sealed
checkpoints retain their original inventories and are restored from those
inventories rather than regenerated with this script.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache"}
HISTORICAL = [
    "repo/baselines", "repo/experiment_runs", "manifests",
    "worktrees/timing/experiment_runs",
    "worktrees/operational-envelope/experiment_runs",
    "worktrees/global-viability/experiment_runs",
    "worktrees/real-actuator-pht/experiment_runs",
    "worktrees/native-slam-abc/experiment_runs",
    "worktrees/integration/experiment_runs",
    "worktrees/selector/experiment_runs",
    "worktrees/review/experiment_runs",
    "worktrees/priority-g2/experiment_runs",
]
CONTINUATION = [
    "worktrees/continuation-native/experiment_runs",
    "worktrees/continuation-control/experiment_runs",
    "worktrees/continuation-timing/experiment_runs",
    "worktrees/continuation-timing/local",
]

def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()

def files_under(root: Path, relative: str):
    base = root / relative
    if not base.exists():
        return
    for current, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            path = Path(current) / name
            if path.is_symlink():
                raise RuntimeError(f"Unexpected link in evidence: {path}")
            if path.is_file():
                yield path

def git(root: Path, *args: str) -> str:
    repo = root / "repo"
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], text=True, encoding="utf-8"
    ).strip()

def create(root: Path, output: Path, phase: str, archive: bool) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = output / f"{phase}_evidence_manifest.json"
    archive_path = output / f"{phase}_raw_evidence.zip"
    if manifest_path.exists() or archive_path.exists():
        raise RuntimeError("Refusing to overwrite an existing checkpoint")
    groups = HISTORICAL + (CONTINUATION if phase == "after" else [])
    records, seen, counts, missing = [], set(), {}, []
    for group in groups:
        if not (root / group).exists():
            missing.append(group)
            continue
        n, total = 0, 0
        for path in files_under(root, group):
            rel = path.relative_to(root).as_posix()
            if rel in seen:
                continue
            seen.add(rel)
            before = path.stat()
            sha = digest(path)
            after = path.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise RuntimeError(f"Evidence changed while hashing: {path}")
            records.append({"path": rel, "bytes": after.st_size, "sha256": sha,
                            "mtime_ns": after.st_mtime_ns})
            n += 1
            total += after.st_size
        counts[group] = {"files": n, "bytes": total}
    payload = {
        "schema": "workcell-evidence-checkpoint-v1", "phase": phase,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_root": str(root), "file_count": len(records),
        "total_bytes": sum(r["bytes"] for r in records),
        "groups": counts, "missing_optional_groups": missing,
        "git_refs": git(root, "show-ref"), "worktrees": git(root, "worktree", "list", "--porcelain"),
        "files": records,
    }
    if archive:
        partial = archive_path.with_suffix(".zip.partial")
        with zipfile.ZipFile(partial, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for i, rec in enumerate(records, 1):
                path = root / rec["path"]
                before = path.stat()
                if (before.st_size, before.st_mtime_ns) != (rec["bytes"], rec["mtime_ns"]):
                    raise RuntimeError(f"Evidence changed before archive: {path}")
                z.write(path, rec["path"])
                if i % 1000 == 0:
                    print(json.dumps({"archived": i, "total": len(records)}), flush=True)
        with zipfile.ZipFile(partial) as z:
            if len(z.infolist()) != len(records):
                raise RuntimeError("Archive member count mismatch")
            for rec in records:
                with z.open(rec["path"]) as f:
                    h = hashlib.sha256()
                    for block in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(block)
                if h.hexdigest() != rec["sha256"]:
                    raise RuntimeError(f"Archived bytes mismatch: {rec['path']}")
        partial.replace(archive_path)
        payload["archive"] = {"path": str(archive_path), "bytes": archive_path.stat().st_size,
                              "sha256": digest(archive_path), "verified_members": len(records)}
    manifest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    result = {k: v for k, v in payload.items() if k not in {"files", "git_refs", "worktrees"}}
    result["manifest_path"] = str(manifest_path)
    result["manifest_sha256"] = digest(manifest_path)
    (output / f"{phase}_checkpoint_receipt.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--phase", choices=["before", "after"], required=True)
    ap.add_argument("--archive", action="store_true")
    args = ap.parse_args()
    print(json.dumps(create(args.root.resolve(), args.output.resolve(), args.phase, args.archive), indent=2))

if __name__ == "__main__":
    main()
