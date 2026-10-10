#!/usr/bin/python3
"""RC36 installed NuGet package qualification; requires a separately granted START.json.

No downloads, native build, installation or source-directory obj/bin writes.
Invoke under the selected CPU0 finite2GB/swap0 scope, passing an empty native
root containing only its externally granted START.json and bound source hash.
"""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import zipfile
import xml.etree.ElementTree as ET

SOURCE = Path(__file__).resolve().parent
DOTNET = SOURCE.parent
STAGE = Path('/home/user/.local/share/cix/retained-output/sage-cix36-dotnet-inputs-20261009')
NATIVE = Path('/home/user/.local/share/cix/retained-output/sage-cix36-go-inputs-20261009')
PREFIX = STAGE / 'prefix'
LIB = NATIVE / 'libcix_native.so'
CC = Path('/usr/bin/x86_64-linux-gnu-gcc-13')
CAPS = {'src': 8 << 20, 'package': 16 << 20, 'output': 16 << 20, 'tmp': 32 << 20, 'evidence': 8 << 20}

def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()

def allocated(path):
    total, seen = 0, set()
    for p in [path, *path.rglob('*')]:
        try: st = p.lstat()
        except FileNotFoundError: continue
        key = (st.st_dev, st.st_ino)
        if key not in seen:
            total += st.st_blocks * 512
            seen.add(key)
    return total

def cgroup():
    return Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split('::')[1].lstrip('/')

def controls(cg):
    return {n: (cg / n).read_text().strip() for n in ['memory.max', 'memory.swap.max', 'memory.current', 'memory.peak', 'memory.swap.current']}

def source_pins():
    return {str(p.relative_to(DOTNET)): sha(p) for p in DOTNET.rglob('*') if p.is_file()}

