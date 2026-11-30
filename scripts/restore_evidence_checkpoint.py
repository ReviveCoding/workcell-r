"""Verify or restore a Workcell-R raw evidence archive from its manifest."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import zipfile

def digest(stream) -> str:
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1048576), b""):
        h.update(block)
    return h.hexdigest()

def file_sha(path: Path) -> str:
    with path.open("rb") as f:
        return digest(f)

def target(root: Path, relative: str) -> Path:
    rel = PurePosixPath(relative)
    if rel.is_absolute() or ".." in rel.parts or ":" in relative:
        raise ValueError(f"Invalid archive member path: {relative}")
    path = (root / Path(*rel.parts)).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Destination escape: {relative}")
    # Keep containment validation in the canonical namespace, then use the
    # Windows extended-length namespace for deeply nested evidence members.
    if os.name == "nt" and not str(path).startswith("\\\\?\\"):
        value = str(path)
        path = Path("\\\\?\\UNC\\" + value[2:] if value.startswith("\\\\") else "\\\\?\\" + value)
    return path

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--archive", type=Path)
    ap.add_argument("--destination", type=Path)
    ap.add_argument("--source", type=Path, help="Check current original bytes and mtimes.")
    args = ap.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    records = manifest["files"]
    if len({r["path"] for r in records}) != len(records):
        raise ValueError("Duplicate manifest paths")
    verified, restored, source_matched = 0, 0, 0
    if args.archive:
        if file_sha(args.archive) != manifest["archive"]["sha256"]:
            raise ValueError("Archive SHA-256 mismatch")
        root = args.destination.resolve() if args.destination else None
        with zipfile.ZipFile(args.archive) as z:
            if sorted(z.namelist()) != sorted(r["path"] for r in records):
                raise ValueError("Archive inventory mismatch")
            for rec in records:
                with z.open(rec["path"]) as stream:
                    if digest(stream) != rec["sha256"]:
                        raise ValueError(f"Member SHA-256 mismatch: {rec['path']}")
                if z.getinfo(rec["path"]).file_size != rec["bytes"]:
                    raise ValueError(f"Member size mismatch: {rec['path']}")
                verified += 1
                if root:
                    dest = target(root, rec["path"])
                    if dest.exists():
                        if not dest.is_file() or file_sha(dest) != rec["sha256"]:
                            raise ValueError(f"Existing different destination: {dest}")
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(rec["path"]) as stream, dest.open("xb") as out:
                        for block in iter(lambda: stream.read(1048576), b""):
                            out.write(block)
                    if file_sha(dest) != rec["sha256"]:
                        raise ValueError(f"Restored bytes mismatch: {dest}")
                    restored += 1
    if args.source:
        root = args.source.resolve()
        for rec in records:
            p = target(root, rec["path"])
            if not p.is_file() or p.stat().st_size != rec["bytes"] or file_sha(p) != rec["sha256"]:
                raise ValueError(f"Original evidence changed: {rec['path']}")
            if p.stat().st_mtime_ns != rec["mtime_ns"]:
                raise ValueError(f"Original evidence mtime changed: {rec['path']}")
            source_matched += 1
    if not args.archive and not args.source:
        raise ValueError("Select an archive or source to verify")
    print(json.dumps({"pass": True, "manifest_files": len(records),
                      "archive_members_verified": verified, "restored_files": restored,
                      "original_files_matched": source_matched}, indent=2))

if __name__ == "__main__":
    main()
