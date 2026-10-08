"""One-shot public derivative of accepted v2; no service/auth/tracker calls."""
from pathlib import Path
import hashlib,json,os,subprocess

base=Path('/home/user/src/cix-approved-migration')
old=base/'runtime-cix243-v2'
new=base/'runtime-cix245-v1'
control=base/'cix245-runtime-binding'
cg=Path('/proc/self/cgroup').read_text().strip().split(':',2)[2]
assert cg=='/cix.slice/cix-bau139.slice/cix245-artifact-v1.service'
group=Path('/sys/fs/cgroup'+cg)
assert int((group/'memory.max').read_text())<=2000000000
assert (group/'memory.swap.max').read_text().strip()=='0'
assert os.sched_getaffinity(0)=={0}
assert not new.exists()
pins=json.loads((base/'successor-preparation/service/runtime-pins.json').read_text())
assert pins['runtime']==str(old)
for rel,digest in pins['files'].items():
    p=old/rel
    assert not p.is_symlink() and p.resolve().is_relative_to(old)
    assert hashlib.sha256(p.read_bytes()).hexdigest()==digest
new.mkdir()
for rel in pins['files']:
    source=old/rel;target=new/rel;target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(source.read_bytes());target.chmod(source.stat().st_mode&0o777)
# Official erl.src relocation; interpreter dependency remains accepted stable v2.
template=(new/'erts-16.4/bin/erl.src').read_text()
assert template.count('%FINAL_ROOTDIR%')==1
(new/'erts-16.4/bin/erl').write_text(template.replace('%FINAL_ROOTDIR%',str(new)))
(new/'erts-16.4/bin/erl').chmod(0o755)
env={'PATH':'/usr/bin:/bin','ROOTDIR':str(old),'BINDIR':str(old/'erts-16.4/bin'),'EMU':'beam','PROGNAME':'erl'}
args=[str(old/'erts-16.4/bin/erl'),'+S','1:1','-noshell','-boot',str(old/'releases/0.0.3/start_clean'),'-boot_var','RELEASE_LIB',str(old/'lib'),'-pa']
args += [str(p) for p in old.glob('lib/elixir-*/ebin')]
args += ['-s','elixir','start_cli','-extra',str(control/'compile.exs')]
subprocess.run(args,env=env,check=True)
files={str(p.relative_to(new)):hashlib.sha256(p.read_bytes()).hexdigest() for p in new.rglob('*') if p.is_file()}
assert not any(p.is_symlink() for p in new.rglob('*'))
receipt={'status':'DERIVED_NOT_ACTIVATED','runtime':str(new),'source_runtime':str(old),'source_pins_count':len(pins['files']),'files':files,'stable_interpreter_dependency':str(old/'libexec/ld-musl.so'),'auth_or_tracker_calls':False,'logical_bytes':sum(p.stat().st_size for p in new.rglob('*') if p.is_file()),'memory_peak':int((group/'memory.peak').read_text())}
(control/'runtime-pins.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps({k:v for k,v in receipt.items() if k!='files'}))
