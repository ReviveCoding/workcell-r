"""Run the registered global viability study with per-parent restart checkpoints."""
import argparse
from contextlib import contextmanager
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import tempfile
import uuid

import run_global_viability as study


PHASES = (("smoke", "primary"), ("pilot", "primary"), ("pilot", "coarse"), ("pilot", "fine"))
FORMAL = ("formal_parents", "primary")


@contextmanager
def exclusive(path):
    with path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def file_hash(path):
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def atomic_json(path, value, *, compressed=False):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            if compressed:
                with gzip.GzipFile(fileobj=handle, mode="wb", filename="", mtime=0) as stream:
                    with io.TextIOWrapper(stream, encoding="utf-8") as text:
                        json.dump(value, text, allow_nan=False, separators=(",", ":"))
            else:
                handle.write((json.dumps(value, allow_nan=False, indent=2) + "\n").encode())
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        if os.name == "posix":
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def validate_row(row, domain, seed):
    index = study.index_row(row)
    timings = row["controller_s"]
    if (index["parent"] != str(seed) or index["domain"] != domain
            or len(timings) != len(row["record"]["trace"])
            or not all(math.isfinite(t) and t >= 0 for t in timings)):
        raise ValueError("Invalid parent record")


def cached_parent(raw, marker, key, domain, seed):
    if not marker.is_file() or not raw.is_file():
        return None
    try:
        note = json.loads(marker.read_text(encoding="utf-8"))
        if note["key"] != key or file_hash(raw) != note["sha256"]:
            return None
        with gzip.open(raw, "rt", encoding="utf-8") as handle:
            row = json.load(handle)
        validate_row(row, domain, seed)
        return row
    except (ValueError, KeyError, TypeError, EOFError, gzip.BadGzipFile):
        return None


def run_phase(out, phase, grid, lock, identity, sealed):
    if study.source_manifest() != lock:
        raise ValueError("Source changed before phase")
    name = f"{phase}-{grid}"
    target = out / name
    notes = out / "checkpoints" / name
    if not sealed:
        target.mkdir(exist_ok=True)
        notes.mkdir(parents=True, exist_ok=True)
    rows = []
    for domain, seed in study.roster(phase):
        raw = target / f"{seed}.json.gz"
        marker = notes / f"{seed}.json"
        key = [identity, phase, grid, domain, seed]
        row = cached_parent(raw, marker, key, domain, seed)
        if row is None:
            if sealed:
                raise ValueError(f"Invalid parent checkpoint in completed run: {raw}")
            if marker.exists() or raw.exists():
                quarantine = notes / ("incomplete-" + uuid.uuid4().hex)
                quarantine.mkdir()
                for path in (marker, raw):
                    if path.exists():
                        path.rename(quarantine / path.name)
            row = study.run_parent(domain, seed, grid)
            validate_row(row, domain, seed)
            atomic_json(raw, row, compressed=True)
            atomic_json(marker, dict(key=key, sha256=file_hash(raw)))
        rows.append(row)
    if study.source_manifest() != lock:
        raise ValueError("Source changed during phase")
    result = dict(before=study.digest(lock), after=study.digest(lock), summary=study.summary(rows),
                  by_domain={domain: study.summary([r for r in rows if r["record"]["domain"] == domain])
                             for domain in sorted({r["record"]["domain"] for r in rows})},
                  certificates=[study.index_row(r) for r in rows])
    path = target / "summary.json"
    if sealed:
        if study.digest(json.loads(path.read_text())) != study.digest(result):
            raise ValueError(f"Changed summary for {name}")
    else:
        atomic_json(path, result)
    return result


def run(out, resume=False):
    metadata = out / "checkpoint-protocol.json"
    if resume:
        if not metadata.is_file():
            raise ValueError("No restart protocol in this output directory")
    else:
        out.mkdir(parents=True, exist_ok=False)
    with exclusive(out / ".writer.lock"):
        lock = study.source_manifest()
        driver = hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        identity = dict(version=1, driver=driver, source=study.digest(lock),
                        grids={name: study.registration(grid) for name, grid in study.GRIDS.items()},
                        rosters={phase: study.roster(phase) for phase, _ in (*PHASES, FORMAL)})
        identity_hash = study.digest(identity)
        source_lock = out / "source-lock.json"
        if resume:
            if (study.digest(json.loads(metadata.read_text())) != identity_hash
                    or json.loads(source_lock.read_text()) != lock):
                raise ValueError("Run protocol, roster, grid or source differs")
        else:
            atomic_json(source_lock, lock)
            atomic_json(metadata, identity)
        receipt_path = out / "receipt.json"
        sealed = receipt_path.exists()
        results = {}
        receipt = dict(evidence="synthetic development", registration=study.registration(study.Grid()),
                       source_sha256_lf=lock, source_digest=study.digest(lock), seed_audit=study.seed_audit(),
                       checkpoint_protocol_sha256=identity_hash, fixtures=study.fixtures(), phases=results)
        for phase, grid in PHASES:
            results[f"{phase}-{grid}"] = run_phase(out, phase, grid, lock, identity_hash, sealed)
        pilot = results["pilot-primary"]["summary"]
        if study.promising(pilot):
            results["formal_parents-primary"] = run_phase(out, *FORMAL, lock, identity_hash, sealed)
        receipt["expanded_run"] = study.promising(pilot)
        receipt["certified_pilot_parents"] = pilot["classifications"].get(study.EMPTY, 0)
        if sealed:
            if study.digest(json.loads(receipt_path.read_text())) != study.digest(receipt):
                raise ValueError("Completed receipt differs")
        else:
            atomic_json(receipt_path, receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    run(args.output, args.resume)
