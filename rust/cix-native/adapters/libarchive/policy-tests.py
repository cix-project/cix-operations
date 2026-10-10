"""Explicit policy fixture runner, SOURCE UNRUN."""
from pathlib import Path
import argparse,subprocess,os,json,hashlib
p=argparse.ArgumentParser();p.add_argument('--work',type=Path,required=True);p.add_argument('--cix',type=Path);a=p.parse_args();assert a.work.is_absolute();a.work.mkdir(exist_ok=False)
wrapper=Path(__file__).parent/'cix-tar-filter.sh';records=[]
def run(name,target,args,data=b'',env=None):
 out=a.work/(name+'.stdout');err=a.work/(name+'.stderr')
 with out.open('wb') as o,err.open('wb') as e:
  result=subprocess.run([str(wrapper),'--cix',str(target),*args],input=data,stdout=o,stderr=e,env=env,cwd=a.work,timeout=30)
 b=out.read_bytes();records.append({'name':name,'exit':result.returncode,'stdout_bytes':len(b),'stdout_sha256':hashlib.sha256(b).hexdigest()});return result.returncode,b
fake=a.work/"fake cix;$(touch INJECTION) ' executable";fake.write_text('#!/usr/bin/python3\nimport sys,json\nprint(json.dumps(sys.argv[1:]))\n');fake.chmod(0o755)
for name,args,env,expected in [
 ('default',[],{},['--threads','1','--memory','512MiB','-c','-']),
 ('default-decode',['-d'],{},['-d','--threads','1','--memory','512MiB','-c','-']),
 ('explicit',['--memory','64MiB','--max-output','1MiB','--decode'],{},['-d','--threads','1','--memory','64MiB','--max-output','1MiB','-c','-']),
 ('reverse-policy',['--max-output','0B','--memory','64MiB','--encode'],{},['--threads','1','--memory','64MiB','--max-output','0B','-c','-']),
 ('hostile',['--memory','512MiB;$(touch INJECTION)','--max-output','1MiB;$(touch INJECTION)'],{},['--threads','1','--memory','512MiB;$(touch INJECTION)','--max-output','1MiB;$(touch INJECTION)','-c','-']),
 ('env-default',[],{'CIX_TAR_MEMORY':'128MiB'},['--threads','1','--memory','128MiB','-c','-']),
 ('explicit-over-env',['--memory','64MiB'],{'CIX_TAR_MEMORY':'128MiB'},['--threads','1','--memory','64MiB','-c','-'])]:
 code,out=run(name,fake,args,env=env);assert code==0 and json.loads(out)==expected
assert not (a.work/'INJECTION').exists()
for i,args in enumerate([['--memory'],['--max-output'],['--memory',''],['--max-output','-d'],['--memory','1','--memory','2'],['--max-output','1','--max-output','2'],['--unknown'],['-d','--memory','64MiB'],['--cix',str(fake)]]):
 code,out=run('refusal-'+str(i),fake,args,env={});assert code==64 and out==b''
if a.cix:
 assert a.cix.is_absolute()
 for name,data in [('binary',bytes(range(256))*4),('empty',b'')]:
  args=['--memory','512MiB','--max-output','1MiB']
  code,frame=run(name+'-encode',a.cix,args,data);assert code==0 and frame[:5]==b'CIXW1'
  code,out=run(name+'-decode',a.cix,args+['-d'],frame);assert code==0 and out==data
  code,out=run(name+'-truncated',a.cix,args+['-d'],frame[:16]);assert code!=0 and out==b''
  if name=='binary':
   code,out=run('output-cap',a.cix,['--memory','512MiB','--max-output','1B','-d'],frame);assert code!=0 and out==b''
 fail=a.work/'failing';fail.write_text('#!/bin/sh\nprintf failure >&2\nexit 7\n');fail.chmod(0o755)
 code,out=run('child-error',fail,['--memory','64MiB','--max-output','1MiB']);assert code==7 and out==b'' and (a.work/'child-error.stderr').read_bytes()==b'failure'
(a.work/'result.json').write_text(json.dumps({'status':'PASS','checks':records,'actual_native':bool(a.cix),'scope':'external program filter, explicit supported CLI policy operands'},indent=2)+'\n')
