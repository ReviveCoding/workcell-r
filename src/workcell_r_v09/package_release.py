"""Package immutable evidence and portable SLAM files with the exact v0.8 ZIP."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def build(destination):
    destination = Path(destination).resolve()
    if destination.exists():
        raise RuntimeError('Existing package preserved; use a new path.')
    if ROOT in destination.parents:
        raise ValueError('Output ZIP must be outside the versioned source directory.')
    for relative, key, expected in [
        ('results/locked_v09/completion.json', 'complete', True),
        ('results/locked_v09/verification.json', 'status', 'PASS'),
        ('results/locked_diagnostics/diagnostic_completion.json', 'status', 'complete'),
        ('results/measured_runtime/completion.json', 'complete', True),
        ('baseline_preservation_final.json', 'passed', True),
        ('real_slam/results/verification.json', 'status', 'PASS'),
        ('real_slam/results/portable_verification.json', 'status', 'PASS'),
        ('real_slam/results/fault_verification.json', 'status', 'PASS'),
    ]:
        if json.loads((ROOT / relative).read_text())[key] != expected:
            raise RuntimeError('Completion/verification gate failed: ' + relative)
    baseline = WORKSPACE / 'Workcell_R_v08_Experiments_2026-11-25.zip'
    if digest(baseline) != '3ab6bfb4c2754c1536b00ffc3cca43f1ee6356b98f6688b92c32bacf770382fb':
        raise RuntimeError('Original archive changed.')
    required_report = ROOT / 'Workcell_R_v09_Development_Report_KO_2026-11-26.md'
    if not required_report.is_file():
        raise RuntimeError('Final report is missing.')
    manifest_path = ROOT / 'MANIFEST.json'
    if manifest_path.exists():
        raise RuntimeError('Existing release manifest preserved.')
    files = [baseline]
    for path in sorted(ROOT.rglob('*')):
        relative = path.relative_to(ROOT)
        if relative.parts[0] == 'real_slam' or '__pycache__' in relative.parts:
            continue
        if not path.is_file() or path.suffix in {'.pyc', '.tmp'}:
            continue
        if path.is_symlink():
            raise RuntimeError('Unexpected version-directory symlink: ' + str(relative))
        files.append(path)
    slam_root = ROOT / 'real_slam'
    slam_manifest = slam_root / 'portable_manifest.json'
    portable = json.loads(slam_manifest.read_text())
    for item in portable['files']:
        path = slam_root / item['path']
        if (not path.resolve().is_relative_to(slam_root.resolve()) or path.is_symlink()
                or not path.is_file() or path.stat().st_size != item['bytes']
                or digest(path) != item['sha256']):
            raise RuntimeError('Portable SLAM manifest mismatch: ' + item['path'])
        files.append(path)
    files.append(slam_manifest)
    if len(files) != len(set(files)):
        raise RuntimeError('Duplicate package file.')
    items = [{'path': str(path.relative_to(WORKSPACE)), 'bytes': path.stat().st_size,
              'sha256': digest(path)} for path in sorted(files)]
    manifest = {
        'schema': 'workcell-r-v09-delivery-manifest-1',
        'path_base': 'archive root', 'file_count': len(items),
        'total_file_bytes': sum(item['bytes'] for item in items),
        'files': items,
        'scope': 'all delivered files except this manifest itself; original v0.8 archive retained byte-for-byte',
        'baseline_restore': 'python3 workcell_r_v09/prepare_baseline.py',
        'excluded': ['SLAM raw images and external source/build dependencies',
                     'extracted duplicate v0.8 tree', 'Python bytecode and transient files'],
    }
    with manifest_path.open('x') as handle:
        handle.write(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    with zipfile.ZipFile(destination, mode='x', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=True) as archive:
        for path in sorted(files) + [manifest_path]:
            archive.write(path, str(path.relative_to(WORKSPACE)),
                          compress_type=zipfile.ZIP_STORED if path == baseline else zipfile.ZIP_DEFLATED)
    # Recompute every decompressed entry, including the nested baseline archive.
    with zipfile.ZipFile(destination) as archive:
        if len(archive.infolist()) != len(items)+1:
            raise RuntimeError('Unexpected archive member count.')
        for item in items:
            h = hashlib.sha256()
            with archive.open(item['path']) as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b''):
                    h.update(block)
            if h.hexdigest() != item['sha256']:
                raise RuntimeError('Archive read-back mismatch: '+item['path'])
        expected_manifest = manifest_path.read_bytes()
        if archive.read(str(manifest_path.relative_to(WORKSPACE))) != expected_manifest:
            raise RuntimeError('Manifest read-back mismatch.')
    receipt = {'package': str(destination), 'bytes': destination.stat().st_size,
               'sha256': digest(destination), 'archive_members': len(items)+1,
               'manifest_sha256': digest(manifest_path),
               'decompressed_entry_hashes_verified': len(items), 'passed': True}
    receipt_path = destination.with_suffix('.receipt.json')
    with receipt_path.open('x') as handle:
        handle.write(json.dumps(receipt, ensure_ascii=False, indent=2)+'\n')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.out), ensure_ascii=False))
