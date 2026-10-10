#!/usr/bin/python3
"""CIX-301 future native qualification; requires a separately granted START.json.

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

SOURCE = Path(__file__).resolve().parent
DOTNET = SOURCE.parent
STAGE = Path('/home/user/.local/share/cix/retained-output/sage-cix36-dotnet-inputs-20261009')
NATIVE = Path('/home/user/.local/share/cix/retained-output/sage-cix36-go-inputs-20261009')
PREFIX = STAGE / 'prefix'
LIB = NATIVE / 'libcix_native.so'
CC = Path('/usr/bin/x86_64-linux-gnu-gcc-13')
CAPS = {'src': 4 << 20, 'output': 48 << 20, 'tmp': 24 << 20, 'evidence': 4 << 20}

def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()

def allocated(path):
    return sum(p.lstat().st_blocks * 512 for p in [path, *path.rglob('*')])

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
        for name in ['home', 'packages', 'scratch']: (root / 'tmp' / name).mkdir()
        (root / 'output' / 'fixtures').mkdir()
        config = root / 'src' / 'NuGet.Config'
        config.write_text('<configuration><packageSources><clear /></packageSources></configuration>\n')
        props = root / 'src' / 'Early.props'
        props.write_text('<Project><PropertyGroup><BaseIntermediateOutputPath>'+str(root)+'/tmp/obj/$(MSBuildProjectName)/</BaseIntermediateOutputPath><IntermediateOutputPath>'+str(root)+'/tmp/obj/$(MSBuildProjectName)/$(Configuration)/$(TargetFramework)/</IntermediateOutputPath><MSBuildProjectExtensionsPath>'+str(root)+'/tmp/obj/$(MSBuildProjectName)/</MSBuildProjectExtensionsPath><OutputPath>'+str(root)+'/output/bin/$(MSBuildProjectName)/</OutputPath></PropertyGroup></Project>\n')
        env = dict(os.environ, DOTNET_ROOT=str(PREFIX), DOTNET_CLI_HOME=str(root / 'tmp/home'),
                   NUGET_PACKAGES=str(root / 'tmp/packages'), TMPDIR=str(root / 'tmp/scratch'),
                   DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1', DOTNET_GENERATE_ASPNET_CERTIFICATE='false',
                   DOTNET_ADD_GLOBAL_TOOLS_TO_PATH='false', DOTNET_CLI_TELEMETRY_OPTOUT='1',
                   DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true', DOTNET_MULTILEVEL_LOOKUP='0',
                   DOTNET_PROCESSOR_COUNT='1', DOTNET_GCHeapHardLimit='0x10000000', MSBUILDDISABLENODEREUSE='1',
                   NUGET_HTTP_CACHE_PATH=str(root / 'tmp/packages/http'), NUGET_PLUGINS_CACHE_PATH=str(root / 'tmp/packages/plugins'))
        common = ['-p:DirectoryBuildPropsPath='+str(props), '-p:RestoreConfigFile='+str(config),
                  '-p:RestoreSources=', '-p:NuGetAudit=false', '-p:UseSharedCompilation=false',
                  '-p:BuildInParallel=false', '-p:TargetLatestRuntimePatch=false', '-p:RuntimeFrameworkVersion=8.0.31', '-m:1', '-nr:false']
        run([PREFIX / 'dotnet', '--info'], env)
        run([PREFIX / 'dotnet', 'restore', SOURCE / 'StreamConsumer.csproj', *common], env)
        run([PREFIX / 'dotnet', 'build', SOURCE / 'StreamConsumer.csproj', '--no-restore', '-c', 'Release', *common], env)
        run([CC, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-I'+str(NATIVE / 'source/rust/cix-native/include'),
             SOURCE / 'cdecode.c', LIB, '-Wl,-rpath,'+str(NATIVE), '-o', root / 'output/cdecode'], env)
        managed = run([PREFIX / 'dotnet', root / 'output/bin/StreamConsumer/net8.0/StreamConsumer.dll', LIB, root / 'output/fixtures'], env)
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
        if source_pins() != readonly: raise RuntimeError('frozen source changed or adjacent obj/bin appeared')
        result['status'] = 'PASS'
    except BaseException as e:
        result['failure'] = str(e)
    finally:
        result.update(after=controls(cg), stopped=time.monotonic(), partitions={n: allocated(root / n) for n in CAPS})
        (root / 'evidence/result.json').write_text(json.dumps(result, indent=2)+'\n')
    return 0 if result['status'] == 'PASS' else 1

if __name__ == '__main__': sys.exit(main())
