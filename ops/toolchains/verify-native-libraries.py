"""Validate pinned native build inputs and print their stable library prefix."""
import pathlib,json,hashlib
p=json.loads((pathlib.Path(__file__).parent/'native-library-inputs.json').read_text())
root=pathlib.Path(p['library_dir'])
assert root.resolve()==root
for r in p['libraries']:
 f=root/r['linker_name']
 assert f.is_file() and f.stat().st_size==r['bytes']
 assert hashlib.sha256(f.read_bytes()).hexdigest()==r['sha256']
print(root)
