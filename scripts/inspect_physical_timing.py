"""Inspect supplied physical timing evidence without running a controller."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"experiments"))
from continuation_physical_timing import inspect_measurements

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--manifest",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    report=inspect_measurements(args.manifest)
    report["verification_scope"]=("Raw-record digest, timestamp agreement, identity and ordering only; "
        "the parser does not independently establish sensor provenance or a physical timing bound")
    content=json.dumps(report,indent=2)+"\n"
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        with args.out.open("x",encoding="utf-8") as handle:
            handle.write(content)
    print(content)
    raise SystemExit(2 if report["status"]=="BLOCKED_PHYSICAL_DISPATCH_DATA" else 0)
