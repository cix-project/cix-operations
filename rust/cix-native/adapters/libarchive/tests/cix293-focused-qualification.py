"""Explicit focused qualification; no auto-run or installed-runtime mutation."""
import argparse,os,subprocess,json,hashlib,sys
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--cix',type=Path,required=True);p.add_argument('--work',type=Path,required=True);a=p.parse_args()
assert a.cix.is_absolute() and a.work.is_absolute();a.work.mkdir(exist_ok=False)
wrapper=Path('/home/user/src/cix-sage-cix293-filter-source-20261010/cix-tar-filter.sh');checks=[]
def run(name,argv,data=b'',env=None):
 out=a.work/(name+'.stdout');err=a.work/(name+'.stderr')
 with out.open('wb') as o,err.open('wb') as e:
  result=subprocess.run(argv,input=data,stdout=o,stderr=e,env=env,timeout=40,cwd=a.work)
 checks.append({'name':name,'exit':result.returncode,'stdout_bytes':out.stat().st_size,'stdout_sha256':hashlib.sha256(out.read_bytes()).hexdigest()})
 return result.returncode,out.read_bytes()
# Literal exec argument binding: executable pathname and memory string contain shell metacharacters.
fake=a.work/"fake cix;$(touch INJECTION) ' executable"
fake.write_text('#!/usr/bin/python3\nimport sys,json\nprint(json.dumps(sys.argv[1:]))\n');fake.chmod(0o755)
env=os.environ.copy();env['CIX_TAR_MEMORY']='512MiB;$(touch INJECTION)'
for name,mode,expected in [('argv-encode',[],['--threads','1','--memory',env['CIX_TAR_MEMORY'],'-c','-']),('argv-decode',['-d'],['-d','--threads','1','--memory',env['CIX_TAR_MEMORY'],'-c','-'])]:
 code,out=run(name,[str(wrapper),'--cix',str(fake),*mode],env=env)
 assert code==0 and json.loads(out)==expected
assert not (a.work/'INJECTION').exists()
code,out=run('unknown-mode',[str(wrapper),'--cix',str(fake),'--unknown']);assert code==64 and out==b''
code,out=run('extra-mode',[str(wrapper),'--cix',str(fake),'-d','extra']);assert code==64 and out==b''
for name,data in [('binary',bytes(range(256))*4),('empty',b'')]:
 code,frame=run(name+'-encode',[str(wrapper),'--cix',str(a.cix)],data);assert code==0 and frame[:5]==b'CIXW1'
 code,decoded=run(name+'-decode',[str(wrapper),'--cix',str(a.cix),'-d'],frame);assert code==0 and decoded==data
 code,out=run(name+'-truncated',[str(wrapper),'--cix',str(a.cix),'-d'],frame[:16]);assert code!=0 and out==b''
# Child errors are returned unchanged by exec.
failing=a.work/'failing';failing.write_text('#!/bin/sh\nprintf failure >&2\nexit 7\n');failing.chmod(0o755)
code,out=run('child-error',[str(wrapper),'--cix',str(failing)]);assert code==7 and out==b''
assert (a.work/'child-error.stderr').read_bytes()==b'failure'
(a.work/'result.json').write_text(json.dumps({'status':'PASS','checks':checks,'route':'external-program filter; integrated stdin native encoding/bounded decoding'},indent=2)+'\n')
