#!/usr/bin/python3
"""CIX-255 bounded, pinned JNI producer and fresh C ABI oracle processes."""
import hashlib, json, os, pathlib, subprocess, sys, time
ROOT = pathlib.Path(__file__).resolve().parents[5]
SOURCE = pathlib.Path(__file__).resolve().parent
OUT = ROOT / 'evidence/cix-255'
JDK = pathlib.Path('/usr/lib/jvm/java-21-openjdk-amd64')
STAGE = pathlib.Path('/home/user/.local/share/cix/retained-output/sage-cix36-go-inputs-20261009')
RECEIPT = pathlib.Path('/home/user/.local/share/cix/retained-output/sage-cix36-java-inputs-20261009/input-receipt.json')
CG = pathlib.Path('/sys/fs/cgroup/cix.slice/cix-bau139.slice/cix-symphony-primary.service')
EXPECTED_CGROUP = '0::/cix.slice/cix-bau139.slice/cix-symphony-primary.service'
LIB = STAGE / 'libcix_native.so'
INCLUDE = STAGE / 'source/rust/cix-native/include'
CC = '/usr/bin/x86_64-linux-gnu-gcc-13'
CMAKE = '/usr/bin/cmake'
BUDGET = 268435456
START = time.monotonic()
records = []
samples = []

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def snapshot():
    return {name: (CG / name).read_text().strip() for name in
            ['cpu.max','memory.max','memory.current','memory.peak','memory.swap.max','memory.swap.current','memory.swap.peak']}
def owned_bytes():
    return sum(p.stat().st_size for directory in [OUT, SOURCE] for p in directory.rglob('*') if p.is_file())
def guard():
    state = snapshot()
    samples.append({'seconds': round(time.monotonic()-START, 3), **state})
    if int(state['memory.current']) >= 2000000000: raise RuntimeError('whole primary cgroup reaches ticket RAM budget; replan required')
    if state['memory.swap.max'] != '0' or state['memory.swap.current'] != '0': raise RuntimeError('zero-swap containment lost')
    if time.monotonic()-START >= 600 or owned_bytes() >= BUDGET: raise RuntimeError('phase/storage budget reached')

