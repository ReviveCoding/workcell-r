"""Portability and preservation checks; no datasets or scientific runs."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/restore_portable_workspace.py"
SPEC = importlib.util.spec_from_file_location("portable_restore", SCRIPT)
restore = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(restore)


def make_kit(root: Path, files: dict[str, bytes] | None = None) -> Path:
    root.mkdir()
    records = []
    for relative, content in (files or {"payload/data.txt": b"preserved"}).items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        records.append({"path": relative, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    (root / "manifest.json").write_text(json.dumps({"files": records}), encoding="utf-8")
    return root


def test_manifest_verifies_exact_bytes_and_inventory_without_modification(tmp_path):
    kit = make_kit(tmp_path / "kit")
    before = restore.inventory(kit)
    result = restore.verify_kit(kit)
    assert result["summary"]["verified_files"] == 1
    assert result["summary"]["verified_bytes"] == len(b"preserved")
    assert restore.inventory(kit) == before


@pytest.mark.parametrize("path", [
    ".", "..", "../escape", "/absolute", "C:/drive", "dir\\file", "dir//file",
    "dir/./file", "dir/../file", "dir/NUL.txt", "aux", "dir/COM1", "dir./file",
    "trailing ", "name\nfile", "file:stream",
])
def test_nonportable_or_escaping_member_paths_are_rejected(path):
    with pytest.raises(restore.RestoreError):
        restore.member_path(path)


@pytest.mark.parametrize("change", ["corrupt", "missing", "unlisted", "case-duplicate", "self-reference", "invalid-size"])
def test_invalid_kit_is_rejected(tmp_path, change):
    kit = make_kit(tmp_path / "kit")
    manifest = kit / "manifest.json"
    data = json.loads(manifest.read_text())
    if change == "corrupt":
        (kit / "payload/data.txt").write_bytes(b"Preserved")
    elif change == "missing":
        (kit / "payload/data.txt").unlink()
    elif change == "unlisted":
        (kit / "unlisted.whl").write_bytes(b"not registered")
    elif change == "case-duplicate":
        data["files"].append(dict(data["files"][0], path="PAYLOAD/DATA.TXT"))
    elif change == "self-reference":
        data["files"][0]["path"] = "manifest.json"
    elif change == "invalid-size":
        data["files"][0]["bytes"] = True
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(restore.RestoreError):
        restore.verify_kit(kit)


def test_links_are_rejected_before_reading_a_member(tmp_path, monkeypatch):
    kit = make_kit(tmp_path / "kit")
    monkeypatch.setattr(restore, "is_link", lambda path: path.name == "data.txt")
    with pytest.raises(restore.RestoreError, match="Links are not allowed"):
        restore.verify_kit(kit)


def test_destination_cannot_overlap_kit_or_existing_work(tmp_path):
    kit = make_kit(tmp_path / "kit")
    for path in (kit, kit / "restored", tmp_path):
        with pytest.raises(restore.RestoreError, match="separate directories"):
            restore.check_destination(path, kit)
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    marker = occupied / "keep.txt"
    marker.write_text("existing")
    with pytest.raises(restore.RestoreError, match="new or empty"):
        restore.check_destination(occupied, kit)
    assert marker.read_text() == "existing"
    assert restore.check_destination(tmp_path / "new", kit) == tmp_path / "new"


def test_offline_lock_requires_exact_versions_and_hashes(tmp_path):
    path = tmp_path / "requirements-offline.txt"
    digest = "1" * 64
    path.write_text(f"pip==26.0 --hash=sha256:{digest}\n"
                    + "scikit_learn==1.8.0 " + "\\" + "\n"
                    + f"    --hash=sha256:{digest}\n")
    assert restore.read_pins(path, hashes=True) == {"pip": "26.0", "scikit-learn": "1.8.0"}
    for line in ("pip>=25", "pip==26.0", "--index-url https://example.invalid", "pkg @ https://example.invalid/a.whl"):
        path.write_text(line)
        with pytest.raises(restore.RestoreError):
            restore.read_pins(path, hashes=True)


def test_inherited_python_pip_and_git_settings_do_not_leak(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "old-source")
    monkeypatch.setenv("PYTHONHOME", "old-runtime")
    monkeypatch.setenv("PIP_EXTRA_INDEX_URL", "https://example.invalid")
    monkeypatch.setenv("GIT_WORK_TREE", "old-worktree")
    env = restore.clean_environment(tmp_path, Path(sys.executable), Path("git"))
    for name in ("PYTHONPATH", "PYTHONHOME", "PIP_EXTRA_INDEX_URL", "GIT_WORK_TREE"):
        assert name not in env
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert env["PIP_NO_INDEX"] == "1"
    assert env["PIP_NO_CACHE_DIR"] == "1"
    assert env["GIT_ALLOW_PROTOCOL"] == "file"
    assert env["TMPDIR"] == str(tmp_path)


def test_runtime_copy_matches_manifest_and_preserves_transfer_kit(tmp_path):
    kit = make_kit(tmp_path / "kit", {
        "runtime/windows-python/python.exe": b"registered executable",
        "runtime/windows-python/Lib/example.py": b"registered library",
    })
    verified = restore.verify_kit(kit)
    before = restore.inventory(kit)
    destination = tmp_path / "new workspace"
    destination.mkdir()
    receipt = restore.copy_runtime(verified, "runtime/windows-python", destination)
    assert receipt["all_copied_hashes_match_manifest"]
    assert receipt["files"] == 2
    assert (destination / "runtime/windows-python/Lib/example.py").read_bytes() == b"registered library"
    assert restore.inventory(kit) == before


def test_runtime_copy_detects_corrupted_destination(tmp_path, monkeypatch):
    kit = make_kit(tmp_path / "kit", {"runtime/windows-python/python.exe": b"original"})
    verified = restore.verify_kit(kit)
    destination = tmp_path / "destination"
    destination.mkdir()
    original_copy = restore.shutil.copy2

    def corrupt(source, target):
        result = original_copy(source, target)
        Path(target).write_bytes(b"Original")
        return result

    monkeypatch.setattr(restore.shutil, "copy2", corrupt)
    with pytest.raises(restore.RestoreError, match="Copied runtime hash differs"):
        restore.copy_runtime(verified, "runtime/windows-python", destination)


def test_windows_launcher_uses_workspace_paths_and_does_not_overwrite(tmp_path):
    path = restore.write_launcher(tmp_path)
    content = path.read_text()
    assert "$workcellWorkspace = $PSScriptRoot" in content
    assert "runtime\\windows-git\\cmd" in content
    assert "repo\\.venv\\Scripts" in content
    assert str(tmp_path) not in content
    assert "$env:Path" in content
    assert "$workcellRepositories = @('repo')" in content
    assert "GIT_CONFIG_COUNT" in content and "SetEnvironmentVariable" in content
    with pytest.raises(FileExistsError):
        restore.write_launcher(tmp_path)


def test_verify_only_cli_writes_no_receipt_or_bytecode(tmp_path):
    kit = make_kit(tmp_path / "kit", {"scripts/restore_portable_workspace.py": SCRIPT.read_bytes()})
    before = restore.inventory(kit)
    result = subprocess.run([sys.executable, "-I", "-B", str(kit / "scripts/restore_portable_workspace.py"),
                             "--kit-root", str(kit), "--verify-only"], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "PASS"
    assert restore.inventory(kit) == before


@pytest.mark.parametrize("different_owner", [False, True])
def test_research_mirror_preserves_every_ref_without_a_push_remote(tmp_path, different_owner):
    git = shutil.which("git")
    assert git, "Git is required for the restoration checks"
    git = Path(git)
    source = tmp_path / "source"
    source.mkdir()
    env = restore.clean_environment(tmp_path, Path(sys.executable), git)

    def command(*args):
        return subprocess.check_output([*restore.scoped_git(git, source), "-c", "user.name=Restore Fixture", "-c",
            "user.email=restore-fixture@example.invalid", "-C", str(source), *map(str, args)],
            env=env, text=True, stderr=subprocess.PIPE).strip()

    command("init", "--initial-branch=main")
    (source / "tracked.txt").write_text("checkpoint")
    command("add", "tracked.txt")
    command("commit", "-m", "fixture checkpoint")
    command("branch", restore.RESEARCH_BRANCH)
    checkpoint = command("rev-parse", "HEAD")
    (source / "tracked.txt").write_text("later branch")
    command("commit", "-am", "fixture later source")
    command("branch", "experiment/retained")
    command("tag", "retained-tag")
    command("update-ref", "refs/remotes/historical/main", "HEAD")
    bundle = tmp_path / "research.bundle"
    command("bundle", "create", bundle, "--all")
    destination = tmp_path / "restored workspace"
    destination.mkdir()
    if different_owner:
        env["GIT_TEST_ASSUME_DIFFERENT_OWNER"] = "1"
        denied = subprocess.run([str(git), "-C", str(source), "rev-parse", "--show-toplevel"],
                                env=env, text=True, capture_output=True)
        assert denied.returncode == 128 and "dubious ownership" in denied.stderr
    log = restore.CommandLog(destination, env)
    result = restore.restore_research(log, git, bundle, destination)
    assert result["checkout"] == checkpoint
    assert result["remotes"] == []
    assert set(result["canonical_refs"]) == {
        "refs/heads/main", "refs/heads/" + restore.RESEARCH_BRANCH,
        "refs/heads/experiment/retained", "refs/tags/retained-tag", "refs/remotes/historical/main",
    }
    assert result["auxiliary_heads"]["HEAD"]["archive_ref"] == "refs/archive/bundle-heads/HEAD"
    assert result["preserved_refs"]["refs/archive/bundle-heads/HEAD"] == command("rev-parse", "HEAD")
    assert (destination / "research/tracked.txt").read_text() == "checkpoint"
    assert not any("push" in row["argv"] or "gc" in row["argv"] for row in log.commands)
    for key, expected in (("core.autocrlf", "false"), ("core.longpaths", "true")):
        actual = subprocess.check_output([*restore.scoped_git(git, destination / "research.git", destination / "research"),
                                          "-C", str(destination / "research.git"),
                                          "config", "--local", key], env=env, text=True).strip()
        assert actual == expected


def test_scoped_git_trusts_only_the_named_repository(tmp_path):
    git = Path(shutil.which("git"))
    env = restore.clean_environment(tmp_path, Path(sys.executable), git)
    repo, other = tmp_path / "repo", tmp_path / "unrelated"
    for path in (repo, other):
        subprocess.run([str(git), "init", "--initial-branch=main", str(path)], env=env,
                       check=True, capture_output=True)
    config = tmp_path / "global-config"
    config.write_text("[user]\n\tname = preserved\n")
    before = (config.read_bytes(), config.stat().st_mtime_ns)
    env.update(GIT_CONFIG_GLOBAL=str(config), GIT_TEST_ASSUME_DIFFERENT_OWNER="1")
    trusted = restore.scoped_git(git, repo)
    good = subprocess.run([*trusted, "-C", repo, "config", "--local", "core.longpaths", "true"],
                          env=env, capture_output=True, text=True)
    denied = subprocess.run([*trusted, "-C", other, "rev-parse", "--show-toplevel"],
                            env=env, capture_output=True, text=True)
    assert good.returncode == 0, good.stderr
    assert denied.returncode == 128 and "dubious ownership" in denied.stderr
    assert (config.read_bytes(), config.stat().st_mtime_ns) == before
    assert "safe.directory=*" not in trusted


@pytest.mark.parametrize("bundle_from_detached", [False, True])
def test_bundle_auxiliary_heads_preserve_detached_orphan_commit(tmp_path, bundle_from_detached):
    git = Path(shutil.which("git"))
    source, detached = tmp_path / "source", tmp_path / "detached"
    source.mkdir()
    env = restore.clean_environment(tmp_path, Path(sys.executable), git)

    def command(directory, *args):
        return subprocess.check_output([*restore.scoped_git(git, source, detached),
            "-c", "user.name=Restore Fixture", "-c", "user.email=restore-fixture@example.invalid",
            "-C", directory, *map(str, args)], env=env, text=True, stderr=subprocess.PIPE).strip()

    command(source, "init", "--initial-branch=main")
    (source / "base.txt").write_text("canonical source")
    command(source, "add", "base.txt")
    command(source, "commit", "-m", "canonical fixture")
    command(source, "branch", restore.RESEARCH_BRANCH)
    command(source, "worktree", "add", "--detach", detached, "HEAD")
    command(detached, "switch", "--orphan", "orphan-evidence")
    (detached / "evidence.txt").write_text("detached evidence only")
    command(detached, "add", "evidence.txt")
    command(detached, "commit", "-m", "detached orphan fixture")
    orphan = command(detached, "rev-parse", "HEAD")
    command(detached, "switch", "--detach", "HEAD")
    command(source, "branch", "-D", "orphan-evidence")
    assert orphan not in command(source, "rev-list", "--branches", "--tags", "--remotes").splitlines()
    bundle = tmp_path / "all.bundle"
    command(detached if bundle_from_detached else source, "bundle", "create", bundle, "--all")
    before = restore.sha256(bundle)
    destination = tmp_path / "restored"
    destination.mkdir()
    env["GIT_TEST_ASSUME_DIFFERENT_OWNER"] = "1"
    result = restore.restore_research(restore.CommandLog(destination, env), git, bundle, destination)
    auxiliary_name = "HEAD" if bundle_from_detached else "worktrees/detached/HEAD"
    archived = result["auxiliary_heads"][auxiliary_name]
    assert archived["object_id"] == orphan
    assert result["preserved_refs"][archived["archive_ref"]] == orphan
    assert len(result["canonical_refs"]) == 2
    assert len(result["auxiliary_heads"]) == 2
    assert result["advertised_heads"] == len(result["preserved_refs"]) == 4
    mirror = destination / "research.git"
    content = subprocess.check_output([*restore.scoped_git(git, mirror), "-C", mirror,
        "show", archived["archive_ref"] + ":evidence.txt"], env=env, text=True)
    assert content == "detached evidence only"
    assert restore.sha256(bundle) == before
