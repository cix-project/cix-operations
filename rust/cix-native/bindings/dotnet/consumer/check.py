#!/usr/bin/python3
"""CIX-256 exact offline consumer qualification; no installation or control writes."""
import hashlib, json, os, pathlib, signal, subprocess, sys, time
ROOT = pathlib.Path(__file__).resolve().parents[5]
SOURCE = pathlib.Path(__file__).resolve().parent
OUT = ROOT / 'evidence/cix-256/qualification'
STAGE = pathlib.Path('/home/user/.local/share/cix/retained-output/sage-cix36-dotnet-inputs-20261009')
NATIVE = pathlib.Path('/home/user/.local/share/cix/retained-output/sage-cix36-go-inputs-20261009')
CG = pathlib.Path('/sys/fs/cgroup/cix.slice/cix-bau139.slice/cix-symphony-primary.service')
EXPECTED = '0::/cix.slice/cix-bau139.slice/cix-symphony-primary.service'
LIB = NATIVE / 'libcix_native.so'
PREFIX = STAGE / 'prefix'
CC = '/usr/bin/x86_64-linux-gnu-gcc-13'
START = time.monotonic()
records, samples = [], []

def sha(p, algorithm='sha256'):
    h = hashlib.new(algorithm)
    with p.open('rb') as f:
        for block in iter(lambda: f.read(1048576), b''): h.update(block)
    return h.hexdigest()
def snapshot(cg=CG):
    return {n:(cg/n).read_text().strip() for n in ['cpu.max','memory.max','memory.current','memory.peak','memory.swap.max','memory.swap.current','memory.swap.peak']}
def allocated(directory):
    return sum(p.stat().st_blocks*512 for p in directory.rglob('*') if p.is_file())
def processes():
    rows = {}
    for p in pathlib.Path('/proc').iterdir():
        if not p.name.isdigit(): continue
        try:
            s = (p/'stat').read_text().rsplit(')',1)[1].split()
            rows[int(p.name)] = (int(s[1]), int(s[21])*os.sysconf('SC_PAGE_SIZE'))
        except (OSError, ValueError, IndexError): pass
    selected = {os.getpid()}
    while True:
        more = {pid for pid,(parent,_) in rows.items() if parent in selected}
        if more <= selected: break
        selected |= more
    result=[]
    for pid in sorted(selected):
        try:
            group=pathlib.Path('/proc/%d/cgroup'%pid).read_text().strip()
            affinity=sorted(os.sched_getaffinity(pid))
        except (OSError, ProcessLookupError): continue
        if group != EXPECTED or affinity != [0]: raise RuntimeError('unknown descendant placement/affinity')
        result.append({'pid':pid,'rss':rows.get(pid,(0,0))[1],'cgroup':group,'affinity':affinity})
    return result
shared_bytes = 0

def guard():
    state=snapshot(); descendants=processes()
    own=allocated(ROOT/'evidence/cix-256')+allocated(SOURCE)+allocated(ROOT.parent/'evidence/cix-256')
    sample={'seconds':round(time.monotonic()-START,3),'primary':state,'processes':descendants,'summed_rss':sum(p['rss'] for p in descendants),'gross_bytes':shared_bytes+own}
    samples.append(sample)
    if int(state['memory.current']) >= 2000000000 or sample['summed_rss'] >= 2000000000: raise RuntimeError('2GB monitored stop threshold reached; replan')
    if state['memory.swap.max'] != '0' or state['memory.swap.current'] != '0': raise RuntimeError('swap containment lost')
    if time.monotonic()-START >= 600 or own >= 268435456 or shared_bytes+own >= 2147483648: raise RuntimeError('phase/storage stop threshold reached; replan')

def run(args, env):
    guard(); begin=time.monotonic(); log=OUT/('command-%02d.log'%len(records))
    with log.open('w') as stream:
        p=subprocess.Popen(list(map(str,args)),stdout=stream,stderr=subprocess.STDOUT,env=env,start_new_session=True)
        try:
            while p.poll() is None: guard(); time.sleep(.1)
        except BaseException:
            os.killpg(p.pid,signal.SIGKILL); p.wait(); raise
    record={'command':list(map(str,args)),'exit':p.returncode,'seconds':time.monotonic()-begin,'log':str(log.relative_to(ROOT))}
    records.append(record); print(json.dumps(record),flush=True)
    if p.returncode: raise RuntimeError('focused command failed: '+str(log))

