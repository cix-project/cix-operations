"""Resolve and verify immutable research inputs in the configured external store."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path

DEFAULT_DATA_ROOT = Path('/home/user/data/cix')
DEFAULT_MANIFEST = Path(__file__).resolve().parents[1] / 'tools/migration/external-inputs.json'

def resolve_input(name: str, *, manifest: Path = DEFAULT_MANIFEST, root: Path | None = None) -> Path:
    table = json.loads(Path(manifest).read_text())
    if table.get('schema') != 'cix-external-inputs-v1':
        raise ValueError('unsupported external input manifest')
    row = table['inputs'][name]
    base = Path(root if root is not None else os.environ.get('CIX_DATA_ROOT', DEFAULT_DATA_ROOT))
    if not base.is_absolute():
        raise ValueError('CIX_DATA_ROOT must be absolute')
    relative = Path(row['external_relative'])
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('external input path must stay under the data root')
    resolved_base = base.resolve(strict=True)
    path = (resolved_base / relative).resolve(strict=True)
    if not path.is_relative_to(resolved_base):
        raise ValueError('external input path must stay under the resolved data root')
    size = path.stat().st_size
    if size != row['size']:
        raise ValueError(f'input size mismatch: {name}')
    git_digest = hashlib.sha1(b'blob ' + str(size).encode() + b'\0')
    content_digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            git_digest.update(chunk)
            content_digest.update(chunk)
    if git_digest.hexdigest() != row['git_blob']:
        raise ValueError(f'input Git blob mismatch: {name}')
    if row.get('sha256') and content_digest.hexdigest() != row['sha256']:
        raise ValueError(f'input SHA256 mismatch: {name}')
    return path

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['verify'])
    parser.add_argument('--manifest', type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument('--kind', choices=['fixture', 'corpus'])
    args = parser.parse_args()
    table = json.loads(args.manifest.read_text())
    verified = [name for name, row in table['inputs'].items() if not args.kind or row['kind'] == args.kind]
    for name in verified:
        resolve_input(name, manifest=args.manifest)
    print(json.dumps({'verified_inputs': len(verified), 'kind': args.kind}))

if __name__ == '__main__':
    main()
