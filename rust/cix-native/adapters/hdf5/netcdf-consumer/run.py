#!/usr/bin/env python3
"""CIX-252 bounded historical-provider qualification; no downloads or rebuilds."""
import hashlib,json,os,pathlib,resource,subprocess,time
ROOT=pathlib.Path.cwd(); E=ROOT/'evidence'; E.mkdir(exist_ok=True)
INPUT=pathlib.Path('/home/user/.local/share/cix/retained-output/sage-cix30-netcdf-inputs-20261009')
receipt=INPUT/'input-receipt.json'
def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
assert sha(receipt)=='573985fbf7e81ff8458f701f053479ebe0c817d71111e8765f44175e0c1b0c21'
r=json.loads(receipt.read_text())
for f in r['files']:assert pathlib.Path(f['path']).stat().st_size==f['bytes'] and sha(f['path'])==f['sha256']
assert sha(r['plugin_provenance']['qualified_plugin_receipt'])==r['plugin_provenance']['receipt_sha256']
package=INPUT/r['netcdf']['isolated_development_package']
assert package.stat().st_size==r['netcdf']['package_bytes'] and sha(package)==r['netcdf']['package_sha256']
assert sha('/bin/cc')=='1b99826121ae6682a634e5efe09bd3e3df58ce58e0b28f849114ab5b89139c26'
assert pathlib.Path('/sys/fs/cgroup'+pathlib.Path('/proc/self/cgroup').read_text().strip().split('::')[1]+'/memory.swap.max').read_text().strip()=='0'
plugin=pathlib.Path(r['files'][0]['path']); native=pathlib.Path(r['files'][1]['path'])
env=os.environ.copy();env['LD_LIBRARY_PATH']=str(native.parent);env['HDF5_PLUGIN_PATH']=str(plugin.parent);env.pop('LD_PRELOAD',None);env.pop('HDF5_PLUGIN_PRELOAD',None)
start=time.monotonic();peak=0;gross_peak=0;records=[];cpu=min(os.sched_getaffinity(0));os.sched_setaffinity(0,{cpu})
def gross():
 return package.stat().st_size+sum(p.stat().st_size for d in ['build','fixtures','evidence'] for p in (ROOT/d).rglob('*') if p.is_file())+sum(p.stat().st_size for p in (ROOT/'rust/cix-native/adapters/hdf5/netcdf-consumer').rglob('*') if p.is_file())
def rss(pid):
 try:return int(pathlib.Path(f'/proc/{pid}/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')
 except (FileNotFoundError,ProcessLookupError):return 0
def descendants(pid):
 try:
  kids=[int(x) for x in pathlib.Path(f'/proc/{pid}/task/{pid}/children').read_text().split()]
 except (FileNotFoundError,ProcessLookupError):return []
 return kids+sum((descendants(k) for k in kids),[])
def limit():resource.setrlimit(resource.RLIMIT_AS,(1500000000,1500000000));resource.setrlimit(resource.RLIMIT_CPU,(590,590))
def run(label,args,extra=None):
 global peak,gross_peak
 e=env.copy();e.update(extra or {})
 with (E/(label+'.stdout')).open('w') as out,(E/(label+'.stderr')).open('w') as err:
  p=subprocess.Popen(args,env=e,stdout=out,stderr=err,preexec_fn=limit,start_new_session=True)
  while True:
   peak=max(peak,sum(rss(i) for i in [os.getpid(),p.pid]+descendants(p.pid)));gross_peak=max(gross_peak,gross())
   if peak>=2000000000 or gross_peak>=536870912 or time.monotonic()-start>=600:
    import signal;os.killpg(p.pid,signal.SIGKILL);p.wait();raise RuntimeError('budget exceeded; stop/replan')
   if p.poll() is not None:break
   time.sleep(.01)
 records.append({'label':label,'argv':args,'env':{k:e.get(k) for k in ['LD_LIBRARY_PATH','HDF5_PLUGIN_PATH','HDF5_PLUGIN_PRELOAD']},'returncode':p.returncode})
 (E/'commands.json').write_text(json.dumps(records,indent=2)+'\n')
 assert p.returncode==0,label
hdf=pathlib.Path(r['hdf5']['headers']); inc=INPUT/'netcdf-dev/usr/include'
run('build',['/bin/cc','-std=c99','-Wall','-Wextra','-Werror','-O2','-I'+str(inc),'-I'+str(hdf),'rust/cix-native/adapters/hdf5/netcdf-consumer/consumer.c',r['files'][5]['path'],r['files'][6]['path'],'-o','build/netcdf-consumer'])
for label,target in [('consumer','build/netcdf-consumer'),('plugin',str(plugin)),('native',str(native))]:run('ldd-'+label,['/bin/ldd',target])
closure={str(p.resolve()):{"sha256":sha(p),"bytes":p.stat().st_size} for p in [plugin,native]}
for p in E.glob('ldd-*.stdout'):
 text=p.read_text();assert 'not found' not in text
 for line in text.splitlines():
  for word in line.split():
   if word.startswith('/'):
    q=pathlib.Path(word).resolve();closure[str(q)]={'sha256':sha(q),'bytes':q.stat().st_size}
(E/'loader-closure.json').write_text(json.dumps(closure,indent=2)+'\n')
run('writer',['build/netcdf-consumer','write','fixtures/controlled.nc'])
run('reader',['build/netcdf-consumer','read','fixtures/controlled.nc'])
run('negative',['build/netcdf-consumer','negative','fixtures/controlled.nc'],{'HDF5_PLUGIN_PRELOAD':'::'})
for label in ['writer','reader']:
 s=(E/(label+'.stderr')).read_text();assert str(plugin) in s and str(native) in s
 for line in s.splitlines():
  words=line.split()
  if len(words)>5 and words[5].startswith('/'):
   q=pathlib.Path(words[5]).resolve()
   if '.so' in q.name:assert str(q) in closure and sha(q)==closure[str(q)]['sha256'],str(q)
s=(E/'negative.stderr').read_text();assert str(plugin) not in s and str(native) not in s
assert 'EXACT_FULL_AND_FIVE_INDEPENDENT_SLICES_PASS' in (E/'reader.stdout').read_text()
assert 'EXPECTED_FILTERED_READ_FAILURE=' in (E/'negative.stdout').read_text()
(E/'input-receipt.json').write_bytes(receipt.read_bytes())
(E/'resources.json').write_text(json.dumps({'status':'OWN_CHECKS_PASS_PENDING_QUINN','elapsed_seconds':time.monotonic()-start,'summed_rss_sampled_peak_bytes':peak,'sample_interval_seconds':.01,'gross_owned_peak_bytes':max(gross_peak,gross()),'retained_owned_bytes':gross(),'package_counted_once_bytes':package.stat().st_size,'cpu_affinity':[cpu],'memory_cap_bytes':2000000000,'gross_cap_bytes':536870912,'time_cap_seconds':600,'cgroup_swap_max':0,'children_maxrss_kib':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss},indent=2)+'\n')
print((E/'resources.json').read_text())