if OUT.exists(): raise SystemExit('Qualification output exists; preserve and read back before a new attempt')
OUT.mkdir(parents=True)
result={'status':'FAIL','payload_started':False,'budget':{'cpu':1,'ram_forecast_bytes':2000000000,'gross_cap_bytes':2147483648,'consumer_allowance_bytes':268435456,'consumer_phase_seconds':600},'limitations':'100ms sampled worker/descendants RSS and whole-primary usage, includes siblings; short-lived processes and between-sample peaks may be missed. Existing cgroup peak is lifetime, not this issue peak. No per-issue hard RAM enforcement; no control changes. Preparation phase is separate.'}
try:
    if pathlib.Path('/proc/self/cgroup').read_text().strip()!=EXPECTED: raise RuntimeError('unknown worker placement')
    if 0 not in os.sched_getaffinity(0): raise RuntimeError('CPU0 unavailable')
    os.sched_setaffinity(0,{0})
    result['before']=snapshot(); result['parent_before']=snapshot(CG.parent)
    if result['before']['memory.max']!='19999997952' or result['parent_before']['memory.max']!='24000000000' or result['parent_before']['cpu.max']!='800000 100000' or result['parent_before']['memory.swap.max']!='0': raise RuntimeError('existing containment mismatch')
    receipt=STAGE/'input-receipt.json'
    if sha(receipt)!='e118b3ef7cd5f5be474769ec6ea88d7d67351bc6a00d2e0934c18ce276a5923b': raise RuntimeError('SDK receipt mismatch')
    data=json.loads(receipt.read_text())
    inventory=STAGE/'extracted-inventory.json'
    if sha(inventory)!=data['inventory_sha256']: raise RuntimeError('inventory mismatch')
    entries=json.loads(inventory.read_text())
    if len(entries)!=4704: raise RuntimeError('inventory count mismatch')
    for entry in entries:
        p=PREFIX/entry['relative']
        if p.stat().st_size!=entry['bytes'] or sha(p)!=entry['sha256']: raise RuntimeError('staged SDK file mismatch '+str(p))
    if sha(STAGE/'dotnet-sdk-8.0.425-linux-x64.tar.gz','sha512')!=data['archive_sha512']: raise RuntimeError('archive mismatch')
    native_receipt=NATIVE/'input-receipt.json'
    if sha(native_receipt)!=data['compiler_native_receipt_sha256']: raise RuntimeError('native receipt mismatch')
    native=json.loads(native_receipt.read_text())
    for entry in native['files']:
        p=pathlib.Path(entry['path'])
        if p.stat().st_size!=entry['bytes'] or sha(p)!=entry['sha256']: raise RuntimeError('native input mismatch '+str(p))
    for tool in ['cc','cmake']:
        e=native['tools'][tool]
        if sha(pathlib.Path(e['resolved']))!=e['sha256']: raise RuntimeError('tool mismatch '+tool)
    shared_bytes=allocated(STAGE)+allocated(NATIVE)
    result.update(shared_stages_allocated_bytes_counted_once=shared_bytes,verified_sdk_files=len(entries),input_receipt=data,native_receipt=native,source_provenance=json.loads((ROOT.parent/'.cix-source.json').read_text()))
    wrapper=SOURCE.parent/'Cix.Native'
    readonly={str(p.relative_to(ROOT)):sha(p) for p in wrapper.rglob('*') if p.is_file()}
    result['readonly_before']=readonly
    for name in ['home','packages','tmp','fixtures','build']: (OUT/name).mkdir()
    config=OUT/'NuGet.Config'
    config.write_text('<configuration><packageSources><clear /></packageSources></configuration>\n')
    props=OUT/'Early.props'
    props.write_text('<Project><PropertyGroup><BaseIntermediateOutputPath>'+str(OUT)+'/obj/$(MSBuildProjectName)/</BaseIntermediateOutputPath><IntermediateOutputPath>'+str(OUT)+'/obj/$(MSBuildProjectName)/$(Configuration)/$(TargetFramework)/</IntermediateOutputPath><MSBuildProjectExtensionsPath>'+str(OUT)+'/obj/$(MSBuildProjectName)/</MSBuildProjectExtensionsPath><OutputPath>'+str(OUT)+'/bin/$(MSBuildProjectName)/</OutputPath></PropertyGroup></Project>\n')
    env=dict(os.environ,DOTNET_ROOT=str(PREFIX),DOTNET_CLI_HOME=str(OUT/'home'),NUGET_PACKAGES=str(OUT/'packages'),TMPDIR=str(OUT/'tmp'),DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',DOTNET_GENERATE_ASPNET_CERTIFICATE='false',DOTNET_ADD_GLOBAL_TOOLS_TO_PATH='false',HOME=str(OUT/'home'),DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true',DOTNET_MULTILEVEL_LOOKUP='0',DOTNET_PROCESSOR_COUNT='1',DOTNET_GCHeapHardLimit='0x10000000',MSBUILDDISABLENODEREUSE='1',NUGET_HTTP_CACHE_PATH=str(OUT/'packages/http'),NUGET_PLUGINS_CACHE_PATH=str(OUT/'packages/plugins'))
    guard(); result['payload_started']=True
    run([PREFIX/'dotnet','--info'],env)
    common=['-p:DirectoryBuildPropsPath='+str(props),'-p:RestoreConfigFile='+str(config),'-p:RestoreSources=','-p:NuGetAudit=false','-p:UseSharedCompilation=false','-p:BuildInParallel=false','-p:TargetLatestRuntimePatch=false','-p:RuntimeFrameworkVersion=8.0.31','-m:1','-nr:false']
    run([PREFIX/'dotnet','restore',SOURCE/'Consumer.csproj',*common],env)
    run([PREFIX/'dotnet','build',SOURCE/'Consumer.csproj','--no-restore','-c','Release',*common],env)
    run([CC,'-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(NATIVE/'source/rust/cix-native/include'),SOURCE/'cdecode.c',LIB,'-Wl,-rpath,'+str(NATIVE),'-o',OUT/'build/cdecode'],env)
    run([PREFIX/'dotnet',OUT/'bin/Consumer/net8.0/Consumer.dll',LIB,OUT/'fixtures'],env)
    for name in ['binary','empty']:
        for repeat in range(2): run([OUT/'build/cdecode',OUT/'fixtures'/('%s-%d.cix'%(name,repeat)),OUT/'fixtures'/(name+'.input')],env)
    maps=(OUT/'fixtures/producer-maps.txt').read_text()
    if str(LIB.resolve()) not in maps: raise RuntimeError('actual native library mapping absent')
    closure={line.split()[-1] for line in maps.splitlines() if len(line.split())>=6 and line.split()[-1].startswith('/')}
    result['producer_loaded_files']=[{'path':p,'sha256':sha(pathlib.Path(p))} for p in sorted(closure)]
    run(['/usr/bin/ldd',OUT/'build/cdecode'],env)
    decoder_closures=[]
    for index in range(5,9):
        decoder_maps=(OUT/('command-%02d.log'%index)).read_text()
        if str(LIB.resolve()) not in decoder_maps: raise RuntimeError('decoder actual native mapping absent')
        files={line.split()[-1] for line in decoder_maps.splitlines() if len(line.split())>=6 and line.split()[-1].startswith('/')}
        decoder_closures.append([{'path':p,'sha256':sha(pathlib.Path(p))} for p in sorted(files)])
    result['decoder_loaded_files']=decoder_closures
    result['native_resolved']={'path':str(LIB.resolve()),'sha256':sha(LIB)}
    result['readonly_after']={str(p.relative_to(ROOT)):sha(p) for p in wrapper.rglob('*') if p.is_file()}
    if result['readonly_after']!=readonly: raise RuntimeError('wrapper adjacent files changed')
    result['status']='PASS'
except BaseException as e: result['failure']=str(e)
finally:
    result.update(commands=records,samples=samples,after=snapshot(),phase_seconds=time.monotonic()-START,owned_allocated_bytes=allocated(ROOT/'evidence/cix-256')+allocated(SOURCE)+allocated(ROOT.parent/'evidence/cix-256'))
    (OUT/'result.json').write_text(json.dumps(result,indent=2)+'\n')
if result['status']!='PASS': sys.exit(1)
