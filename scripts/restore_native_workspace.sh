#!/usr/bin/env bash
set -euo pipefail

# Restore a separately supplied native evidence bundle into a new Linux directory.
# This performs dependency installation and loader checks, not a SLAM experiment.
python3 - "$@" <<'PY'
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone

parser = argparse.ArgumentParser(description='Restore and verify a native Workcell-R bundle.')
parser.add_argument('--bundle-dir', type=Path, required=True)
parser.add_argument('--destination', type=Path, required=True)
parser.add_argument('--kit-root', type=Path)
args = parser.parse_args()
bundle = args.bundle_dir.resolve(strict=True)
destination = args.destination.resolve()
kit = args.kit_root.resolve(strict=True) if args.kit_root else bundle.parent
if sys.platform != 'linux':
    parser.error('Use Linux or WSL; a compatible operating system is required.')
if (destination.exists() or destination == bundle or bundle in destination.parents
        or destination == kit or kit in destination.parents):
    parser.error('The destination must be a new directory outside the bundle and kit.')

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def within(root, relative):
    p = PurePosixPath(relative)
    if not relative or p.is_absolute() or '..' in p.parts or '\\' in relative:
        raise ValueError('Unsafe relative bundle path: ' + relative)
    target = root.joinpath(*p.parts)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError('Path escapes its root: ' + relative)
    return target

manifest_path = bundle / 'native_bundle_manifest.json'
manifest = json.loads(manifest_path.read_text())
if manifest.get('schema') != 'workcell-native-portable-v1':
    raise SystemExit('Unsupported native bundle schema.')
required = [manifest[k] for k in ('workspace_archive', 'workspace_inventory', 'micromamba', 'runtime_binary')]
required += [item['file'] for item in manifest['conda_packages']]
required += [scene[k] for scene in manifest['scenes'] for k in ('associations', 'settings', 'groundtruth')]
if any(name not in manifest['files'] for name in required):
    raise SystemExit('An executable, package, input, or archive is absent from the hashed inventory.')
for name, item in manifest['files'].items():
    path = within(bundle, name)
    if not path.is_file() or path.stat().st_size != item['bytes'] or digest(path) != item['sha256']:
        raise SystemExit('Bundle verification failed: ' + name)
print('Bundle file hashes verified.', flush=True)

# Inspect every archive member before extraction. Only the workspace archive is
# extracted; the original dependency-prefix archive is retained as evidence.
archive = within(bundle, manifest['workspace_archive'])
inventory = json.loads(within(bundle, manifest['workspace_inventory']).read_text())
workspace = destination / 'workspace'
for name, item in inventory['entries'].items():
    within(workspace, name)
    if item['kind'] not in ('file', 'symlink'):
        raise SystemExit('Unsupported workspace inventory entry.')
with tarfile.open(archive, 'r:gz') as tf:
    members = tf.getmembers()
    seen = set()
    links = set()
    regular_members = {m.name for m in members if m.isfile()}
    for member in members:
        name = member.name.rstrip('/')
        p = PurePosixPath(name)
        if not name or p.is_absolute() or '..' in p.parts or '\\' in name:
            raise SystemExit('Unsafe workspace archive member.')
        if p.parts[0] != 'workspace' or name in seen:
            raise SystemExit('Unexpected or duplicate workspace archive member.')
        seen.add(name)
        if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
            raise SystemExit('Unsupported special archive member.')
        if member.issym() or member.islnk():
            target = PurePosixPath(member.linkname)
            if target.is_absolute() or '\\' in member.linkname or '..' in target.parts:
                raise SystemExit('Absolute or parent-relative archive link rejected.')
            if member.islnk() and member.linkname not in regular_members:
                raise SystemExit('Hard links must name a regular archive member directly.')
            resolved = (destination / p.parent / target).resolve() if member.issym() else (destination / target).resolve()
            if not resolved.is_relative_to(destination / 'workspace'):
                raise SystemExit('Archive link escapes workspace.')
            if member.issym():
                links.add(name)
    if any(str(parent) in links for name in seen for parent in PurePosixPath(name).parents):
        raise SystemExit('Archive member nested under a symbolic link.')
    archived_entries = {str(PurePosixPath(m.name).relative_to('workspace'))
                        for m in members if not m.isdir()}
    if archived_entries != set(inventory['entries']):
        raise SystemExit('Workspace archive and file inventory differ.')

