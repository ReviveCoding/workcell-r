from __future__ import annotations

from pathlib import Path
import argparse
import hashlib
import json
import pandas as pd


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    root = args.root.resolve()
    results = root / "results"
    output = root / "verification" / "portable_result_verification.json"
    checks: list[dict] = []

    def check(name: str, condition: bool, detail=None) -> None:
        record = {"name": name, "pass": bool(condition), "detail": detail}
        checks.append(record)
        if not condition:
            raise AssertionError(f"{name}: {detail}")

    fg = pd.read_csv(results / "g2_feasibility_formal" / "feasibility_rows.csv")
    check("formal_global_rows", len(fg) == 1200, len(fg))
    check("formal_global_unique", not fg.duplicated(["parent", "domain", "policy"]).any())
    known = fg[fg.domain.isin(["nominal", "joint_shift"])].groupby("policy").completed.sum().to_dict()
    check("formal_global_known_zero", known == {"F0_global_reference": 0, "FEXP_expanded_library": 0}, known)

    fa = pd.read_csv(results / "g2_qualification_factorial" / "rows.csv")
    check("factorial_rows", len(fa) == 640, len(fa))
    check("factorial_unique", not fa.duplicated(["parent", "domain", "combo"]).any())
    fs = fa.groupby("combo").completed.sum().to_dict()
    check("factorial_MAT", fs.get("MA-T") == 9, fs.get("MA-T"))
    check("factorial_MAST", fs.get("MAST") == 9, fs.get("MAST"))

    fq = pd.read_csv(results / "g2_formal_qualified" / "rows.csv")
    check("formal_qualified_rows", len(fq) == 1200, len(fq))
    check("formal_qualified_unique", not fq.duplicated(["parent", "domain", "arm"]).any())
    q = fq[fq.domain != "out_of_bounds"].groupby("arm").agg(n=("parent", "count"), c=("completed", "sum"), f=("failed", "sum")).to_dict("index")
    check("qualified_known_MAT", q["MA-T"] == {"n": 400, "c": 72, "f": 0}, q["MA-T"])
    check("qualified_known_MAST", q["MAST"] == {"n": 400, "c": 76, "f": 0}, q["MAST"])

    co = pd.read_csv(results / "g2_control_search" / "rows.csv")
    check("control_rows", len(co) == 540, len(co))
    check("control_known_zero", int(co[co.domain != "out_of_bounds"].completed.sum()) == 0)

    se = pd.read_csv(results / "g2_sensing_geometry" / "rows.csv")
    check("sensing_rows", len(se) == 300, len(se))
    check("sensing_known_zero", int(se[se.domain != "out_of_bounds"].completed.sum()) == 0)

    du = pd.read_csv(results / "g2_dual_envelope" / "rows.csv")
    check("dual_rows", len(du) == 300, len(du))
    check("dual_known_zero", int(du[du.domain != "out_of_bounds"].completed.sum()) == 0)

    bs = pd.read_csv(results / "g2_backup_capability_sweep" / "rows.csv")
    check("backup_rows", len(bs) == 600, len(bs))
    check("backup_all_zero", int(bs.completed.sum()) == 0)

    bd = pd.read_csv(results / "g2_box_guard_diagnostic" / "paired.csv")
    check("box_pairs", len(bd) == 40, len(bd))
    check("box_no_margin_loss", float(bd.margin_gain.min()) >= -1e-12, float(bd.margin_gain.min()))

    for name, df in [("global", fg), ("factorial", fa), ("qualified", fq), ("control", co), ("sensing", se), ("dual", du), ("backup", bs)]:
        check(f"{name}_outcomes_nonnull", df.outcome.notna().all())

    files = []
    dirs = [
        "g2_feasibility_formal",
        "g2_qualification_factorial",
        "g2_formal_qualified",
        "g2_control_search",
        "g2_sensing_geometry",
        "g2_dual_envelope",
        "g2_backup_capability_sweep",
        "g2_box_guard_diagnostic",
    ]
    for directory in dirs:
        for path in sorted((results / directory).glob("*")):
            if path.is_file():
                files.append({"path": str(path.relative_to(root)), "bytes": path.stat().st_size, "sha256": sha256(path)})

    result = {"status": "PASS", "checks": checks, "files": files, "counts": {"checks": len(checks), "files": len(files)}}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["counts"], indent=2))


if __name__ == "__main__":
    main()
