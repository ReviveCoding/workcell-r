from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / "baselines" / "v0.12_g2_extended"
EXCLUDED_PARTS = {
    ".git",
    ".venv",
    "local",
    "artifacts",
    "datasets",
    "scratch",
    "reproduced_results",
    "experiment_runs",
    "__pycache__",
    ".pytest_cache",
}


def run(cmd: list[str], *, cwd: Path = ROOT, env: dict[str, str] | None = None) -> int:
    print("+", " ".join(cmd))
    completed = subprocess.run(cmd, cwd=cwd, env=env, check=False)
    return int(completed.returncode)


def require_success(code: int, message: str) -> None:
    if code != 0:
        raise SystemExit(f"{message} (exit={code})")


def run_baseline_verifier() -> int:
    verifier = BASELINE / "verify_packaged_results.py"
    if not verifier.exists():
        raise SystemExit(f"Missing baseline verifier: {verifier}")
    receipt = BASELINE / "verification" / "portable_result_verification.json"
    original = receipt.read_bytes() if receipt.exists() else None
    try:
        code = run([sys.executable, str(verifier), "--root", str(BASELINE)])
        if receipt.exists():
            local = ROOT / "local"
            local.mkdir(exist_ok=True)
            (local / "last_baseline_verification.json").write_bytes(receipt.read_bytes())
        return code
    finally:
        if original is None:
            receipt.unlink(missing_ok=True)
        else:
            receipt.write_bytes(original)


def command_test(_: argparse.Namespace) -> None:
    env = os.environ.copy()
    if os.name == "nt":
        temp_root = ROOT / "local" / "pytest-temp"
        temp_root.mkdir(parents=True, exist_ok=True)
        env.setdefault("PYTEST_DEBUG_TEMPROOT", str(temp_root))
    require_success(
        run([sys.executable, "-m", "pytest", "-q", "src/workcell_r_v12/tests"], env=env),
        "Tests failed",
    )


def command_verify_baseline(_: argparse.Namespace) -> None:
    require_success(run_baseline_verifier(), "Baseline verification failed")


def _version(module_name: str) -> str:
    module = importlib.import_module(module_name)
    return str(getattr(module, "__version__", "unknown"))


def command_preflight(_: argparse.Namespace) -> None:
    local = ROOT / "local"
    local.mkdir(exist_ok=True)
    checks: list[dict[str, object]] = []

    def add(name: str, ok: bool, detail: object) -> None:
        checks.append({"name": name, "pass": bool(ok), "detail": detail})

    py = sys.version_info
    add("python_version", (3, 12) <= (py.major, py.minor) < (3, 14), sys.version)

    expected = {
        "numpy": "2.3.5",
        "scipy": "1.17.0",
        "pandas": "2.2.3",
        "sklearn": "1.8.0",
        "joblib": "1.5.3",
    }
    for module_name, wanted in expected.items():
        try:
            actual = _version(module_name)
            add(f"dependency_{module_name}", actual == wanted, {"expected": wanted, "actual": actual})
        except Exception as exc:  # noqa: BLE001
            add(f"dependency_{module_name}", False, repr(exc))
    try:
        actual_pytest = _version("pytest")
        add(
            "dependency_pytest",
            actual_pytest.split(".", 1)[0] == "9",
            {"expected": "9.x", "tested_pin": "9.2.0", "actual": actual_pytest},
        )
    except Exception as exc:  # noqa: BLE001
        add("dependency_pytest", False, repr(exc))

    for path in [
        ROOT / "CONTRIBUTING.md",
        ROOT / "src" / "workcell_r_v12",
        BASELINE / "results",
        BASELINE / "verification",
        BASELINE / "verify_packaged_results.py",
    ]:
        add(f"path_{path.name}", path.exists(), str(path))

    git = shutil.which("git")
    add("git_available", git is not None, git)

    usage = shutil.disk_usage(ROOT)
    add(
        "disk_free",
        usage.free >= 2 * 1024**3,
        {"free_bytes": usage.free, "recommended_minimum_bytes": 2 * 1024**3},
    )

    baseline_code = run_baseline_verifier()
    add("baseline_verification", baseline_code == 0, baseline_code)

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "repository": str(ROOT),
        "status": "PASS" if all(c["pass"] for c in checks) else "FAIL",
        "checks": checks,
    }
    out = local / "preflight_report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if report["status"] != "PASS":
        raise SystemExit("Preflight failed. See local/preflight_report.json")