destination.mkdir(parents=True)
receipt = {
    'schema': 'workcell-native-relocation-v1',
    'started_utc': datetime.now(timezone.utc).isoformat(),
    'bundle_manifest_sha256': digest(manifest_path),
    'destination': str(destination),
    'scope': 'Offline dependency creation, byte verification and loader checks; no native replay or timing experiment.',
    'status': 'IN_PROGRESS',
}
def save_receipt():
    (destination / 'relocation_receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')

def run_logged(name, command, env=None, expected=0):
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    log = destination / (name + '.log')
    log.write_text(result.stdout)
    receipt[name] = {'returncode': result.returncode, 'expected_returncode': expected,
                     'log_sha256': digest(log), 'command': command}
    save_receipt()
    if result.returncode != expected:
        raise RuntimeError(name + ' failed; inspect ' + str(log))
    return result.stdout

try:
    save_receipt()
    run_logged('workspace_extract', ['tar', '-xzf', str(archive), '--no-same-owner', '-C', str(destination)])
    for name, item in inventory['entries'].items():
        path = within(workspace, name)
        if item['kind'] == 'symlink':
            if not path.is_symlink() or os.readlink(path) != item['target']:
                raise RuntimeError('Restored symbolic link differs: ' + name)
        elif not path.is_file() or path.stat().st_size != item['bytes'] or digest(path) != item['sha256']:
            raise RuntimeError('Restored workspace file differs: ' + name)
    observed = set()
    for base, dirs, files in os.walk(workspace, followlinks=False):
        for name in dirs + files:
            path = Path(base) / name
            if path.is_symlink() or path.is_file():
                observed.add(path.relative_to(workspace).as_posix())
    if observed != set(inventory['entries']):
        raise RuntimeError('Restored workspace has missing or extra files.')
    receipt['workspace_verified_entries'] = len(inventory['entries'])
    explicit = destination / 'local-explicit.txt'
    lines = ['@EXPLICIT']
    for item in manifest['conda_packages']:
        uri = within(bundle, item['file']).as_uri()
        lines.append(uri + ('#' + item['md5'] if item.get('md5') else ''))
    explicit.write_text('\n'.join(lines) + '\n')
    manager = destination / 'bin' / 'micromamba'
    manager.parent.mkdir()
    shutil.copy2(within(bundle, manifest['micromamba']), manager)
    if digest(manager) != manifest['files'][manifest['micromamba']]['sha256']:
        raise RuntimeError('Copied package manager differs from the verified bundle.')
    manager.chmod(0o755)
    clean = os.environ.copy()
    for name in ('LD_LIBRARY_PATH', 'LD_PRELOAD', 'PYTHONPATH'):
        clean.pop(name, None)
    clean['PATH'] = '/usr/bin:/bin'
    print('Creating the dependency prefix from verified local package archives.', flush=True)
    run_logged('offline_dependencies', [str(manager), '--no-rc', '--root-prefix', str(destination / 'mamba-root'),
               'create', '--offline', '--yes', '--prefix', str(destination / 'deps'), '--file', str(explicit)], clean)
    restored = [json.loads(p.read_text()) for p in (destination / 'deps/conda-meta').glob('*.json')]
    actual = {(r['name'], r['version'], r['build']) for r in restored}
    expected = {(r['name'], r['version'], r['build']) for r in manifest['conda_packages']}
    if actual != expected:
        raise RuntimeError('Restored package identities differ from the registered package set.')
    receipt['offline_packages_verified'] = len(actual)
    libdirs = [destination / 'deps/lib', destination / 'workspace/orb/lib',
               destination / 'workspace/orb/Thirdparty/DBoW2/lib',
               destination / 'workspace/orb/Thirdparty/g2o/lib']
    clean['LD_LIBRARY_PATH'] = ':'.join(str(p) for p in libdirs)
    binary = destination / 'runtime/workcell_rgbd_replay_v11'
    binary.parent.mkdir()
    shutil.copy2(within(bundle, manifest['runtime_binary']), binary)
    if digest(binary) != manifest['files'][manifest['runtime_binary']]['sha256']:
        raise RuntimeError('Copied executable differs from the bundle.')
    binary.chmod(0o755)
    ldd = run_logged('relocated_ldd', ['ldd', str(binary)], clean)
    resolved = re.findall(r'=>\s+(/\S+)', ldd)
    allowed_system = ('/lib/', '/lib64/', '/usr/lib/', '/usr/lib64/')
    foreign = [p for p in resolved if not Path(p).resolve().is_relative_to(destination)
               and not p.startswith(allowed_system)]
    if 'not found' in ldd or foreign:
        raise RuntimeError('Unresolved library or dependency outside restored prefix and system: ' + str(foreign))
    receipt['dynamic_library_resolution'] = {'resolved_paths': resolved, 'missing': 0, 'foreign_project_paths': []}
    run_logged('binary_usage', [str(binary), '--help'], clean, expected=2)
    run_logged('restored_cmake_version', [str(destination / 'deps/bin/cmake'), '--version'], clean)
    run_logged('system_compiler_version', ['/usr/bin/c++', '--version'], clean)
    scenes = []
    for scene in manifest['scenes']:
        if not re.fullmatch(r'[A-Za-z0-9_-]+', scene['id']):
            raise RuntimeError('Unsafe scene identifier.')
        dataset = within(kit, 'datasets/' + scene['dataset_directory'])
        inputs = destination / 'inputs' / scene['id']
        inputs.mkdir(parents=True)
        copies = {}
        for key, name in (('associations', 'associations.txt'), ('settings', 'settings.yaml'),
                          ('groundtruth', 'groundtruth.txt')):
            target = inputs / name
            shutil.copy2(within(bundle, scene[key]), target)
            if digest(target) != manifest['files'][scene[key]]['sha256']:
                raise RuntimeError('Copied scene input differs from the bundle.')
            copies[key] = target
        associations = copies['associations']
        rows = [line.split() for line in associations.read_text().splitlines()
                if line.strip() and not line.lstrip().startswith('#')]
        missing = []
        for row in rows:
            if len(row) != 4:
                raise RuntimeError('Invalid association row.')
            for field in (row[1], row[3]):
                if not within(dataset, field).is_file():
                    missing.append(field)
        scenes.append({'id': scene['id'], 'dataset': str(dataset),
                       'associations': str(associations), 'settings': str(copies['settings']),
                       'evaluation_groundtruth': str(copies['groundtruth']),
                       'association_rows': len(rows), 'missing_image_count': len(missing)})
        if missing:
            raise RuntimeError('Required kit images missing for ' + scene['id'])
    relocated = {'schema': 'workcell-relocated-native-inputs-v1', 'scenes': scenes,
                 'binary': str(binary), 'vocabulary': str(destination / 'workspace/orb/Vocabulary/ORBvoc.txt'),
                 'library_directories': [str(p) for p in libdirs],
                 'scope': 'New location mapping only; original protocols and archived build caches retain their original paths.'}
    (destination / 'relocated_inputs.json').write_text(json.dumps(relocated, indent=2) + '\n')
    receipt['relocated_inputs_sha256'] = digest(destination / 'relocated_inputs.json')
    receipt['status'] = 'OFFLINE_RELOCATION_SMOKE_PASS'
    receipt['completed_utc'] = datetime.now(timezone.utc).isoformat()
    receipt['limits'] = ['Compatible Ubuntu 22.04 system libraries and build commands remain required.',
                         'Datasets remain under the supplied kit root; this check verifies associated paths, not all image hashes.',
                         'Archived CMake caches and historical protocols retain original paths; configure a fresh build for rebuilding.',
                         'No SLAM replay, source recompilation, physical qualification, or timing equivalence was tested.']
    save_receipt()
    print('Offline relocation and loader checks passed. Receipt: ' + str(destination / 'relocation_receipt.json'))
except Exception as exc:
    receipt['status'] = 'FAILED_PRESERVED'
    receipt['error'] = str(exc)
    save_receipt()
    raise
PY
