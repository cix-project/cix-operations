#!/usr/bin/python3
"""NEW real CLI encode journeys; no old decode qualification replay."""
import hashlib,json,os,subprocess,sys,time
from pathlib import Path

def main():
 binary,root=map(lambda x:Path(x).resolve(),sys.argv[1:]);root.mkdir(exist_ok=False)
 clock=json.loads((root.parents[1]/"START.json").read_text());cg=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[1].lstrip('/')
 assert sorted(os.sched_getaffinity(0))==[0] and 0<int((cg/'memory.max').read_text())<=1979998208 and (cg/'memory.swap.max').read_text().strip()=='0'
 records=[];checks=[];archives=[]
 def require(ok,label):
  if not ok:raise RuntimeError(label)
  checks.append(label)
 def run(args,data=None):
  assert time.monotonic()<clock['effects_stop']
  i=len(records);inp=root/(str(i)+'.stdin');out=root/(str(i)+'.stdout');err=root/(str(i)+'.stderr');inp.write_bytes(data or b'')
  with inp.open('rb') as a,out.open('wb') as b,err.open('wb') as c:
   child=subprocess.Popen([str(binary),*map(str,args)],stdin=a,stdout=b,stderr=c)
   try:
    while child.poll() is None:
     if time.monotonic()>=clock['effects_stop'] or out.stat().st_size>2<<20 or err.stat().st_size>256<<10:raise RuntimeError('fixture clock/stdio limit')
     time.sleep(.02)
   except BaseException:child.kill();child.wait();raise
  records.append({'args':list(map(str,args)),'exit':child.returncode,'stdout':out.name,'stderr':err.name})
  return child.returncode,out.read_bytes(),err.read_bytes()
 result={'status':'FAIL','commands':records,'checks':checks,'g1_archives':archives,'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest()}
 try:
  for name,data in [('empty',b''),('binary',bytes((i*31+(i>>4))&255 for i in range(4097))),('multiblock',bytes((i*17+(i>>8))&255 for i in range(196613)))]:
   original=root/(name+'.input');original.write_bytes(data)
   # Every row is a new encoding request. Low64 forces pre-output bounded
   # fallback; 256 admits native selection. Omitted memory is current512MiB.
   for profile in [[],['--fast']]:
    for cap in ['64MiB','256MiB',None]:
     options=[*profile,'--format','cixg1','--block-size','64KiB','--threads','1','--explain','-k']
     if cap:options+=['--memory',cap]
     for source,stdin in [(original,None),('-',data)]:
      code,archive,err=run([*options,'-c',source],stdin)
      require(code==0 and (archive.startswith(b'CIXG1') or (source=='-' and archive.startswith(b'CIXW1'))),name+' actual constrained encode '+str((profile,cap,source)))
      if source==original and cap=='64MiB':require(b'full_engine=not_admitted' in err,name+' low native selection declines before encode')
      if source==original and cap=='256MiB':require(b'full_engine=not_admitted' not in err,name+' admitting native selection retains faithful producer')
      packed=root/(name+'-'+str(len(records))+'.cix');packed.write_bytes(archive)
      row={'archive':packed.name,'input':original.name,'sha256':hashlib.sha256(archive).hexdigest(),'profile':profile,'memory':cap,'source':str(source)}
      if archive.startswith(b'CIXG1'):archives.append(row)
      else:result.setdefault('window_archives',[]).append(row)
      code,restored,_=run(['-d','-k','-c','--memory','64MiB',packed]);require(code==0 and restored==data,name+' NEW encoded archive exact CLI restore')
   # Auto wire is honored separately: it may be CIXR1/CIXW1 rather than G1.
   for source,stdin in [(original,None),('-',data)]:
    code,archive,_=run(['--fast','--memory','64MiB','--threads','1','-k','-c',source],stdin);require(code==0 and archive.startswith(b'CIX'),name+' auto encode')
    code,restored,_=run(['-d','-k','-c','--memory','64MiB','-'],archive);require(code==0 and restored==data,name+' auto actual CLI restore')
   target=root/(name+'.named');target.write_bytes(b'KEEP')
   code,_,_=run(['--fast','--format','cixg1','--memory','64MiB','--block-size','64KiB','-k','-o',target,original]);require(code!=0 and target.read_bytes()==b'KEEP' and original.read_bytes()==data,name+' named nooverwrite preserves')
   code,_,_=run(['--fast','--format','cixg1','--memory','64MiB','--backend','missing-provider','-k','-f','-o',target,original]);require(code!=0 and target.read_bytes()==b'KEEP' and original.read_bytes()==data,name+' explicit invalid provider refusal preserves')
   code,_,_=run(['--fast','--format','cixg1','--memory','64MiB','--block-size','64KiB','-k','-f','-o',target,original]);require(code==0 and target.read_bytes().startswith(b'CIXG1') and original.read_bytes()==data,name+' named forced atomic encode success')
   code,restored,_=run(['-d','-k','-c','--memory','64MiB',target]);require(code==0 and restored==data,name+' named NEW CLI restore')
   require(not list(root.glob('.*.cix-tmp-*')),name+' owned atomic temporary cleanup')
  result['status']='PASS'
 except BaseException as error:result['failure']=str(error)
 finally:result['stop']=time.monotonic();(root/'result.json').write_text(json.dumps(result,indent=2)+'\n')
 return 0 if result['status']=='PASS' else 1
if __name__=='__main__':sys.exit(main())