def iter_manifest_files() -> list[Path]:
    paths: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if any(part in EXCLUDED_PARTS for part in relative.parts):
            continue
        if path.suffix == ".pyc":
            continue
        paths.append(path)
    return sorted(paths)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def command_freeze_manifest(args: argparse.Namespace) -> None:
    output_dir = ROOT / "manifests"
    output_dir.mkdir(exist_ok=True)
    stamp = args.name or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    records = []
    for path in iter_manifest_files():
        records.append(
            {
                "path": str(path.relative_to(ROOT)).replace(os.sep, "/"),
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
        )
    payload = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "repository": str(ROOT),
        "file_count": len(records),
        "files": records,
    }
    output = output_dir / f"repo_manifest_{stamp}.json"
    output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {output} with {len(records)} files")


def command_reproduce(args: argparse.Namespace) -> None:
    script = ROOT / "experiments" / "reproduce_v12_g2_extended.py"
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    current = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + current if current else "")
    require_success(
        run(
            [
                sys.executable,
                str(script),
                "--output-root",
                str(output),
                "--workers",
                str(args.workers),
            ],
            env=env,
        ),
        "G2 reproduction failed",
    )


def slugify(value: str) -> str:
    cleaned = []
    for char in value.strip().lower():
        if char.isalnum():
            cleaned.append(char)
        elif cleaned and cleaned[-1] != "-":
            cleaned.append("-")
    return "".join(cleaned).strip("-") or "experiment"


def command_new_experiment(args: argparse.Namespace) -> None:
    slug = slugify(args.name)
    root = ROOT / "experiment_runs" / slug
    if root.exists():
        raise SystemExit(f"Experiment directory already exists: {root}")
    root.mkdir(parents=True)
    template = (ROOT / "templates" / "EXPERIMENT_PLAN.md").read_text(encoding="utf-8")
    plan = template.replace("{{EXPERIMENT_NAME}}", args.name).replace(
        "{{CREATED_AT}}", datetime.now(timezone.utc).isoformat()
    )
    (root / "EXPERIMENT_PLAN.md").write_text(plan, encoding="utf-8")
    config = {
        "experiment_name": args.name,
        "slug": slug,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "DESIGNED",
        "baseline": "v0.12-g2-extended",
        "benchmark_id": None,
        "notes": [],
    }
    (root / "experiment.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    for directory in ["results", "logs", "manifests", "review"]:
        (root / directory).mkdir()
    print(f"Created {root}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Workcell-R research task runner")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("preflight", help="Check environment and frozen baseline")
    p.set_defaults(func=command_preflight)

    p = sub.add_parser("test", help="Run v0.12 tests")
    p.set_defaults(func=command_test)

    p = sub.add_parser("verify-baseline", help="Recompute frozen baseline checks")
    p.set_defaults(func=command_verify_baseline)

    p = sub.add_parser("freeze-manifest", help="Hash repository evidence")
    p.add_argument("--name", default=None)
    p.set_defaults(func=command_freeze_manifest)

    p = sub.add_parser("reproduce-g2", help="Rerun all extended G2 experiments")
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--output", default="local/artifacts/reproduced_g2")
    p.set_defaults(func=command_reproduce)

    p = sub.add_parser("new-experiment", help="Create an experiment workspace")
    p.add_argument("--name", required=True)
    p.set_defaults(func=command_new_experiment)

    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
