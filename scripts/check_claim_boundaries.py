from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
TARGETS = [ROOT / "docs", ROOT / "README.md", ROOT / "CHANGELOG.md"]
PATTERNS = {
    "counterfactual_as_release": re.compile(r"(MA-T|MAST).{0,80}(release[- ]ready|production[- ]ready|real[- ]system)", re.I | re.S),
    "zero_failure_as_safety": re.compile(r"zero failures?.{0,60}(proves|guarantees|certifies).{0,30}(safe|safety)", re.I | re.S),
    "tracking_as_task_ready": re.compile(r"tracking OK.{0,60}(task[- ]ready|task frame recovered)", re.I | re.S),
}

violations = []
for target in TARGETS:
    files = [target] if target.is_file() else list(target.rglob("*.md"))
    for file in files:
        text = file.read_text(encoding="utf-8")
        for name, pattern in PATTERNS.items():
            if pattern.search(text):
                violations.append({"file": str(file.relative_to(ROOT)), "pattern": name})

if violations:
    print("Claim-boundary scan failed:")
    for item in violations:
        print(item)
    raise SystemExit(1)
print("Claim-boundary scan PASS")
