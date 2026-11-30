"""Validate the continuation on a shadow copy while preserving frozen evidence."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1048576), b""):
            h.update(b)
    return h.hexdigest()

def baseline_snapshot(repo: Path) -> dict:
    root = repo / "baselines" / "v0.12_g2_extended"
    return {p.relative_to(repo).as_posix(): {
        "sha256": sha(p), "bytes": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns
    } for p in sorted(root.rglob("*")) if p.is_file()}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--extra-test", action="append", default=[])
    ap.add_argument("--kernel-runtime", type=Path)
    args = ap.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    shadow = output / "shadow"
    shadow.mkdir()
    base_before = baseline_snapshot(repo)
    git = ["git", "-c", f"safe.directory={repo.as_posix()}", "-C", str(repo)]
    def git_state():
        return {name: subprocess.check_output(git + command, text=True).strip()
                for name, command in (("head", ["rev-parse", "HEAD"]),
                                      ("index_tree", ["write-tree"]),
                                      ("status", ["status", "--porcelain"]))}
    git_before = git_state()
    tracked = subprocess.check_output(git + ["ls-files", "-z"]).decode("utf-8").split("\0")
    source_files = {}
    for name in tracked:
        if not name:
            continue
        src, dst = repo / name, shadow / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        source_files[name] = sha(src)
        if sha(dst) != source_files[name]:
            raise RuntimeError(f"Shadow copy differs: {name}")
    env = os.environ.copy()
    env.update({
        "PYTHONPATH": os.pathsep.join([str(shadow / "src"), str(shadow / "experiments")]),
        "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    commands = [
        ("full_suite", [sys.executable, "workcell.py", "test"]),
        ("baseline", [sys.executable, "workcell.py", "verify-baseline"]),
        ("preflight", [sys.executable, "workcell.py", "preflight"]),
    ]
    if args.kernel_runtime:
        env["WORKCELL_KERNEL_RUNTIME"] = str(args.kernel_runtime.resolve())
        commands.insert(0, ("native_kernel_runtime", [sys.executable, "-c",
            "from continuation_kernels import HAVE_NUMBA; "
            "assert HAVE_NUMBA, 'Compiled kernel runtime absent'; "
            "import numba,llvmlite,json; "
            "assert numba.__version__ == '0.63.1'; "
            "assert llvmlite.__version__ == '0.46.0'; "
            "print(json.dumps({'numba':numba.__version__,"
            "'llvmlite':llvmlite.__version__,'module':numba.__file__}))"]))
    for i, path in enumerate(args.extra_test):
        commands.append((f"focused_{i}", [sys.executable, "-m", "pytest", "-q", path]))
    results = []
    for name, command in commands:
        log = output / f"{name}.log"
        started = datetime.now(timezone.utc).isoformat()
        with log.open("w", encoding="utf-8") as stream:
            proc = subprocess.run(command, cwd=shadow, env=env, stdout=stream,
                                  stderr=subprocess.STDOUT, check=False)
        rec = {"name": name, "command": command, "started_at_utc": started,
               "returncode": proc.returncode, "log": str(log), "log_sha256": sha(log)}
        results.append(rec)
        print(json.dumps(rec), flush=True)
    unchanged = baseline_snapshot(repo) == base_before
    source_unchanged = all(sha(repo / name) == digest for name, digest in source_files.items())
    git_unchanged = git_state() == git_before
    receipt = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_commit": git_before["head"],
        "source_repo": str(repo), "shadow": str(shadow), "python": sys.version,
        "source_index_tree": git_before["index_tree"],
        "source_git_status": git_before["status"],
        "source_git_state_unchanged_during_validation": git_unchanged,
        "validated_source_sha256": source_files,
        "source_files_unchanged_during_validation": source_unchanged,
        "optional_kernel_runtime": env.get("WORKCELL_KERNEL_RUNTIME"),
        "source_baseline_file_count": len(base_before),
        "source_baseline_bytes_and_mtimes_unchanged": unchanged,
        "checks": results,
        "pass": unchanged and source_unchanged and git_unchanged and all(x["returncode"] == 0 for x in results),
    }
    (output / "validation_receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in receipt.items() if k not in {"checks", "validated_source_sha256", "source_git_status"}}, indent=2))
    raise SystemExit(0 if receipt["pass"] else 1)

if __name__ == "__main__":
    main()