def run(args):
    guard()
    begin = time.monotonic()
    log = OUT / ('command-%02d.log' % len(records))
    env = dict(os.environ, JAVA_HOME=str(JDK), HOME=str(OUT/'cache'), TMPDIR=str(OUT/'cache'), XDG_CACHE_HOME=str(OUT/'cache'))
    with log.open('w') as stream:
        process = subprocess.Popen(['/usr/bin/taskset','-c','0', *map(str,args)], stdout=stream, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        try:
            placement = pathlib.Path('/proc/%d/cgroup' % process.pid).read_text().strip()
            if placement != EXPECTED_CGROUP: raise RuntimeError('unknown child cgroup placement: '+placement)
            while process.poll() is None:
                guard()
                time.sleep(.1)
        except BaseException:
            import signal
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise
    record = {'command': list(map(str,args)), 'affinity_cpu': 0, 'cgroup': placement, 'exit':process.returncode, 'seconds':time.monotonic()-begin,'log':str(log.relative_to(ROOT))}
    records.append(record)
    print(json.dumps(record), flush=True)
    if process.returncode: raise RuntimeError('focused check failed; see '+str(log))

OUT.mkdir(parents=True, exist_ok=True)
for name in ['cache','classes','fixtures']: (OUT/name).mkdir(exist_ok=True)
result = {'status':'FAIL', 'budget': {'cpu':1,'ram':2000000000,'swap':0,'gross_bytes':BUDGET,'phase_seconds':600}, 'measurement':'Whole existing primary cgroup sampled conservatively, includes other workers; no per-ticket hard-cap claim. Inherited CPU0 for payload descendants. Existing shared staging counted once, not copied.', 'before':snapshot()}
try:
    if pathlib.Path('/proc/self/cgroup').read_text().strip() != EXPECTED_CGROUP: raise RuntimeError('unknown producer placement')
    if sha(RECEIPT) != 'a8f2fee69bcd8f482b3e1d26b3a1902163ca5e47452c8a997d5e34c145f258d1': raise RuntimeError('receipt hash mismatch')
    receipt=json.loads(RECEIPT.read_text())
    verified=[]
    for entry in receipt['bindings']+receipt['observed_existing_recipe']:
        p=pathlib.Path(entry['path'])
        if p.stat().st_size != entry['bytes'] or sha(p) != entry['sha256']: raise RuntimeError('input/tool hash mismatch '+str(p))
        verified.append(entry)
    result['verified_inputs']=verified
    result['receipt_sha256']=sha(RECEIPT)
    result['source_provenance']=json.loads((ROOT.parent/'.cix-source.json').read_text())
    result['java_home']=str(JDK)
    result['extra_tools']=[{'path':str(p.resolve()),'sha256':sha(p.resolve())} for p in map(pathlib.Path, ['/usr/bin/python3','/usr/bin/taskset','/usr/bin/ldd','/usr/bin/gmake'])]
    result['component_provenance']=json.loads((STAGE/'input-receipt.json').read_text())['component_provenance']
    result['shared_stage_bytes_count_once']=sum(p.stat().st_size for p in STAGE.rglob('*') if p.is_file())
    result['source_hashes']={str(p.relative_to(ROOT)):sha(p) for p in SOURCE.iterdir() if p.is_file()}
    run([JDK/'bin/java','--version'])
    run([JDK/'bin/javac','--version'])
    run([CC,'--version'])
    run([CMAKE,'--version'])
    build=OUT/'build'
    run([CMAKE,'-S',ROOT/'rust/cix-native/bindings/java','-B',build,'-DCMAKE_BUILD_TYPE=Release', '-DCMAKE_C_COMPILER='+CC,
         '-DCIX_NATIVE_LIBRARY='+str(LIB),'-DCIX_NATIVE_INCLUDE_DIR='+str(INCLUDE),
         '-DJAVA_INCLUDE_PATH='+str(JDK/'include'),'-DJAVA_INCLUDE_PATH2='+str(JDK/'include/linux'),
         '-DJAVA_AWT_INCLUDE_PATH='+str(JDK/'include'),'-DJAVA_JVM_LIBRARY='+str(JDK/'lib/server/libjvm.so'),
         '-DJAVA_AWT_LIBRARY='+str(JDK/'lib/libjawt.so')])
    run([CMAKE,'--build',build,'--parallel','1'])
    run([JDK/'bin/javac','-J-Xmx64m','-J-XX:MaxMetaspaceSize=96m','-J-XX:ReservedCodeCacheSize=32m','-J-XX:ActiveProcessorCount=1','-d',OUT/'classes',ROOT/'rust/cix-native/bindings/java/src/main/java/dev/cix/binding/NativeCix.java',SOURCE/'Consumer.java'])
    run([CC,'-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(INCLUDE),SOURCE/'cdecode.c',LIB,'-Wl,-rpath,'+str(STAGE),'-o',OUT/'cdecode'])
    shim=(build/'libcix_jni.so').resolve()
    run([JDK/'bin/java','-Xmx64m','-XX:MaxMetaspaceSize=96m','-XX:ReservedCodeCacheSize=32m','-XX:ActiveProcessorCount=1','-Xss512k','-Djava.io.tmpdir='+str(OUT/'cache'),'-cp',OUT/'classes','Consumer',LIB,shim,OUT/'fixtures'])
    for repeat in range(2):
        for name in ['binary','empty']:
            run([OUT/'cdecode',OUT/'fixtures'/('%s-%d.cix'%(name,repeat)),OUT/'fixtures'/(name+'.input')])
    run(['/usr/bin/ldd',shim])
    run(['/usr/bin/ldd',OUT/'cdecode'])
    result['pair']={'native':str(LIB.resolve()),'native_sha256':sha(LIB),'jni':str(shim),'jni_sha256':sha(shim)}
    result['status']='PASS'
except BaseException as error:
    result['failure']=str(error)
finally:
    result.update(commands=records,samples=samples,after=snapshot(),phase_seconds=time.monotonic()-START,gross_owned_bytes=owned_bytes())
    (OUT/'result.json').write_text(json.dumps(result,indent=2)+'\n')
if result['status'] != 'PASS': sys.exit(1)
