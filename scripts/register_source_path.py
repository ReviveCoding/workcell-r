from __future__ import annotations

from pathlib import Path
import site
import sys

root = Path(__file__).resolve().parents[1]
src = root / "src"
if not src.exists():
    raise SystemExit(f"Missing source directory: {src}")

candidates = []
try:
    candidates.extend(Path(p) for p in site.getsitepackages())
except AttributeError:
    pass
user = site.getusersitepackages()
if user:
    candidates.append(Path(user))

for directory in candidates:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "workcell_r_repo_src.pth"
        target.write_text(str(src) + "\n", encoding="utf-8")
        print(f"Registered source path: {target} -> {src}")
        raise SystemExit(0)
    except PermissionError:
        continue

raise SystemExit("Could not write a .pth file to the active Python environment")
