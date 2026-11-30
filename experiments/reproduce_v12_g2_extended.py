from __future__ import annotations

import argparse
from pathlib import Path

from workcell_r_v12 import feasibility_v12
from workcell_r_v12 import g2_qualification_factorial
from workcell_r_v12 import g2_formal_qualified
from workcell_r_v12 import g2_control_search
from workcell_r_v12 import g2_sensing_geometry
from workcell_r_v12 import g2_dual_envelope
from workcell_r_v12 import g2_backup_capability_sweep
from workcell_r_v12 import g2_box_guard_diagnostic


def main() -> None:
    parser = argparse.ArgumentParser(description="Reproduce Workcell-R v0.12 extended G2 experiments")
    parser.add_argument("--output-root", type=Path, default=Path("reproduced_results"))
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    root = args.output_root.resolve()
    root.mkdir(parents=True, exist_ok=True)

    feasibility_v12.run(root / "g2_feasibility_formal", workers=args.workers)
    g2_qualification_factorial.run(root / "g2_qualification_factorial", per_domain=20, workers=args.workers)
    g2_formal_qualified.run(root / "g2_formal_qualified", workers=args.workers)
    g2_control_search.run(root / "g2_control_search", per_domain=20, workers=args.workers)
    g2_sensing_geometry.run(root / "g2_sensing_geometry", per_domain=20, workers=args.workers)
    g2_dual_envelope.run(root / "g2_dual_envelope", per_domain=20, workers=args.workers)
    g2_backup_capability_sweep.run(root / "g2_backup_capability_sweep", per_domain=10, workers=args.workers)
    g2_box_guard_diagnostic.run(root / "g2_box_guard_diagnostic")

    print(f"Completed. Results written to: {root}")


if __name__ == "__main__":
    main()
