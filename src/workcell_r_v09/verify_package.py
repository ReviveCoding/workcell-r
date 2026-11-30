"""Read-only SHA256 and size verification of the delivered v0.9 package."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent


def verify():
    manifest = json.loads((ROOT / 'MANIFEST.json').read_text())
    failures = []
    for item in manifest['files']:
        target = WORKSPACE / item['path']
        if not target.resolve().is_relative_to(WORKSPACE.resolve()):
            failures.append({'path': item['path'], 'reason': 'path outside workspace'})
            continue
        if not target.is_file() or target.stat().st_size != item['bytes']:
            failures.append({'path': item['path'], 'reason': 'missing or changed size'})
            continue
        h = hashlib.sha256()
        with target.open('rb') as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b''):
                h.update(block)
        if h.hexdigest() != item['sha256']:
            failures.append({'path': item['path'], 'reason': 'changed SHA256'})
    return {'passed': not failures, 'checked_files': len(manifest['files']),
            'failures': failures,
            'scope': 'file integrity against packaged manifest; not external timestamp authentication'}


if __name__ == '__main__':
    result = verify()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['passed'] else 1)