def main():
    if len(sys.argv) != 2: raise RuntimeError('pass a separately granted native root')
    root = Path(sys.argv[1]).resolve()
    clock = json.loads((root / 'START.json').read_text())
    if clock['effects_stop'] - clock['start'] != 900 or clock['deadline'] - clock['start'] != 1200:
        raise RuntimeError('native clock must be original selected900+300')
    if clock['source_manifest_sha256'] != sha(DOTNET.parents[3] / 'manifest.json'):
        raise RuntimeError('frozen source manifest mismatch')
    manifest = json.loads((DOTNET.parents[3] / 'manifest.json').read_text())
    for entry in manifest['files']:
        p = DOTNET.parents[3] / entry['path']
        if p.stat().st_size != entry['bytes'] or sha(p) != entry['sha256']:
            raise RuntimeError('frozen source/helper/input binding changed')
    cg = cgroup()
    state = controls(cg)
    if not 0 < int(state['memory.max']) <= 2000000000 or state['memory.swap.max'] != '0' or state['memory.swap.current'] != '0':
        raise RuntimeError('finite actual2GB/noSwap scope required before payload')
    if sorted(os.sched_getaffinity(0)) != [0]: raise RuntimeError('CPU0 required')
    for name in CAPS:
        (root / name).mkdir(exist_ok=False)
    records, samples = [], []
    last_sample = 0.0
    readonly = source_pins()
    result = {'status': 'FAIL', 'clock': clock, 'before': state, 'commands': records, 'samples': samples,
              'scope': 'Linuxx86-64 .NET8 independent CIXG1 Stream pump; no native interruption, full-engine or release claim'}

    def guard():
        nonlocal last_sample
        if time.monotonic() >= clock['effects_stop']: raise RuntimeError('immutable effects deadline reached')
        now = controls(cg)
        if now['memory.swap.max'] != '0' or now['memory.swap.current'] != '0': raise RuntimeError('swap containment lost')
        usage = {name: allocated(root / name) for name in CAPS}
        if any(usage[n] >= CAPS[n] for n in CAPS): raise RuntimeError('partition limit reached')
        if sum(usage.values()) + allocated(DOTNET) >= 80 << 20: raise RuntimeError('original partition sum reached')
        # The hard enclosing scope contains compiler/runtime descendants. Also
        # read actual membership and affinity; sampler is not an unsampled peak claim.
        table = {}
        for path in Path('/proc').iterdir():
            if not path.name.isdigit(): continue
            try:
                stat = (path / 'stat').read_text().rsplit(')', 1)[1].split()
                table[int(path.name)] = (int(stat[1]), int(stat[21]) * os.sysconf('SC_PAGE_SIZE'))
            except (OSError, ValueError, IndexError): continue
        selected = {os.getpid()}
        while True:
            more = {pid for pid, (parent, _) in table.items() if parent in selected}
            if more <= selected: break
            selected |= more
        rows = []
        for pid in sorted(selected):
            try:
                group = Path(f'/proc/{pid}/cgroup').read_text().strip().split('::')[1]
                affinity = sorted(os.sched_getaffinity(pid))
            except (OSError, ProcessLookupError): continue
            if Path('/sys/fs/cgroup') / group.lstrip('/') != cg or affinity != [0]:
                raise RuntimeError('descendant scope/CPU mismatch')
            rows.append({'pid': pid, 'rss': table.get(pid, (0, 0))[1], 'cgroup': group, 'affinity': affinity})
        monotonic = time.monotonic()
        if monotonic - last_sample >= 5 and len(samples) < 256:
            samples.append({'monotonic': monotonic, 'controls': now, 'partitions': usage, 'descendants': rows})
            last_sample = monotonic

    def run(args, env):
        guard()
        # Reserve likely command growth plus all-original selected custody/receipt
        # before each compiler/package/runtime command. Actual retained bytes
        # are measured again during guards; no cleanup or elision fits the copy.
        if allocated(root) + (16 << 20) + (2 << 20) >= 48 << 20:
            raise RuntimeError('prospective full selected custody growth exceeds48MiB')
        log = root / 'evidence' / ('command-%02d.log' % len(records))
        begin = time.monotonic()
        with log.open('w') as stream:
            p = subprocess.Popen([str(a) for a in args], stdout=stream, stderr=subprocess.STDOUT,
                                 env=env, start_new_session=True)
            try:
                while p.poll() is None:
                    guard()
                    if log.stat().st_size >= 256 << 10: raise RuntimeError('individual log limit reached')
                    time.sleep(.1)
            except BaseException:
                os.killpg(p.pid, signal.SIGKILL); p.wait(); raise
        records.append({'args': list(map(str, args)), 'exit': p.returncode,
                        'seconds': time.monotonic() - begin, 'log': str(log.relative_to(root))})
        if p.returncode: raise RuntimeError('focused command failed; preserve original log')
        if log.stat().st_size >= 256 << 10: raise RuntimeError('individual terminal log limit reached')
        return log

    try:
        if sha(STAGE / 'input-receipt.json') != 'e118b3ef7cd5f5be474769ec6ea88d7d67351bc6a00d2e0934c18ce276a5923b':
            raise RuntimeError('SDK receipt mismatch')
        receipt = json.loads((STAGE / 'input-receipt.json').read_text())
        if sha(STAGE / 'extracted-inventory.json') != receipt['inventory_sha256']: raise RuntimeError('inventory mismatch')
        inventory = json.loads((STAGE / 'extracted-inventory.json').read_text())
        if len(inventory) != 4704: raise RuntimeError('SDK inventory cardinality mismatch')
        for index, entry in enumerate(inventory):
            if index % 64 == 0: guard()
            p = PREFIX / entry['relative']
            if p.stat().st_size != entry['bytes'] or sha(p) != entry['sha256']: raise RuntimeError('changed SDK input')
        # Qualified archive remains read-only; no expansion or recopy.
        h = hashlib.sha512()
        with (STAGE / 'dotnet-sdk-8.0.425-linux-x64.tar.gz').open('rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
        if h.hexdigest() != receipt['archive_sha512']: raise RuntimeError('SDK archive changed')
        if sha(NATIVE / 'input-receipt.json') != receipt['compiler_native_receipt_sha256']: raise RuntimeError('native receipt changed')
        native = json.loads((NATIVE / 'input-receipt.json').read_text())
        for e in native['files']:
            if Path(e['path']).stat().st_size != e['bytes'] or sha(e['path']) != e['sha256']: raise RuntimeError('native dependency changed')
        for e in native['tools'].values():
            if 'resolved' in e and 'sha256' in e and sha(e['resolved']) != e['sha256']: raise RuntimeError('tool changed')
        if sha(LIB) != 'c950448f909f194e47d7afaa127541bf59acd3db443b1379a08d19f4792b9255': raise RuntimeError('qualified native library changed')
        result['inputs'] = {'sdk_receipt': receipt, 'native_receipt': native, 'readonly_before': readonly}
        provider_pins = json.loads((DOTNET.parents[3] / 'input-pins.json').read_text())['pins']
        for path, expected in provider_pins.items():
            if sha(path) != expected: raise RuntimeError('declared tool/provider changed: '+path)
        for name in ['home', 'scratch', 'http', 'plugins']: (root / 'tmp' / name).mkdir()
        (root / 'output' / 'fixtures').mkdir()
        config = root / 'src' / 'NuGet.Config'
        feed = root/'package/feed'; feed.mkdir()
        installed = root/'package/installed'; installed.mkdir()
        config.write_text('<configuration><packageSources><clear /><add key="private" value="'+str(feed)+'" /></packageSources></configuration>\n')
        props = root / 'src' / 'Early.props'
        props.write_text('<Project><PropertyGroup><BaseIntermediateOutputPath>'+str(root)+'/tmp/obj/$(MSBuildProjectName)/</BaseIntermediateOutputPath><IntermediateOutputPath>'+str(root)+'/tmp/obj/$(MSBuildProjectName)/$(Configuration)/$(TargetFramework)/</IntermediateOutputPath><MSBuildProjectExtensionsPath>'+str(root)+'/tmp/obj/$(MSBuildProjectName)/</MSBuildProjectExtensionsPath><OutputPath>'+str(root)+'/output/bin/$(MSBuildProjectName)/</OutputPath></PropertyGroup></Project>\n')
        env = dict(os.environ, DOTNET_ROOT=str(PREFIX), DOTNET_CLI_HOME=str(root / 'tmp/home'),
                   NUGET_PACKAGES=str(installed), TMPDIR=str(root / 'tmp/scratch'),
                   DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1', DOTNET_GENERATE_ASPNET_CERTIFICATE='false',
                   DOTNET_ADD_GLOBAL_TOOLS_TO_PATH='false', DOTNET_CLI_TELEMETRY_OPTOUT='1',
                   DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true', DOTNET_MULTILEVEL_LOOKUP='0',
                   DOTNET_PROCESSOR_COUNT='1', DOTNET_GCHeapHardLimit='0x10000000', MSBUILDDISABLENODEREUSE='1',
                   NUGET_HTTP_CACHE_PATH=str(root / 'tmp/http'), NUGET_PLUGINS_CACHE_PATH=str(root / 'tmp/plugins'))
        common = ['-p:DirectoryBuildPropsPath='+str(props), '-p:RestoreConfigFile='+str(config),
                  '-p:RestoreSources='+str(feed), '-p:NuGetAudit=false', '-p:UseSharedCompilation=false',
                  '-p:BuildInParallel=false', '-p:TargetLatestRuntimePatch=false', '-p:RuntimeFrameworkVersion=8.0.31', '-m:1', '-nr:false']
        wrapper_inputs = json.loads((DOTNET.parents[3]/'wrapper-inputs.json').read_text())
        producer = root/'src/Cix.Native'; producer.mkdir()
        for entry in wrapper_inputs['files']:
            origin = Path(wrapper_inputs['root'])/entry['path']
            if origin.stat().st_size != entry['bytes'] or sha(origin) != entry['sha256']: raise RuntimeError('current readonly wrapper changed')
            destination = producer/Path(entry['path']).name
            if allocated(root/'src') + ((entry['bytes']+4095)//4096)*4096 + 8192 >= CAPS['src']: raise RuntimeError('wrapper snapshot prewrite fit')
            destination.write_bytes(origin.read_bytes())
        package_props = ['-p:PackageId=Cix.Native', '-p:Version=0.1.0-cix-private', '-p:PackageVersion=0.1.0-cix-private', '-p:PackageLicenseExpression=MIT', '-p:Description=CIX managed public bounded adapters. Native provider supplied separately']
        run([PREFIX/'dotnet', '--info'], env)
        run([PREFIX/'dotnet', 'restore', producer/'Cix.Native.csproj', *common, *package_props], env)
        run([PREFIX/'dotnet', 'build', producer/'Cix.Native.csproj', '--no-restore', '-c', 'Release', *common, *package_props], env)
        run([PREFIX/'dotnet', 'pack', producer/'Cix.Native.csproj', '--no-build', '--no-restore', '-c', 'Release', '--output', feed, *common, *package_props], env)
        packed = feed/'Cix.Native.0.1.0-cix-private.nupkg'
        if not packed.is_file() or packed.stat().st_size >= 2 << 20: raise RuntimeError('private package missing/oversized')
        with zipfile.ZipFile(packed) as package:
            members = package.infolist()
            if sum(e.file_size for e in members) >= 4 << 20: raise RuntimeError('package member expansion cap')
            for e in members:
                path = Path(e.filename)
                if path.is_absolute() or '..' in path.parts: raise RuntimeError('unsafe package path')
            nuspecs = [e.filename for e in members if e.filename.endswith('.nuspec')]
            if len(nuspecs) != 1: raise RuntimeError('one package manifest required')
            spec = ET.fromstring(package.read(nuspecs[0]))
            metadata = next(e for e in spec.iter() if e.tag.split('}')[-1] == 'metadata')
            fields = {e.tag.split('}')[-1]: e.text for e in metadata}
            if fields.get('id') != 'Cix.Native' or fields.get('version') != '0.1.0-cix-private': raise RuntimeError('package identity mismatch')
            package_dll = package.read('lib/net8.0/Cix.Native.dll')
            if hashlib.sha256(package_dll).hexdigest() != sha(root/'output/bin/Cix.Native/net8.0/Cix.Native.dll'): raise RuntimeError('packed assembly differs from producer')
            result['package_members'] = [{'path':e.filename,'bytes':e.file_size,'sha256':hashlib.sha256(package.read(e.filename)).hexdigest()} for e in members if not e.is_dir()]
        run([PREFIX/'dotnet', 'restore', SOURCE/'PackageConsumer.csproj', *common], env)
        assets = json.loads((root/'tmp/obj/PackageConsumer/project.assets.json').read_text())
        library = assets['libraries'].get('Cix.Native/0.1.0-cix-private')
        if not library or library.get('type') != 'package': raise RuntimeError('consumer did not resolve NuGet package')
        folders = list(assets.get('packageFolders', {}))
        if len(folders) != 1 or Path(folders[0]).resolve() != installed: raise RuntimeError('unexpected global package search root')
        runtime_dll = installed/'cix.native/0.1.0-cix-private/lib/net8.0/Cix.Native.dll'
        if not runtime_dll.is_file() or sha(runtime_dll) != hashlib.sha256(package_dll).hexdigest(): raise RuntimeError('installed NuGet assembly mismatch')
        run([PREFIX/'dotnet', 'build', SOURCE/'PackageConsumer.csproj', '--no-restore', '-c', 'Release', *common], env)
        copied_dll = root/'output/bin/PackageConsumer/net8.0/Cix.Native.dll'
        if sha(copied_dll) != sha(runtime_dll): raise RuntimeError('consumer runtime assembly differs from installed package')
        result['package_identity'] = {'path':str(packed),'sha256':sha(packed),'nuspec':fields,'installed_assembly':str(runtime_dll),'installed_sha256':sha(runtime_dll),'consumer_assembly':str(copied_dll),'consumer_sha256':sha(copied_dll),'assets_sha256':sha(root/'tmp/obj/PackageConsumer/project.assets.json')}
        run([CC, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-I'+str(NATIVE / 'source/rust/cix-native/include'),
             SOURCE / 'cdecode.c', LIB, '-Wl,-rpath,'+str(NATIVE), '-o', root / 'output/cdecode'], env)
        managed = run([PREFIX / 'dotnet', root / 'output/bin/PackageConsumer/net8.0/PackageConsumer.dll', LIB, root / 'output/fixtures'], env)
        if ('PACKAGE_ASSEMBLY '+str(copied_dll)) not in managed.read_text().splitlines(): raise RuntimeError('actual managed assembly load identity absent')
        logs = [managed]
        pairs = json.loads((root / 'output/fixtures/restoration-pairs.json').read_text())
        if len(pairs) != 8 or len(set(pairs)) != 8: raise RuntimeError('expected every successful archive fixture')
        for name in pairs:
            if not name.replace('-', '').isalnum(): raise RuntimeError('invalid fixture name')
            logs.append(run([root / 'output/cdecode', root / f'output/fixtures/{name}.cix', root / f'output/fixtures/{name}.input'], env))
        result['loader_maps'] = []
        for log in logs:
            paths = {line.split()[-1] for line in log.read_text().splitlines()
                     if len(line.split()) >= 6 and line.split()[-1].startswith('/')}
            if str(LIB.resolve()) not in paths: raise RuntimeError('actual qualified native mapping absent')
            qualified = []
            for p in sorted(paths):
                actual = sha(p)
                if p.startswith(str(root / 'output')+'/'):
                    expected = actual  # newly built artifact bound below, not a retained provider
                else:
                    expected = provider_pins.get(str(Path(p).resolve()))
                if expected != actual: raise RuntimeError('unbound loader provider: '+p)
                qualified.append({'path': p, 'sha256': actual})
            result['loader_maps'].append(qualified)
        result['built_artifacts'] = {str(p.relative_to(root)): sha(p) for p in (root / 'output').rglob('*') if p.is_file()}
        for entry in wrapper_inputs['files']:
            if sha(Path(wrapper_inputs['root'])/entry['path']) != entry['sha256']: raise RuntimeError('readonly wrapper changed during build')
        for path, expected in provider_pins.items():
            if sha(path) != expected: raise RuntimeError('retained provider changed during execution')
        if source_pins() != readonly: raise RuntimeError('frozen source changed or adjacent obj/bin appeared')
        result['status'] = 'PASS'
    except BaseException as e:
        result['failure'] = str(e)
    finally:
        result.update(after=controls(cg), stopped=time.monotonic(), partitions={n: allocated(root / n) for n in CAPS})
        (root / 'evidence/result.json').write_text(json.dumps(result, indent=2)+'\n')
    return 0 if result['status'] == 'PASS' else 1

if __name__ == '__main__': sys.exit(main())
