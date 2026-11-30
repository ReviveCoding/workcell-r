from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
baseline = root / "baselines" / "v0.12_g2_extended"
verifier = baseline / "verify_packaged_results.py"
raise SystemExit(subprocess.call([sys.executable, str(verifier), "--root", str(baseline)]))
