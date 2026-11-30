"""Verify a portable kit and rebuild a workspace without network installation.

Run with ``python -B scripts/restore_portable_workspace.py --kit-root KIT
--destination NEW_DIRECTORY``. Verification alone uses ``--verify-only``.
The kit is read-only. Logs, temporary files, a new virtual environment, and the
restoration receipt are created only in the destination. Experiments and raw
archive extraction are separate operations.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import time

SOURCE_URL = "https://github.com/ReviveCoding/workcell-r.git"
RESEARCH_BRANCH = "checkpoint/continuation-20261130"
PYTHON_VERSION = (3, 13, 14)
BUILD_PINS = {"setuptools": "84.2.1", "wheel": "0.48.0"}
KERNEL_PINS = {"numba": "0.63.1", "llvmlite": "0.46.0"}
RESERVED_NAMES = {"con", "prn", "aux", "nul"} | {
    prefix + digit for prefix in ("com", "lpt") for digit in "123456789¹²³"
}


class RestoreError(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    before = path.stat()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise RestoreError(f"File changed while hashing: {path}")
    return digest.hexdigest()


def member_path(relative: str) -> PurePosixPath:
    if not isinstance(relative, str) or not relative:
        raise RestoreError("Manifest paths must be nonempty strings")
    path = PurePosixPath(relative)
    if (not path.parts or path.is_absolute() or path.as_posix() != relative or
            any(part in (".", "..") for part in path.parts) or
            any(ord(char) < 32 or char in '<>:"\\|?*' for char in relative)):
        raise RestoreError(f"Unsafe manifest path: {relative!r}")
    for part in path.parts:
        if part.endswith((".", " ")) or part.split(".", 1)[0].casefold() in RESERVED_NAMES:
            raise RestoreError(f"Nonportable manifest path: {relative!r}")
    return path


def is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def inventory(root: Path) -> dict[str, tuple[int, int]]:
    result = {}
    for current, directories, names in os.walk(root, followlinks=False):
        for name in directories + names:
            path = Path(current) / name
            if is_link(path):
                raise RestoreError(f"Links are not allowed in the kit: {path}")
            if not path.resolve().is_relative_to(root):
                raise RestoreError(f"Kit path escapes its root: {path}")
        for name in names:
            path = Path(current) / name
            if not path.is_file():
                raise RestoreError(f"Nonregular kit member: {path}")
            relative = path.relative_to(root).as_posix()
            member_path(relative)
            stat = path.stat()
            result[relative] = (stat.st_size, stat.st_mtime_ns)
    return result


def verify_kit(kit: Path) -> dict:
    kit = kit.resolve(strict=True)
    if not kit.is_dir():
        raise RestoreError("Kit root must be a directory")
    manifest_path = kit / "manifest.json"
    if is_link(manifest_path):
        raise RestoreError("Manifest must not be a link")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise RestoreError("Manifest must be a JSON object")
    records = manifest.get("files")
    if not isinstance(records, list) or not records:
        raise RestoreError("Manifest must contain a nonempty files array")
    expected, folded = {}, set()
    for record in records:
        if not isinstance(record, dict):
            raise RestoreError("Invalid manifest file record")
        relative = record.get("path")
        member_path(relative)
        if relative == "manifest.json" or relative.casefold() in folded:
            raise RestoreError(f"Duplicate or self-referential manifest path: {relative}")
        folded.add(relative.casefold())
        size, digest = record.get("bytes"), record.get("sha256")
        if type(size) is not int or size < 0 or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise RestoreError(f"Invalid size or SHA-256: {relative}")
        expected[relative] = record
    observed = inventory(kit)
    if set(observed) != set(expected) | {"manifest.json"}:
        missing = sorted(set(expected) - set(observed))
        extra = sorted(set(observed) - set(expected) - {"manifest.json"})
        raise RestoreError(f"Kit inventory mismatch; missing={missing[:5]}, unlisted={extra[:5]}")
    for relative, record in expected.items():
        path = kit.joinpath(*member_path(relative).parts)
        if observed[relative][0] != record["bytes"] or sha256(path) != record["sha256"]:
            raise RestoreError(f"Kit member verification failed: {relative}")
    if inventory(kit) != observed:
        raise RestoreError("Kit changed during verification")
    return {
        "root": kit,
        "members": expected,
        "snapshot": observed,
        "summary": {
            "verified_at_utc": utc_now(),
            "manifest_sha256": sha256(manifest_path),
            "verified_files": len(expected),
            "verified_bytes": sum(record["bytes"] for record in expected.values()),
        },
    }


def checked_member(verified: dict, relative: str) -> Path:
    path = member_path(relative)
    if relative not in verified["members"]:
        raise RestoreError(f"Required file is not in the verified manifest: {relative}")
    return verified["root"].joinpath(*path.parts)


def check_destination(destination: Path, kit: Path) -> Path:
    if is_link(destination):
        raise RestoreError("Destination must not be a link")
    destination = destination.resolve()
    if destination == kit or destination.is_relative_to(kit) or kit.is_relative_to(destination):
        raise RestoreError("Destination and kit must be separate directories")
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise RestoreError("Destination must be new or empty; partial restorations are retained")
    return destination


def resolve_tool(verified: dict, relative: str, override: str | None) -> tuple[Path, dict]:
    if override:
        found = shutil.which(override) or override
        path = Path(found).resolve(strict=True)
        if not path.is_file():
            raise RestoreError(f"Not an executable file: {path}")
    else:
        path = checked_member(verified, relative)
    return path, {"path": str(path), "sha256": sha256(path), "external_override": bool(override)}


def copy_runtime(verified: dict, relative: str, destination: Path) -> dict:
    member_path(relative)
    prefix = relative + "/"
    expected = {name[len(prefix):]: record for name, record in verified["members"].items()
                if name.startswith(prefix)}
    if not expected:
        raise RestoreError(f"Runtime has no registered files: {relative}")
    source = verified["root"].joinpath(*PurePosixPath(relative).parts)
    target = destination.joinpath(*PurePosixPath(relative).parts)
    started = time.monotonic()
    shutil.copytree(source, target, copy_function=shutil.copy2)
    observed = inventory(target)
    if set(observed) != set(expected):
        raise RestoreError(f"Copied runtime inventory differs: {relative}")
    for name, record in expected.items():
        path = target.joinpath(*PurePosixPath(name).parts)
        if observed[name][0] != record["bytes"] or sha256(path) != record["sha256"]:
            raise RestoreError(f"Copied runtime hash differs: {relative}/{name}")
    return {"source": str(source), "destination": str(target), "files": len(expected),
            "bytes": sum(record["bytes"] for record in expected.values()),
            "all_copied_hashes_match_manifest": True, "elapsed_seconds": time.monotonic() - started}


def scoped_git(git: Path, *repositories: Path) -> list[str | Path]:
    """Trust only the named restored repositories for this Git invocation."""
    command: list[str | Path] = [git, "-c", "safe.directory="]
    for repository in repositories:
        command.extend(["-c", "safe.directory=" + repository.resolve().as_posix()])
    return command


def write_launcher(destination: Path, *, external_git: Path | None = None, research: bool = False) -> Path:
    git_directory = ("Join-Path $workcellWorkspace 'runtime\\windows-git\\cmd'" if external_git is None
                     else "'" + str(external_git.parent).replace("'", "''") + "'")
    content = "\n".join([
        "$ErrorActionPreference = 'Stop'",
        "$workcellWorkspace = $PSScriptRoot",
        "$workcellConfigCount = 0",
        "if (-not [string]::IsNullOrEmpty($env:GIT_CONFIG_COUNT)) {",
        "    if (-not [int]::TryParse($env:GIT_CONFIG_COUNT, [ref]$workcellConfigCount) -or $workcellConfigCount -lt 0 -or $workcellConfigCount -gt 10000) {",
        "        throw 'Existing GIT_CONFIG_COUNT is invalid; no Git configuration was changed.'",
        "    }",
        "}",
        "$workcellPairs = @()",
        "for ($workcellIndex = 0; $workcellIndex -lt $workcellConfigCount; $workcellIndex++) {",
        "    $workcellKey = [Environment]::GetEnvironmentVariable(\"GIT_CONFIG_KEY_$workcellIndex\", 'Process')",
        "    $workcellValue = [Environment]::GetEnvironmentVariable(\"GIT_CONFIG_VALUE_$workcellIndex\", 'Process')",
        "    if ([string]::IsNullOrEmpty($workcellKey) -or $null -eq $workcellValue) {",
        "        throw 'Existing Git process configuration is incomplete; no entries were overwritten.'",
        "    }",
        "    $workcellPairs += ,@($workcellKey, $workcellValue)",
        "}",
        "$workcellRepositories = @('repo'" + (", 'research.git', 'research'" if research else "") + ")",
        "foreach ($workcellRelative in $workcellRepositories) {",
        "    $workcellRepository = [IO.Path]::GetFullPath((Join-Path $workcellWorkspace $workcellRelative)).Replace('\\', '/')",
        "    $workcellPresent = $false",
        "    foreach ($workcellPair in $workcellPairs) {",
        "        if ($workcellPair[0] -eq 'safe.directory' -and $workcellPair[1] -eq $workcellRepository) { $workcellPresent = $true }",
        "    }",
        "    if (-not $workcellPresent) { $workcellPairs += ,@('safe.directory', $workcellRepository) }",
        "}",
        "for ($workcellIndex = $workcellConfigCount; $workcellIndex -lt $workcellPairs.Count; $workcellIndex++) {",
        "    [Environment]::SetEnvironmentVariable(\"GIT_CONFIG_KEY_$workcellIndex\", $workcellPairs[$workcellIndex][0], 'Process')",
        "    [Environment]::SetEnvironmentVariable(\"GIT_CONFIG_VALUE_$workcellIndex\", $workcellPairs[$workcellIndex][1], 'Process')",
        "}",
        "[Environment]::SetEnvironmentVariable('GIT_CONFIG_COUNT', [string]$workcellPairs.Count, 'Process')",
        "$workcellScripts = Join-Path $workcellWorkspace 'repo\\.venv\\Scripts'",
        "$workcellGit = " + git_directory,
        "$env:Path = \"$workcellScripts;$workcellGit;$env:Path\"",
        "$env:VIRTUAL_ENV = Join-Path $workcellWorkspace 'repo\\.venv'",
        "$env:PYTHONNOUSERSITE = '1'",
        "$env:PYTHONDONTWRITEBYTECODE = '1'",
        "Remove-Item Env:PYTHONHOME -ErrorAction SilentlyContinue",
        "Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue",
        "Set-Location (Join-Path $workcellWorkspace 'repo')",
        "Write-Host 'Workcell-R workspace selected. No experiments have been started.'",
        "",
    ])
    path = destination / "Use-Workspace.ps1"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
    return path


def clean_environment(temporary: Path, python: Path, git: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in {"PATH", "VIRTUAL_ENV", "WORKCELL_KERNEL_RUNTIME", "LD_LIBRARY_PATH", "LD_PRELOAD"}
           and not key.upper().startswith(("PYTHON", "PIP_", "GIT_", "NUMBA_", "CONDA_"))}
    if os.name == "nt":
        windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        system_path = os.pathsep.join([str(windows / "System32"), str(windows)])
    else:
        system_path = os.defpath
    env.update({
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1",
        "PIP_CONFIG_FILE": os.devnull, "PIP_NO_INDEX": "1", "PIP_NO_CACHE_DIR": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_REQUIRE_VIRTUALENV": "1",
        "NUMBA_DISABLE_JIT": "0", "NUMBA_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "file",
        "TEMP": str(temporary), "TMP": str(temporary), "TMPDIR": str(temporary),
        "PATH": os.pathsep.join([str(git.parent), str(python.parent), system_path]),
    })
    return env


class CommandLog:
    def __init__(self, destination: Path, env: dict[str, str]):
        self.destination, self.env = destination, env
        self.directory = destination / "restore-logs"
        self.directory.mkdir()
        self.commands: list[dict] = []

    def run(self, label: str, argv: list[str | Path], *, cwd: Path | None = None) -> str:
        command = list(map(str, argv))
        cwd = cwd or self.destination
        record = {"name": label, "argv": command, "cwd": str(cwd), "started_at_utc": utc_now()}
        self.commands.append(record)
        start = time.monotonic()
        try:
            result = subprocess.run(command, cwd=cwd, env=self.env, text=True,
                                    encoding="utf-8", errors="replace", capture_output=True, check=False)
        except OSError as exc:
            record.update(returncode=None, error=str(exc), elapsed_seconds=time.monotonic() - start)
            raise RestoreError(f"Cannot execute {label}: {exc}") from exc
        log = self.directory / f"{len(self.commands):02d}-{label}.log"
        log.write_text(result.stdout + "\n[stderr]\n" + result.stderr, encoding="utf-8")
        record.update(returncode=result.returncode, elapsed_seconds=time.monotonic() - start,
                      log=log.relative_to(self.destination).as_posix(), log_sha256=sha256(log))
        if result.returncode:
            raise RestoreError(f"{label} failed with exit {result.returncode}; see {log}")
        return result.stdout.strip()


def parse_refs(output: str, *, auxiliary: bool = False) -> dict[str, str]:
    refs = {}
    for line in output.splitlines():
        object_id, name = line.split(maxsplit=1)
        auxiliary_name = name in {"HEAD", "main-worktree/HEAD"} or re.fullmatch(r"worktrees/[^/]+/HEAD", name)
        if (name in refs or not (name.startswith("refs/") or auxiliary and auxiliary_name)
                or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", object_id)):
            raise RestoreError("Unexpected bundle reference inventory")
        refs[name] = object_id
    return refs


def archive_head_name(name: str) -> str:
    # Encode every non-alphanumeric separator inside a component, including
    # dots and percent signs, so the mapping is reversible and ref-name safe.
    allowed = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
    encoded = ["".join(chr(byte) if byte in allowed else f"%{byte:02X}"
                       for byte in component.encode("utf-8")) for component in name.split("/")]
    return "refs/archive/bundle-heads/" + "/".join(encoded)


def restore_research(log: CommandLog, git: Path, bundle: Path, destination: Path) -> dict:
    mirror, worktree = destination / "research.git", destination / "research"
    trusted = scoped_git(git, mirror, worktree)
    advertised = parse_refs(log.run("research-bundle-refs", [*trusted, "bundle", "list-heads", bundle]), auxiliary=True)
    expected = {name: oid for name, oid in advertised.items() if name.startswith("refs/")}
    auxiliary_heads = {name: {"object_id": oid, "archive_ref": archive_head_name(name)}
                       for name, oid in advertised.items() if not name.startswith("refs/")}
    if any(record["archive_ref"] in expected for record in auxiliary_heads.values()):
        raise RestoreError("Bundle auxiliary-head archive namespace collides with an existing reference")
    branch = "refs/heads/" + RESEARCH_BRANCH
    if branch not in expected:
        raise RestoreError(f"Research bundle lacks {branch}")
    log.run("research-mirror", [*trusted, "-c", "core.autocrlf=false", "-c", "core.longpaths=true",
                               "clone", "--mirror", "--", bundle, mirror])
    log.run("research-line-endings", [*trusted, "-C", mirror, "config", "--local", "core.autocrlf", "false"])
    log.run("research-long-paths", [*trusted, "-C", mirror, "config", "--local", "core.longpaths", "true"])
    refs_command = [*trusted, "-C", mirror, "for-each-ref", "--format=%(objectname) %(refname)"]
    before = parse_refs(log.run("research-refs-before", refs_command))
    if before != expected:
        raise RestoreError("Research mirror did not retain the complete bundle reference inventory")
    for number, record in enumerate(auxiliary_heads.values(), 1):
        oid = record["object_id"]
        kind = log.run(f"research-head-object-{number}", [*trusted, "-C", mirror, "cat-file", "-t", oid])
        if kind != "commit":
            raise RestoreError("An advertised auxiliary HEAD does not name a commit")
        log.run(f"research-archive-head-{number}", [*trusted, "-C", mirror, "update-ref", "--no-deref",
                                                   record["archive_ref"], oid, "0" * len(oid)])
    retained = expected | {record["archive_ref"]: record["object_id"] for record in auxiliary_heads.values()}
    pinned = parse_refs(log.run("research-refs-pinned", refs_command))
    if pinned != retained:
        raise RestoreError("An advertised bundle HEAD was not preserved as a durable reference")
    # Removing configuration preserves all mirrored refs, including historical
    # remote-tracking refs. No pruning, fetch, push, or garbage collection runs.
    log.run("research-remove-remote", [*trusted, "-C", mirror, "config", "--local", "--remove-section", "remote.origin"])
    log.run("research-worktree", [*trusted, "-C", mirror, "worktree", "add", "--detach", worktree, branch])
    after = parse_refs(log.run("research-refs-after", refs_command))
    if after != retained or log.run("research-remotes", [*trusted, "-C", mirror, "remote"]):
        raise RestoreError("Research references or remote configuration changed unexpectedly")
    return {"mirror": str(mirror), "worktree": str(worktree), "checkout": expected[branch],
            "canonical_refs": expected, "auxiliary_heads": auxiliary_heads,
            "advertised_heads": len(advertised), "preserved_refs": after,
            "remotes": [], "detached_worktree": True}


def read_pins(path: Path, *, hashes: bool = False) -> dict[str, str]:
    logical = path.read_text(encoding="utf-8").replace("\\\n", " ")
    pins = {}
    for line in logical.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pattern = r"([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)"
        if hashes:
            pattern += r"(?:\s+--hash=sha256:[0-9a-f]{64})+"
        match = re.fullmatch(pattern, line)
        if not match:
            raise RestoreError(f"Expected exact offline package pins in {path}: {line[:100]}")
        name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
        if name in pins:
            raise RestoreError(f"Duplicate package pin: {name}")
        pins[name] = match.group(2)
    if not pins:
        raise RestoreError(f"Empty package requirements: {path}")
    return pins


def restore(args: argparse.Namespace, verified: dict) -> dict:
    kit = verified["root"]
    destination = check_destination(args.destination, kit)
    source = checked_member(verified, "source/workcell-r.bundle")
    research = checked_member(verified, "source/workcell-research.bundle") if args.research else None
    wheel_relative = args.wheelhouse or ("wheels/windows-cp313" if os.name == "nt" else "wheels/linux-cp313")
    member_path(wheel_relative)
    lock = checked_member(verified, wheel_relative + "/requirements-offline.txt")
    checked_member(verified, wheel_relative + "/wheelhouse.json")
    pins = read_pins(lock, hashes=True)
    if "pip" not in pins:
        raise RestoreError("Offline lock must include pip")
    python, python_identity = resolve_tool(verified, "runtime/windows-python/python.exe", args.python)
    git, git_identity = resolve_tool(verified, "runtime/windows-git/cmd/git.exe", args.git)
    destination.mkdir(parents=True, exist_ok=True)
    temporary = destination / "restore-temp"
    temporary.mkdir()
    log = CommandLog(destination, clean_environment(temporary, python, git))
    receipt = {"schema": "workcell-portable-restoration-v1", "status": "FAILED",
               "started_at_utc": utc_now(), "kit_root": str(kit), "destination": str(destination),
               "verification": verified["summary"], "tools": {"python": python_identity, "git": git_identity},
               "commands": log.commands, "experiments_executed": False,
               "raw_archives_extracted": False, "environment_rebuilt": False}
    try:
        copied = {}
        receipt["copied_runtimes"] = copied
        for name, relative, overridden in (
            ("python", "runtime/windows-python", args.python),
            ("git", "runtime/windows-git", args.git),
        ):
            if not overridden:
                copied[name] = copy_runtime(verified, relative, destination)
                identity = receipt["tools"][name]
                original = Path(identity["path"])
                relocated = destination / original.relative_to(kit)
                if sha256(relocated) != identity["sha256"]:
                    raise RestoreError(f"Relocated {name} executable differs")
                identity.update(source_path=identity["path"], path=str(relocated), runtime_copied=True)
                if name == "python":
                    python = relocated
                else:
                    git = relocated
        log.env = clean_environment(temporary, python, git)
        probe = log.run("python-runtime", [python, "-I", "-B", "-c",
            "import json,platform,struct,sys,ssl,sqlite3,ctypes,venv; "
            "print(json.dumps({'version':list(sys.version_info[:3]),"
            "'implementation':platform.python_implementation(),'bits':struct.calcsize('P')*8,"
            "'platform':sys.platform,'executable':sys.executable,'base_prefix':sys.base_prefix,'sys_path':sys.path}))"])
        runtime = json.loads(probe)
        receipt["runtime"] = runtime
        if tuple(runtime["version"]) != PYTHON_VERSION or runtime["bits"] != 64 or runtime["implementation"] != "CPython":
            raise RestoreError("This kit requires 64-bit CPython 3.13.14")
        if runtime["platform"] != sys.platform:
            raise RestoreError("Selected Python and restoration host platforms differ")
        if not args.python and not all(Path(path).resolve().is_relative_to(destination) for path in
                                       [runtime["executable"], runtime["base_prefix"], *runtime["sys_path"]] if path):
            raise RestoreError("Copied Python still depends on a path outside the restored workspace")
        repo = destination / "repo"
        trusted = scoped_git(git, repo)
        receipt["git_version"] = log.run("git-version", [*trusted, "--version"])
        refs = parse_refs(log.run("source-bundle-refs", [*trusted, "bundle", "list-heads", source]), auxiliary=True)
        if "refs/heads/main" not in refs:
            raise RestoreError("Source bundle lacks main")
        log.run("source-clone", [*trusted, "-c", "core.autocrlf=false", "-c", "core.longpaths=true",
                                 "clone", "--branch", "main", "--", source, repo])
        log.run("source-line-endings", [*trusted, "-C", repo, "config", "--local", "core.autocrlf", "false"])
        log.run("source-long-paths", [*trusted, "-C", repo, "config", "--local", "core.longpaths", "true"])
        log.run("source-origin", [*trusted, "-C", repo, "remote", "set-url", "origin", SOURCE_URL])
        receipt["source_commit"] = log.run("source-commit", [*trusted, "-C", repo, "rev-parse", "HEAD"])
        if receipt["source_commit"] != refs["refs/heads/main"]:
            raise RestoreError("Source checkout identity differs from the verified bundle")
        required = read_pins(repo / "requirements.txt")
        required.update(read_pins(repo / "requirements-kernels.txt"))
        required.update(BUILD_PINS)
        required.update(KERNEL_PINS)
        if any(pins.get(name) != version for name, version in required.items()):
            raise RestoreError("Offline lock does not match source, kernel, and build requirements")
        if research:
            receipt["research"] = restore_research(log, git, research, destination)
        environment = repo / ".venv"
        log.run("create-environment", [python, "-I", "-B", "-m", "venv", environment])
        active = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        log.env["PATH"] = str(active.parent) + os.pathsep + log.env["PATH"]
        log.env["VIRTUAL_ENV"] = str(environment)
        log.run("install-locked-packages", [active, "-I", "-B", "-m", "pip", "install",
            "--no-index", "--no-cache-dir", "--only-binary=:all:", "--find-links", lock.parent,
            "--require-hashes", "-r", lock])
        log.run("install-project", [active, "-I", "-B", "-m", "pip", "install",
            "--no-index", "--no-cache-dir", "--no-deps", "--no-build-isolation", "-e", repo])
        log.run("dependency-check", [active, "-I", "-B", "-m", "pip", "check"])
        installed = json.loads(log.run("installed-runtime", [active, "-I", "-B", "-c",
            "import importlib.metadata,json,pathlib,sys; "
            "import workcell_r_v12,numba,llvmlite; "
            "from workcell_r_v12 import geometry,supervisor; "
            "root=pathlib.Path(sys.argv[1]).resolve(); "
            "assert pathlib.Path(workcell_r_v12.__file__).resolve().is_relative_to(root/'src'); "
            "assert sys.prefix!=sys.base_prefix; "
            "sys.path.insert(0,str(root/'experiments')); "
            "import continuation_kernels; from numba.core.registry import CPUDispatcher; "
            "assert continuation_kernels.HAVE_NUMBA; "
            "assert isinstance(continuation_kernels._dual_sweep,CPUDispatcher); "
            "continuation_kernels.warmup(); "
            "assert continuation_kernels._dual_sweep.nopython_signatures; "
            "assert continuation_kernels._forecast_lower.nopython_signatures; "
            "print(json.dumps({'executable':sys.executable,'prefix':sys.prefix,"
            "'base_prefix':sys.base_prefix,'source':workcell_r_v12.__file__,'compiled_kernels':True,'jit_warmup_checked':True,"
            "'kernel_signatures':{'dual_sweep':list(map(str,continuation_kernels._dual_sweep.nopython_signatures)),"
            "'forecast_lower':list(map(str,continuation_kernels._forecast_lower.nopython_signatures))},"
            "'packages':{d.metadata['Name']:d.version for d in importlib.metadata.distributions()}}))", repo]))
        observed = {re.sub(r"[-_.]+", "-", name).lower(): version for name, version in installed["packages"].items()}
        if any(observed.get(name) != version for name, version in pins.items()):
            raise RestoreError("Installed package versions differ from the offline lock")
        if not args.python and not Path(installed["base_prefix"]).resolve().is_relative_to(destination):
            raise RestoreError("Virtual environment depends on Python outside the restored workspace")
        if os.name == "nt":
            launcher = write_launcher(destination, external_git=git if args.git else None, research=bool(args.research))
            receipt["workspace_launcher"] = {"path": str(launcher), "sha256": sha256(launcher)}
        receipt.update(installed=installed, environment_rebuilt=True, status="PASS")
    except Exception as exc:
        receipt["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            unchanged = (inventory(kit) == verified["snapshot"] and
                         sha256(kit / "manifest.json") == verified["summary"]["manifest_sha256"])
        except Exception as exc:
            unchanged = False
            receipt["kit_preservation_error"] = str(exc)
        receipt["kit_inventory_and_file_metadata_unchanged"] = unchanged
        if not unchanged:
            receipt["status"] = "FAILED"
            receipt.setdefault("error", "Kit inventory or file metadata changed during restoration")
        receipt["finished_at_utc"] = utc_now()
        receipt_path = destination / "restore_receipt.json"
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        receipt["receipt"] = str(receipt_path)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--research", action="store_true", help="Preserve all research refs and create a detached checkpoint worktree.")
    parser.add_argument("--python", help="Override the bundled interpreter; exact CPython 3.13.14 is required.")
    parser.add_argument("--git", help="Override the bundled Git executable.")
    parser.add_argument("--wheelhouse", help="Verified kit-relative wheel directory for this platform.")
    args = parser.parse_args()
    if not args.verify_only and args.destination is None:
        parser.error("--destination is required for restoration")
    if args.verify_only and (args.destination is not None or args.research):
        parser.error("--verify-only does not accept --destination or --research")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.dont_write_bytecode = True
    try:
        verified = verify_kit(args.kit_root)
        if args.verify_only:
            print(json.dumps({"status": "PASS", "mode": "verify-only", **verified["summary"]}, indent=2))
            return 0
        result = restore(args, verified)
        print(json.dumps({key: result[key] for key in ("status", "destination", "receipt", "environment_rebuilt")}
                         | ({"error": result["error"]} if "error" in result else {}), indent=2))
        return 0 if result["status"] == "PASS" else 1
    except Exception as exc:
        print(json.dumps({"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
