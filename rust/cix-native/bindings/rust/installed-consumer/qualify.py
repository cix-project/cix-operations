#!/usr/bin/python3
"""Separate offline package/install/Cargo qualification, never a source-phase run."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tarfile
import time
import tomllib

HERE = Path(__file__).resolve().parent
SOURCE_ROOT = HERE.parents[4]
TOOL = Path('/home/user/.rustup/toolchains/stable-x86_64-unknown-linux-gnu/bin')
NATIVE = Path('/home/user/.local/share/cix/retained-output/sage-cix36-go-inputs-20261009')
PARTS = {'src': 16 << 20, 'package': 32 << 20, 'target': 320 << 20,
         'tmp': 16 << 20, 'evidence': 8 << 20}

def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''): h.update(block)
    return h.hexdigest()

def allocated(root):
    total = 0
    seen = set()
    for p in [root, *root.rglob('*')]:
        try: st = p.lstat()
        except FileNotFoundError: continue
        key = (st.st_dev, st.st_ino)
        if key not in seen:
            total += st.st_blocks * 512
            seen.add(key)
    return total

def control(cg):
    return {n: (cg / n).read_text().strip() for n in
            ['memory.max', 'memory.swap.max', 'memory.current', 'memory.peak', 'memory.swap.current']}

def main():
    if len(sys.argv) != 2: raise RuntimeError('pass new separately clocked native root')
    root = Path(sys.argv[1]).resolve()
    clock = json.loads((root / 'START.json').read_text())
    if clock['effects_stop'] - clock['start'] != 2100 or clock['deadline'] - clock['start'] != 2700:
        raise RuntimeError('requires original selected2100+600 clock')
    if sha(Path(__file__).resolve()) != clock['executed_harness_sha256']:
        raise RuntimeError('executed helper identity mismatch')
    if sha(SOURCE_ROOT / 'manifest.json') != clock['source_manifest_sha256']:
        raise RuntimeError('frozen source manifest mismatch')
    for e in json.loads((SOURCE_ROOT / 'manifest.json').read_text())['files']:
        p = SOURCE_ROOT / e['path']
        if p.stat().st_size != e['bytes'] or sha(p) != e['sha256']: raise RuntimeError('source/helper changed')
    cg = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split('::')[1].lstrip('/')
    before = control(cg)
    if not 0 < int(before['memory.max']) <= 1979998208 or before['memory.swap.max'] != '0' or before['memory.swap.current'] != '0':
        raise RuntimeError('finite selected hard2GB/noSwap required before payload')
    if sorted(os.sched_getaffinity(0)) != [0]: raise RuntimeError('CPU0 required')
    for name in PARTS: (root / name).mkdir(exist_ok=False)
    commands, samples = [], []
    result = {'status': 'FAIL', 'clock': clock, 'before': before, 'commands': commands, 'samples': samples}
    last_sample = 0.0

    def guard():
        nonlocal last_sample
        now = time.monotonic()
        if now >= clock['effects_stop']: raise RuntimeError('immutable effects deadline')
        state = control(cg)
        if state['memory.swap.max'] != '0' or state['memory.swap.current'] != '0': raise RuntimeError('swap containment lost')
        sizes = {n: allocated(root / n) for n in PARTS}
        if any(sizes[n] >= PARTS[n] for n in PARTS): raise RuntimeError('partition limit reached; preserve/replan')
        table = {}
        for p in Path('/proc').iterdir():
            if not p.name.isdigit(): continue
            try:
                s = (p / 'stat').read_text().rsplit(')', 1)[1].split()
                table[int(p.name)] = (int(s[1]), int(s[21]) * os.sysconf('SC_PAGE_SIZE'))
            except (OSError, ValueError, IndexError): continue
        chosen = {os.getpid()}
        while True:
            more = {pid for pid, (parent, _) in table.items() if parent in chosen}
            if more <= chosen: break
            chosen |= more
        rows = []
        for pid in sorted(chosen):
            try:
                group = Path(f'/proc/{pid}/cgroup').read_text().strip().split('::')[1]
                affinity = sorted(os.sched_getaffinity(pid))
            except (OSError, ProcessLookupError): continue
            if Path('/sys/fs/cgroup') / group.lstrip('/') != cg or affinity != [0]: raise RuntimeError('descendant containment lost')
            rows.append({'pid': pid, 'cgroup': group, 'affinity': affinity, 'rss': table.get(pid, (0, 0))[1]})
        if now - last_sample >= 5 and len(samples) < 512:
            samples.append({'monotonic': now, 'controls': state, 'partitions': sizes, 'descendants': rows})
            last_sample = now

    def run(args, env, data=None, loader=False):
        guard(); begin = time.monotonic()
        log = root / 'evidence' / ('command-%02d.log' % len(commands))
        # File-backed stdin avoids a blocked parent write to an unconsumed pipe.
        input_path = root / 'tmp' / ('stdin-%02d.bin' % len(commands))
        input_path.write_bytes(data or b'')
        child_env = env
        if loader:
            child_env = dict(env, LD_DEBUG='libs', LD_DEBUG_OUTPUT=str(root/'evidence'/('example-loader-%02d' % len(commands))))
        with log.open('wb') as out, input_path.open('rb') as inp:
            p = subprocess.Popen(list(map(str, args)), env=child_env, stdin=inp, stdout=out,
                                 stderr=subprocess.STDOUT, start_new_session=True)
            try:
                while p.poll() is None:
                    guard()
                    if log.stat().st_size >= 2 << 20: raise RuntimeError('individual log cap')
                    time.sleep(.1)
            except BaseException:
                os.killpg(p.pid, signal.SIGKILL); p.wait(); raise
        commands.append({'args': list(map(str, args)), 'exit': p.returncode, 'seconds': time.monotonic()-begin,
                         'log': str(log.relative_to(root))})
        if p.returncode or log.stat().st_size >= 2 << 20: raise RuntimeError('command failed; preserve original log')
        return log

    try:
        declared = json.loads((SOURCE_ROOT / 'input-pins.json').read_text())
        pins = declared['pins']
        for i, (path, expected) in enumerate(pins.items()):
            if i % 64 == 0: guard()
            if sha(path) != expected: raise RuntimeError('changed input/provider: '+path)
        source = json.loads((SOURCE_ROOT / 'crate-source.json').read_text())
        crate = root / 'src' / 'crate'
        crate.mkdir()
        for e in source['files']:
            origin = Path(source['root']) / e['path']
            if sha(origin) != e['sha256'] or origin.stat().st_size != e['bytes']: raise RuntimeError('crate input changed')
            guard()
            destination = crate / e['path']; destination.parent.mkdir(parents=True, exist_ok=True)
            if allocated(root / 'src') + e['bytes'] + 8192 >= PARTS['src']: raise RuntimeError('source snapshot would exceed partition')
            destination.write_bytes(origin.read_bytes())
        registry_inputs = json.loads((SOURCE_ROOT/'registry-diagnosis.json').read_text())
        home = root/'target/cargo-home'; home.mkdir()
        (home/'config.toml').write_text('[net]\noffline=true\n[registries.crates-io]\nprotocol="sparse"\n')
        index = home/'registry/index/index.crates.io-1949cf8c6b5b557f'
        records = []
        for e in registry_inputs['locked_index_metadata']:
            guard()
            origin = Path(e['path'])
            if origin.stat().st_size != e['bytes'] or sha(origin) != e['sha256']: raise RuntimeError('metadata input changed')
            dest = index/e['relative']; dest.parent.mkdir(parents=True,exist_ok=True)
            if allocated(root/'target') + ((e['bytes']+4095)//4096)*4096 + 8192 >= PARTS['target']: raise RuntimeError('metadata prewrite fit failed')
            if dest.exists():
                if sha(dest) != e['sha256']: raise RuntimeError('existing metadata changed')
            else: dest.write_bytes(origin.read_bytes())
            if sha(dest) != e['sha256']: raise RuntimeError('metadata copy changed')
            records.append(dict(e, copied_path=str(dest), allocated=dest.stat().st_blocks*512))
        for e in registry_inputs['locked_archives']:
            if sha(e['path']) != e['sha256'] or e['sha256'] != e['lock_checksum']: raise RuntimeError('locked archive changed')
            marker = Path(e['path'].replace('/cache/','/src/').removesuffix('.crate'))/'.cargo-ok'
            if not marker.is_file(): raise RuntimeError('readonly source extraction marker absent')
        (home/'registry/cache').symlink_to('/home/user/.cargo/registry/cache',target_is_directory=True)
        (home/'registry/src').symlink_to('/home/user/.cargo/registry/src',target_is_directory=True)
        result['registry_metadata'] = records
        result['registry_metadata_allocated'] = sum(e['allocated'] for e in records)
        (root/'evidence/registry-metadata.json').write_text(json.dumps({'records':records,'target_allocated':allocated(root/'target')},indent=2)+'\n')
        guard()
        prefix = root / 'src' / 'native-link'; prefix.mkdir()
        for name in ['liblz4.so', 'libsnappy.so']:
            provider = Path(declared['native_link'][name])
            (prefix / name).symlink_to(provider)
        env = dict(os.environ, PATH=str(TOOL)+':/usr/bin:/bin', RUSTC=str(TOOL/'rustc'),
                   CARGO_HOME=str(home), CARGO_TARGET_DIR=str(root/'target'), CARGO_NET_OFFLINE='true',
                   CARGO_BUILD_JOBS='1', CARGO_INCREMENTAL='0', CARGO_PROFILE_DEV_DEBUG='0',
                   CARGO_PROFILE_TEST_DEBUG='0', CARGO_PROFILE_RELEASE_DEBUG='0',
                   CIX_NATIVE_LIBRARY_DIR=str(prefix), TMPDIR=str(root/'tmp'),
                   RUSTFLAGS='-C codegen-units=1', CC='/usr/bin/x86_64-linux-gnu-gcc-13',
                   CXX='/usr/bin/x86_64-linux-gnu-g++-13', AR='/usr/bin/x86_64-linux-gnu-ar',
                   OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', RAYON_NUM_THREADS='1')
        cargo = TOOL / 'cargo'
        # Resolution is a named offline prerequisite; no fallback to shared cache/network.
        run([cargo, 'metadata', '--offline', '--locked', '--format-version', '1', '--no-deps', '--manifest-path', crate/'Cargo.toml'], env)
        run([cargo, 'package', '--offline', '--locked', '--no-verify', '--allow-dirty', '--manifest-path', crate/'Cargo.toml'], env)
        package = root / 'target/package/cix-native-0.1.0.crate'
        if package.stat().st_size >= 12 << 20: raise RuntimeError('package artifact ceiling')
        packed = root / 'package/cix-native-0.1.0.crate'; packed.write_bytes(package.read_bytes())
        installed = root / 'package/installed'; installed.mkdir()
        with tarfile.open(packed, 'r:gz') as archive:
            members = archive.getmembers()
            total = sum(m.size for m in members)
            if total + packed.stat().st_size + allocated(root/'package') + (len(members)+8)*4096 >= PARTS['package']:
                raise RuntimeError('installed package would exceed partition')
            for member in members:
                p = Path(member.name)
                if p.is_absolute() or '..' in p.parts or not p.parts or p.parts[0] != 'cix-native-0.1.0':
                    raise RuntimeError('invalid package member path')
                if not (member.isfile() or member.isdir()): raise RuntimeError('nonregular package member')
            archive.extractall(installed, filter='data')
        lib = installed / 'cix-native-0.1.0'
        for required in ['Cargo.toml', 'Cargo.lock', 'build.rs', 'src/lib.rs', 'examples/incremental_stdio.rs',
                         'vendor/libzpaq715/libzpaq.cpp', 'vendor/libzpaq715/libzpaq.h',
                         'vendor/libbsc/libbsc/libbsc/libbsc.cpp', 'THIRD_PARTY_NOTICES.txt']:
            if not (lib / required).is_file(): raise RuntimeError('package missing required source: '+required)
        result['installed_members'] = [{'path': str(p.relative_to(lib)), 'bytes': p.stat().st_size, 'sha256': sha(p)}
                                      for p in sorted(lib.rglob('*')) if p.is_file()]
        consumer = root / 'src/consumer'; (consumer / 'src').mkdir(parents=True)
        (consumer / 'Cargo.toml').write_text((HERE/'Cargo.toml.in').read_text().replace('@INSTALLED_CRATE@', str(lib)))
        (consumer / 'src/main.rs').write_bytes((HERE/'src/main.rs').read_bytes())
        run([cargo, 'build', '--offline', '--locked', '--lib', '--manifest-path', lib/'Cargo.toml'], env)
        run([cargo, 'build', '--offline', '--locked', '--example', 'incremental_stdio', '--manifest-path', lib/'Cargo.toml'], env)
        (consumer/'Cargo.lock').write_bytes((lib/'Cargo.lock').read_bytes())
        run([cargo, 'generate-lockfile', '--offline', '--manifest-path', consumer/'Cargo.toml'], env)
        locked = {(e['name'],e['version'],e.get('checksum')) for e in tomllib.loads((lib/'Cargo.lock').read_text())['package'] if e.get('source','').startswith('registry+')}
        resolved = {(e['name'],e['version'],e.get('checksum')) for e in tomllib.loads((consumer/'Cargo.lock').read_text())['package'] if e.get('source','').startswith('registry+')}
        if not resolved <= locked: raise RuntimeError('consumer registry versions/checksums differ from pinned package lock')
        result['consumer_lock_registry_packages'] = len(resolved)

        run([cargo, 'build', '--offline', '--locked', '--features', 'cix-native/default', '--manifest-path', consumer/'Cargo.toml'], env)
        fixtures = root / 'package/fixtures'
        consumer_log = run([root/'target/debug/cix-installed-consumer', fixtures], env)
        cdecoder = root / 'target/cdecode'
        run(['/usr/bin/x86_64-linux-gnu-gcc-13', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
             '-I'+str(NATIVE/'source/rust/cix-native/include'), HERE/'cdecode.c', NATIVE/'libcix_native.so',
             '-Wl,-rpath,'+str(NATIVE), '-o', cdecoder], env)
        restore_logs = []
        for name in ['fixture-0', 'fixture-0-repeat', 'fixture-1', 'fixture-1-repeat', 'fixture-2', 'fixture-2-repeat', 'post-failure']:
            restore_logs.append(run([cdecoder, fixtures/(name+'.cix'), fixtures/(name+'.input')], env))
        # The existing Cargo example is built from the actual installed package.
        data = (fixtures/'fixture-1.input').read_bytes()
        example = root/'target/debug/examples/incremental_stdio'
        log = run([example, 'encode', len(data), 1 << 20], env, data, loader=True)
        encoded = log.read_bytes()
        (fixtures/'example.cix').write_bytes(encoded); (fixtures/'example.input').write_bytes(data)
        restored = run([example, 'decode', len(encoded), len(data)], env, encoded, loader=True).read_bytes()
        if restored != data: raise RuntimeError('installed Cargo example restore mismatch')
        restore_logs.append(run([cdecoder, fixtures/'example.cix', fixtures/'example.input'], env))
        result['loader_maps'] = []
        for log in [consumer_log, *restore_logs]:
            mapped = {line.split()[-1] for line in log.read_text().splitlines()
                      if len(line.split()) >= 6 and line.split()[-1].startswith('/')}
            closure = []
            for path in sorted(mapped):
                identity = sha(path)
                if not path.startswith(str(root/'target')+'/') and pins.get(str(Path(path).resolve())) != identity:
                    raise RuntimeError('unbound loader provider: '+path)
                closure.append({'path': path, 'sha256': identity})
            if not closure: raise RuntimeError('actual loader maps absent')
            result['loader_maps'].append(closure)
        result['example_loader_providers'] = []
        debug_logs = sorted((root/'evidence').glob('example-loader-*.*'))
        if len(debug_logs) != 2: raise RuntimeError('both fresh example loader logs required')
        for log in debug_logs:
            initialized = {line.split('calling init:', 1)[1].strip() for line in log.read_text().splitlines()
                           if 'calling init:' in line}
            if not initialized: raise RuntimeError('example actual initialized providers absent')
            records = []
            for path in sorted(initialized):
                if not Path(path).is_absolute(): raise RuntimeError('unresolved example provider')
                actual = sha(path)
                if pins.get(str(Path(path).resolve())) != actual: raise RuntimeError('unbound example provider')
                records.append({'path': path, 'sha256': actual})
            result['example_loader_providers'].append(records)
        result['package_sha256'] = sha(packed)
        result['built_products'] = {str(p.relative_to(root)): sha(p) for p in
            [root/'target/debug/cix-installed-consumer', example, cdecoder,
             root/'target/debug/libcix_native.rlib', root/'target/debug/libcix_native.a', root/'target/debug/libcix_native.so']}
        for e in source['files']:
            if sha(crate/e['path']) != e['sha256']: raise RuntimeError('read-only canonical source changed')
        result['status'] = 'PASS'
    except BaseException as error:
        result['failure'] = str(error)
    finally:
        result.update(stopped=time.monotonic(), after=control(cg), partitions={n: allocated(root/n) for n in PARTS})
        (root/'evidence/result.json').write_text(json.dumps(result, indent=2)+'\n')
    return 0 if result['status'] == 'PASS' else 1

if __name__ == '__main__': sys.exit(main())
