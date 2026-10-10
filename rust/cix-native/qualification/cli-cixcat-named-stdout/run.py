#!/usr/bin/env python3
"""Thirteen real cixcat alias journeys; no encoder or compiler invocation."""
from pathlib import Path
import ctypes,hashlib,json,os,signal,subprocess,sys,time
CLI_SHA='04a7a73b56745956478b2a667a53042e6bfb68fb96f9bfc7a1189b93d1eb2729'
PINS={'binary.bin':'1d75138b62c6375263ec3c45bc5f3151d1ce68a8bec53dce7bca42a0375649e0','g1.cix':'871e0b20f3e6ff92c5a43c53d466583b2c4e65b7a7019a73e4fec82598506265','w1.cix':'8e2ede0967d7b6a18a452f26996cd06e19370b6965940bc4076555618c0179bb','empty.cix':'0ad25d52a2a469b0afd166f1fcf9e2889198128c73e6d299b7d19c720759ed38'}
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def allocated(p):
 seen=set();total=0
 for q in [p,*p.rglob('*')]:
  s=q.lstat();key=(s.st_dev,s.st_ino)
  if key not in seen:seen.add(key);total+=s.st_blocks*512
 return total
def qualification(cat,fixtures,root,clock,pins):
 cat=Path(cat);fixtures=Path(fixtures);root=Path(root)
 assert cat.name=='cixcat' and sha(cat)==CLI_SHA
 for name,digest in PINS.items():assert sha(fixtures/name)==digest
 cg=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[1].lstrip('/')
 def controls():return {n:(cg/n).read_text().strip() for n in ('memory.max','memory.swap.max','memory.swap.current','memory.current','memory.peak')}
 before=controls();assert before['memory.max']=='268435456' and before['memory.swap.max']=='0' and before['memory.swap.current']=='0' and sorted(os.sched_getaffinity(0))==[0]
 assert ctypes.CDLL(None).prctl(36,1,0,0,0)==0
 result={'status':'FAIL','commands':[],'checks':[],'before':before,'clock':clock,'runtime_cgroup':str(cg)}
 def guard():
  assert time.monotonic()<clock['effects_stop'],'fixed effects deadline'
  state=controls();assert state['memory.swap.max']=='0' and state['memory.swap.current']=='0'
  limits={'binary':16<<20,'fixtures':2<<20,'tmp':2<<20,'evidence':12<<20}
  for name,cap in limits.items():assert allocated(root/name)<cap,'partition cap '+name
  assert allocated(root)<32<<20 and allocated(root)+(16<<20)<48<<20,'whole/custody cap'
  table={}
  for p in Path('/proc').iterdir():
   if not p.name.isdigit():continue
   try:table[int(p.name)]=int((p/'stat').read_text().rsplit(')',1)[1].split()[1])
   except (OSError,ValueError,IndexError):continue
  descendants={os.getpid()}
  while True:
   more={pid for pid,parent in table.items() if parent in descendants}
   if more<=descendants:break
   descendants|=more
  for pid in descendants:
   try:g=Path(f'/proc/{pid}/cgroup').read_text().strip().split('::')[1];aff=sorted(os.sched_getaffinity(pid))
   except (OSError,ProcessLookupError):continue
   assert Path('/sys/fs/cgroup')/g.lstrip('/')==cg and aff==[0],f'descendant containment {pid} {g} {aff}'
 def run(label,args,data=None,closed_pipe=False):
  guard();index=len(result['commands']);assert index<16
  out=root/'evidence'/f'{index:02d}.stdout';err=root/'evidence'/f'{index:02d}.stderr';out.touch()
  env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',HOME=str(root/'tmp/home'),TMPDIR=str(root/'tmp'),LD_DEBUG='libs',LD_DEBUG_OUTPUT=str(root/'evidence'/f'loader-{index:02d}'))
  start=time.monotonic();source=fixtures/'stdin.cix'
  if data is not None:source.write_bytes(data)
  command=[str(cat),'--memory','64MiB','--threads','1',*map(str,args)]
  readfd=writefd=None;child=None
  try:
   with (source.open('rb') if data is not None else open(os.devnull,'rb')) as inputfile,out.open('wb') as outputfile,err.open('wb') as errorfile:
    if closed_pipe:readfd,writefd=os.pipe();os.close(readfd);readfd=None
    child=subprocess.Popen(command,cwd=fixtures,env=env,stdin=inputfile,stdout=writefd if closed_pipe else outputfile,stderr=errorfile,start_new_session=True)
    if writefd is not None:os.close(writefd);writefd=None
    try:
     while child.poll() is None:
      guard();assert time.monotonic()-start<20,'command timeout';assert out.stat().st_size<=8192 and err.stat().st_size<=65536,'stdio bounds';time.sleep(.025)
    except BaseException:
     os.killpg(child.pid,signal.SIGKILL);child.wait();raise
  finally:
   for fd in (readfd,writefd):
    if fd is not None:os.close(fd)
   record={'case':label,'argv':command,'exit':child.returncode if child else None,'start':start,'stop':time.monotonic(),'stdout':str(out.relative_to(root)),'stderr':str(err.relative_to(root)),'transport':'closed-reader Unix pipe' if closed_pipe else 'file-backed stdout'}
   result['commands'].append(record)
  guard();assert out.stat().st_size<=8192 and err.stat().st_size<=65536
  return child.returncode,out.read_bytes(),err.read_bytes()
 def check(ok,label):assert ok,label;result['checks'].append(label)
 try:
  raw=(fixtures/'binary.bin').read_bytes();g1=(fixtures/'g1.cix').read_bytes();w1=(fixtures/'w1.cix').read_bytes()
  (fixtures/'résumé-数据.cix').write_bytes(w1);(fixtures/'-binary.cix').write_bytes(g1)
  good=[('named G1',[fixtures/'g1.cix'],None,raw),('Unicode named W1',[fixtures/'résumé-数据.cix'],None,raw),('dash-prefixed named G1',['--','-binary.cix'],None,raw),('omitted input stdin',[],g1,raw),('named explicit output dash',['-o','-',fixtures/'g1.cix'],None,raw),('empty named G1',[fixtures/'empty.cix'],None,b'')]
  for label,args,data,expected in good:
   code,out,err=run(label,args,data);check(code==0 and out==expected and not err,label+' exact binary stdout/clean stderr')
  (fixtures/'unknown.cix').write_bytes(b'not-a-cix-archive');(fixtures/'truncated.cix').write_bytes(g1[:-1]);corrupt=bytearray(g1);offset=g1.find(hashlib.sha256(raw).digest());assert offset>=0;corrupt[offset]^=1;(fixtures/'checksum.cix').write_bytes(corrupt)
  bad=[('missing path',[fixtures/'missing.cix'],False),('unknown magic',[fixtures/'unknown.cix'],False),('truncated archive',[fixtures/'truncated.cix'],True),('checksum corruption',[fixtures/'checksum.cix'],True),('two input stdout refusal',[fixtures/'g1.cix',fixtures/'w1.cix'],False)]
  for label,args,prefix in bad:
   code,out,err=run(label,args);check(code!=0 and bool(err) and (raw.startswith(out) if prefix else not out),label+' nonzero/diagnostics/bounded stdout')
  sentinel=fixtures/'sentinel.bin';sentinel.write_bytes(b'keep-existing-output')
  code,out,err=run('named output conflict',['-o',sentinel,fixtures/'g1.cix']);check(code!=0 and not out and bool(err) and sentinel.read_bytes()==b'keep-existing-output','named output conflict preserves sentinel')
  code,out,err=run('closed reader pipe',[fixtures/'g1.cix'],closed_pipe=True);check(code!=0 and (bool(err) or code<0),'closed reader pipe returns nonzero/error or signal recorded')
  assert len(result['commands'])==13
  for name,digest in PINS.items():check(sha(fixtures/name)==digest,'immutable fixture '+name)
  check(sha(cat)==CLI_SHA,'retained CLI unchanged')
  check(not list(fixtures.glob('*.cix-tmp-*')),'owned atomic temporary cleanup')
  providers=[]
  for log in sorted((root/'evidence').glob('loader-*.*')):
   rows=[]
   for path in sorted({line.split('calling init:',1)[1].strip() for line in log.read_text().splitlines() if 'calling init:' in line}):
    real=str(Path(path).resolve());digest=sha(real);assert pins.get(real)==digest,'unbound actual loader '+real;rows.append({'path':real,'sha256':digest})
   if rows:providers.append({'log':str(log.relative_to(root)),'providers':rows})
  check(len(providers)==13,'actual initialized loader providers for thirteen commands');result['actual_loader_providers']=providers
  for path,digest in pins.items():guard();assert sha(path)==digest,'changed pinned provider '+path
  result['status']='PASS'
 except BaseException as e:result['failure']=repr(e)
 finally:
  # Stop and reap any child still owned by this exclusive runtime scope.
  protected={os.getpid()};parent=os.getpid()
  while parent>1:
   try:parent=int(Path(f'/proc/{parent}/stat').read_text().rsplit(')',1)[1].split()[1]);protected.add(parent)
   except (OSError,ValueError,IndexError):break
  remaining={int(x) for x in (cg/'cgroup.procs').read_text().split()}-protected
  for pid in remaining:
   try:os.kill(pid,signal.SIGKILL)
   except ProcessLookupError:pass
  until=time.monotonic()+1
  while time.monotonic()<until:
   try:pid,_=os.waitpid(-1,os.WNOHANG)
   except ChildProcessError:break
   if not pid:time.sleep(.01)
  left={int(x) for x in (cg/'cgroup.procs').read_text().split()}-protected
  if left:result['status']='FAIL';result['cleanup_failure']=sorted(left)
  result.update(stopped=time.monotonic(),after=controls(),reaped_descendants=sorted(remaining),partitions={n:allocated(root/n) for n in ('binary','fixtures','tmp','evidence')})
  (root/'evidence/result.json').write_text(json.dumps(result,indent=2)+'\n')
 return result
if __name__=='__main__':
 cat,fixtures,root=sys.argv[1:4];root=Path(root);clock=json.loads((root/'START.json').read_text());pins=json.loads((root/'binary/input-pins.json').read_text())['runtime_pins']
 result=qualification(cat,fixtures,root,clock,pins);print(json.dumps({'status':result['status'],'commands':len(result['commands']),'checks':len(result['checks']),'failure':result.get('failure')}));sys.exit(0 if result['status']=='PASS' else 1)
