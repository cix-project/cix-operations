#!/usr/bin/env python3
"""Bounded metadata backup and isolated restore, never a production overwrite."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
MAX_TOTAL = 20_000_000
SECRET = re.compile(rb'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|lin_api_[A-Za-z0-9]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)')

def safe_relative(name):
    p = PurePosixPath(name)
    if p.is_absolute() or not p.parts or '..' in p.parts or '\\' in name:
        raise ValueError('unsafe relative path')
    return p

def selected_files(root):
    names = ['README.md', 'AGENTS.md']
    for directory, extension in [('docs', '*.md'), ('data', '*.json'), ('tools', '*.py')]:
        names.extend(str(p.relative_to(root)) for p in (root / directory).rglob(extension))
    return sorted(set(names))

def create(root, destination):
    if destination.exists():
        raise ValueError('backup destination already exists')
    contents = {}
    total = 0
    for name in selected_files(root):
        safe_relative(name)
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError('missing or symlink source: ' + name)
        if not path.resolve().is_relative_to(root.resolve()):
            raise ValueError('source escapes root')
        data = path.read_bytes()
        total += len(data)
        if total > MAX_TOTAL:
            raise ValueError('metadata backup exceeds budget')
        if SECRET.search(data):
            raise ValueError('possible credential; review source, never log value')
        contents[name] = data
    destination.mkdir(parents=True, mode=0o700)
    os.chmod(destination, 0o700)
    files = []
    for name, data in contents.items():
        target = destination / 'files' / name
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        target.write_bytes(data)
        os.chmod(target, 0o600)
        files.append({'path': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    manifest = {'schema': 'cix-metadata-backup-v1', 'createdAt': datetime.now(timezone.utc).isoformat(),
        'scope': 'CIX operations metadata/configuration only; not product source or full SaaS disaster recovery',
        'secret_scan': 'high-confidence pattern check only; not proof that all sensitive data is absent',
        'totalBytes': total, 'files': files}
    manifest_path = destination / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
    os.chmod(manifest_path, 0o600)
    return manifest

def verify(backup):
    if backup.is_symlink() or (backup / 'manifest.json').is_symlink() or (backup / 'files').is_symlink():
        raise ValueError('backup roots must not be symlinks')
    manifest = json.loads((backup / 'manifest.json').read_text())
    if manifest.get('schema') != 'cix-metadata-backup-v1':
        raise ValueError('unknown backup schema')
    seen = set()
    total = 0
    for row in manifest['files']:
        name = row['path']
        safe_relative(name)
        if name in seen:
            raise ValueError('duplicate path')
        seen.add(name)
        path = backup / 'files' / name
        if path.is_symlink() or not path.resolve().is_relative_to((backup / 'files').resolve()):
            raise ValueError('backup source escapes root')
        data = path.read_bytes()
        if len(data) != row['bytes'] or hashlib.sha256(data).hexdigest() != row['sha256']:
            raise ValueError('backup content mismatch: ' + name)
        total += len(data)
        if total > MAX_TOTAL:
            raise ValueError('backup exceeds budget')
    actual = {str(p.relative_to(backup / 'files')) for p in (backup / 'files').rglob('*') if p.is_file()}
    if seen != actual or total != manifest['totalBytes']:
        raise ValueError('manifest incomplete')
    return manifest

def restore(backup, destination):
    manifest = verify(backup)
    if destination.exists() or destination.is_symlink():
        raise ValueError('restore requires a new isolated destination')
    destination.mkdir(parents=True, mode=0o700)
    os.chmod(destination, 0o700)
    for row in manifest['files']:
        target = destination / row['path']
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(backup / 'files' / row['path'], target)
        os.chmod(target, 0o600)
    return manifest

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    c = sub.add_parser('create'); c.add_argument('destination', type=Path)
    v = sub.add_parser('verify'); v.add_argument('backup', type=Path)
    r = sub.add_parser('restore'); r.add_argument('backup', type=Path); r.add_argument('destination', type=Path)
    args = parser.parse_args()
    if args.command == 'create': result = create(ROOT, args.destination)
    elif args.command == 'verify': result = verify(args.backup)
    else: result = restore(args.backup, args.destination)
    print(json.dumps({'operation': args.command, 'files': len(result['files']), 'bytes': result['totalBytes'], 'verified': True}))
