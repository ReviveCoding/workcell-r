"""Restore the exact packaged v0.8 baseline without replacing existing files."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat
import zipfile


WORKSPACE = Path(__file__).resolve().parent.parent
ARCHIVE_NAME = 'Workcell_R_v08_Experiments_2026-11-25.zip'
ARCHIVE_SHA256 = '3ab6bfb4c2754c1536b00ffc3cca43f1ee6356b98f6688b92c32bacf770382fb'


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def prepare(verify_only=False):
    archive = WORKSPACE / ARCHIVE_NAME
    if not archive.is_file() or sha256(archive) != ARCHIVE_SHA256:
        raise RuntimeError('The exact original v0.8 archive is missing or changed.')
    restored = 0
    with zipfile.ZipFile(archive) as source:
        entries = []
        for entry in source.infolist():
            path = PurePosixPath(entry.filename)
            if path.is_absolute() or '..' in path.parts:
                raise RuntimeError('Unsafe archive path: ' + entry.filename)
            if stat.S_ISLNK(entry.external_attr >> 16):
                raise RuntimeError('Archive symlink is not accepted: ' + entry.filename)
            target = WORKSPACE.joinpath(*path.parts)
            if not target.resolve().is_relative_to(WORKSPACE.resolve()):
                raise RuntimeError('Archive target leaves the workspace.')
            if entry.is_dir():
                continue
            data = source.read(entry)
            expected = hashlib.sha256(data).hexdigest()
            if target.exists() and (not target.is_file() or sha256(target) != expected):
                raise RuntimeError('Existing file differs; nothing will be overwritten: ' + entry.filename)
            if verify_only and not target.is_file():
                raise RuntimeError('Baseline has not been extracted: ' + entry.filename)
            entries.append((entry.filename, expected, target))
        if not verify_only:
            for name, expected, target in entries:
                if target.exists():
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                # Exclusive creation preserves any concurrently created file.
                with target.open('xb') as handle:
                    handle.write(source.read(name))
                if sha256(target) != expected:
                    raise RuntimeError('Extracted baseline digest differs: ' + name)
                restored += 1
    return {'passed': True, 'archive_sha256': ARCHIVE_SHA256,
            'checked_archive_files': len(entries), 'restored_files': restored,
            'existing_files_overwritten': 0}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    print(json.dumps(prepare(args.verify_only), indent=2))
