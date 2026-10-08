"""One-shot public closure integrity check before credential consumption."""
from pathlib import Path
import hashlib,json
control=Path(__file__).resolve().parent
pins=json.loads((control/'runtime-pins.json').read_text())
runtime=Path('/home/user/src/cix-approved-migration/runtime-cix245-v1')
if pins['runtime']!=str(runtime):raise SystemExit('Unexpected successor runtime')
for rel,digest in pins['files'].items():
 path=runtime/rel
 if path.is_symlink() or not path.resolve().is_relative_to(runtime) or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
  raise SystemExit('Public successor artifact pin mismatch')
# The ELF entries retain this accepted v2 interpreter. Its unused v1 copy
# cannot protect the actual executable dependency. Check before application
# key consumption; systemd LoadCredential precedes ExecStartPre.
loader=Path('/home/user/src/cix-approved-migration/runtime-cix243-v2/libexec/ld-musl.so')
if pins.get('stable_interpreter_dependency')!=str(loader):
  raise SystemExit('Unexpected external interpreter dependency')
if loader.is_symlink() or loader.resolve()!=loader or not loader.is_file():
  raise SystemExit('External interpreter missing or redirected')
if hashlib.sha256(loader.read_bytes()).hexdigest()!=pins['files']['libexec/ld-musl.so']:
  raise SystemExit('External interpreter pin mismatch')
print('SUCCESSOR_PUBLIC_ARTIFACT_AND_EXTERNAL_INTERPRETER_PINS_PASS')
