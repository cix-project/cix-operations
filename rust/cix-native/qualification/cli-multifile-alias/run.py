#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""One fresh native uncix multi-file journey; requires an admitted private root."""
import hashlib, json, os, pathlib, re, signal, sys, time, traceback

def digest(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def main():
    root = pathlib.Path(sys.argv[1]).resolve()
    clock = json.loads((root / 'clock.json').read_text())
    pins = json.loads((root / 'pins/input-pins.json').read_text())
    cg = pathlib.Path('/sys/fs/cgroup') / pathlib.Path('/proc/self/cgroup').read_text().strip().split('::')[1].lstrip('/')
    assert os.sched_getaffinity(0) == {0}
    assert 0 < int((cg / 'memory.max').read_text()) <= 536870912
    assert (cg / 'memory.swap.max').read_text().strip() == '0'
    assert time.monotonic() < clock['execution_end']
    binary = root / 'private-bin/cix'
    alias = root / 'private-bin/uncix'
    assert alias.is_symlink() and os.readlink(alias) == 'cix'
    assert alias.resolve() == binary and digest(binary) == clock['binary_sha256']
    pins[str(binary)] = digest(binary)
    for path, sha in pins.items():
        assert digest(path) == sha, path
    history, commands, maps, checks, groups = {}, [], {}, [], []
    peak, failure, status = 0, None, 'FAIL'
    terminal = root / 'phase-terminal'
    fixtures = root / 'fixtures'
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(root / 'home-tmp/home'),
           'TMPDIR': str(root / 'home-tmp/tmp'), 'LANG': 'C', 'LC_ALL': 'C',
           'OMP_NUM_THREADS': '1', 'LD_DEBUG': 'libs,files',
           'LD_DEBUG_OUTPUT': str(terminal / 'loader')}

    def account(enforce=True):
        nonlocal peak
        peak = max(peak, int((cg / 'memory.current').read_text()))
        for path in [root, *root.rglob('*')]:
            try:
                st = path.lstat()
            except FileNotFoundError:
                continue
            key = str(path.relative_to(root))
            history[key] = max(history.get(key, 0), st.st_size, st.st_blocks * 512)
        partitions = {name: sum(v for k, v in history.items() if k == name or k.startswith(name + '/'))
                      for name in clock['partition_MiB']}
        if enforce:
            for name, cap in clock['partition_MiB'].items():
                assert partitions[name] + (65536 if name == 'phase-terminal' else 0) < cap * 1048576, name
            assert sum(history.values()) + 65536 < clock['original_limit']
        return sum(history.values()), partitions

    def require(condition, label):
        if not condition:
            raise RuntimeError(label)
        checks.append(label)

    def journal(record):
        with (terminal / 'children.jsonl').open('a') as stream:
            stream.write(json.dumps(record) + '\n')
            stream.flush()
            os.fsync(stream.fileno())

    def snapshot(pid):
        proc = pathlib.Path('/proc') / str(pid)
        try:
            if (proc / 'exe').resolve() != binary:
                return
            text = (proc / 'maps').read_text()
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            return
        observed = maps.setdefault(str(pid), {})
        for line in text.splitlines():
            parts = line.split(None, 5)
            if len(parts) == 6 and parts[5].startswith('/'):
                path = pathlib.Path(parts[5]).resolve()
                assert str(path) in pins and digest(path) == pins[str(path)], str(path)
                observed[str(path)] = {'sha256': pins[str(path)], 'bytes': path.stat().st_size}

    def run(label, executable, args, directory, expected):
        assert len(commands) < 16 and time.monotonic() < clock['execution_end']
        assert executable.resolve() == binary and digest(binary) == clock['binary_sha256']
        account()
        output, error = terminal / (label + '.stdout'), terminal / (label + '.stderr')
        reader, writer = os.pipe()
        with output.open('xb') as stdout, error.open('xb') as stderr:
            pid = os.fork()
            if pid == 0:
                try:
                    os.close(writer)
                    os.setsid()
                    os.dup2(stdout.fileno(), 1)
                    os.dup2(stderr.fileno(), 2)
                    with open('/dev/null', 'rb') as stdin:
                        os.dup2(stdin.fileno(), 0)
                    token = os.read(reader, 1)
                    os.close(reader)
                    if token != b'G': os._exit(126)
                    os.chdir(directory)
                    os.execve(executable, [str(executable), *args], env)
                except BaseException:
                    traceback.print_exc()
                    os._exit(127)
            os.close(reader)
            record = {'label': label, 'argv': [str(executable), *args], 'cwd': str(directory),
                      'pid': pid, 'starttime': pathlib.Path(f'/proc/{pid}/stat').read_text().split(')')[1].split()[19],
                      'executable_sha256': clock['binary_sha256'], 'target_exec_gated': True}
            commands.append(record)
            try:
                journal(dict(record, event='START_BEFORE_TARGET_EXEC'))
                os.write(writer, b'G'); os.close(writer); writer = None
                while True:
                    snapshot(pid)
                    done, waitstatus = os.waitpid(pid, os.WNOHANG)
                    if done:
                        code = os.waitstatus_to_exitcode(waitstatus)
                        break
                    account()
                    if (time.monotonic() >= clock['execution_end'] or
                        output.stat().st_size > 131072 or error.stat().st_size > 65536):
                        raise RuntimeError('fixed clock/stdio cap')
                    time.sleep(.005)
            except BaseException:
                if writer is not None: os.close(writer)
                try: os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError:
                    try: os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError: pass
                try: _, waitstatus = os.waitpid(pid, 0); record['reaped_exit'] = os.waitstatus_to_exitcode(waitstatus)
                except ChildProcessError: record['reaped_exit'] = 'already waited'
                journal(dict(record, event='FAILURE_GROUP_KILL_WAIT'))
                raise
            record['reaped_exit'] = code
            journal(dict(record, event='WAITED_EXIT'))
        require(output.stat().st_size <= 131072 and error.stat().st_size <= 65536, label + ' stdio cap')
        require((code == 0) == expected, label + ' exit')
        require(output.read_bytes() == b'', label + ' clean binary stdout')
        account()
        return error.read_bytes()

    def copied_archives(directory, archives):
        directory.mkdir()
        for name, data in archives.items():
            (directory / name).write_bytes(data)
        return directory

    def unchanged_archives(directory, archives):
        for name, data in archives.items():
            require((directory / name).read_bytes() == data, 'archive input preserved ' + name)
        require(not list(directory.glob('.*.cix-tmp-*')), 'owned atomic temporaries absent')

    try:
        names = ['-αlpha', 'βeta']
        expected = {names[0]: bytes((i * 31 + (i >> 4)) & 255 for i in range(65536)),
                    names[1]: (b'multi-file alias\x00\xff' * 4096)[:65536]}
        original = fixtures / 'new-encode'; original.mkdir()
        for name, data in expected.items(): (original / name).write_bytes(data)
        controls = ['--memory', '64MiB', '--threads', '1', '-k']
        run('fresh-multifile-encode', binary,
            ['--fast', '--format', 'cixg1', '--memory', '256MiB', '--threads', '1', '-k', '--', *names], original, True)
        archives = {}
        for name, data in expected.items():
            require((original / name).read_bytes() == data, 'new encode keeps input ' + name)
            archive = (original / (name + '.cix')).read_bytes()
            require(archive.startswith(b'CIXG1') and len(archive) <= 147456, 'new bounded G1 ' + name)
            archives[name + '.cix'] = archive
        archive_names = list(archives)
        good = copied_archives(fixtures / 'alias-good', archives)
        run('uncix-two-file-restore', alias, [*controls, '--', *archive_names], good, True)
        for name, data in expected.items(): require((good / name).read_bytes() == data, 'alias exact restore ' + name)
        unchanged_archives(good, archives)
        bad = copied_archives(fixtures / 'alias-corrupt-isolation', archives)
        damaged = bytearray(archives[archive_names[0]]); damaged[0] ^= 0x80
        (bad / archive_names[0]).write_bytes(damaged)
        sentinel = b'PREEXISTING_DESTINATION_KEEP'
        (bad / names[0]).write_bytes(sentinel)
        error = run('uncix-corrupt-continues', alias, ['-f', *controls, '--', *archive_names], bad, False)
        require(b'1 of 2 input files failed' in error and names[0].encode() in error, 'corrupt per-file aggregate diagnostic')
        require((bad / names[0]).read_bytes() == sentinel, 'corrupt forced destination preserved')
        require((bad / names[1]).read_bytes() == expected[names[1]], 'corrupt batch continues valid input')
        unchanged_archives(bad, dict(archives, **{archive_names[0]: bytes(damaged)}))
        collision = copied_archives(fixtures / 'alias-existing-isolation', archives)
        (collision / names[0]).write_bytes(sentinel)
        error = run('uncix-existing-continues', alias, [*controls, '--', *archive_names], collision, False)
        require(b'1 of 2 input files failed' in error and names[0].encode() in error, 'existing per-file aggregate diagnostic')
        require((collision / names[0]).read_bytes() == sentinel and (collision / names[1]).read_bytes() == expected[names[1]], 'existing destination kept and next restored')
        unchanged_archives(collision, archives)
        missing = copied_archives(fixtures / 'alias-missing-isolation', {archive_names[1]: archives[archive_names[1]]})
        error = run('uncix-missing-continues', alias, [*controls, '--', 'absent.cix', archive_names[1]], missing, False)
        require(b'1 of 2 input files failed' in error and b'absent.cix' in error, 'missing per-file aggregate diagnostic')
        require((missing / names[1]).read_bytes() == expected[names[1]], 'missing batch continues valid input')
        unchanged_archives(missing, {archive_names[1]: archives[archive_names[1]]})
        ambiguous = copied_archives(fixtures / 'alias-ambiguous-output', archives)
        run('uncix-multifile-output-refusal', alias, [*controls, '-o', 'ambiguous', '--', *archive_names], ambiguous, False)
        require(not (ambiguous / 'ambiguous').exists() and all(not (ambiguous / name).exists() for name in names), 'ambiguous multi-output refuses before destination writes')
        unchanged_archives(ambiguous, archives)
        for path in terminal.glob('loader.*'):
            entries = {}
            for match in re.finditer(r'calling init:\s+(/[^\n]+)', path.read_text(errors='replace')):
                provider = pathlib.Path(match.group(1).strip()).resolve()
                require(str(provider) in pins and digest(provider) == pins[str(provider)], 'actual initializer pin ' + str(provider))
                entries[str(provider)] = pins[str(provider)]
            groups.append({'path': str(path), 'sha256': digest(path), 'providers': entries})
        for record in commands:
            require(any(path.name == 'loader.' + str(record['pid']) for path in terminal.glob('loader.*')), 'actual child loader record ' + record['label'])
        for path, sha in pins.items(): require(digest(path) == sha, 'final input pin ' + path)
        status = 'NEW_UNCIX_MULTI_FILE_FUNCTIONAL_PASS_CUSTODY_REVIEW_PENDING'
    except BaseException:
        failure = traceback.format_exc()
        (terminal / 'failure.txt').write_text(failure)
    finally:
        (terminal / 'actual-maps.json').write_text(json.dumps(maps, indent=2) + '\n')
        (terminal / 'initialized-loader-pins.json').write_text(json.dumps(groups, indent=2) + '\n')
        (terminal / 'checks.json').write_text(json.dumps(checks, indent=2) + '\n')
        (root / 'pins/final-pins.json').write_text(json.dumps(pins, indent=2) + '\n')
        try: account()
        except BaseException: status = 'FAIL'; failure = (failure or '') + '\nFINAL_ACCOUNT ' + traceback.format_exc()
        gross, partitions = account(False)
        result = {'status': status, 'failure': failure, 'start': clock['start'], 'stop': time.monotonic(),
                  'effects_deadline': clock['execution_end'], 'whole_deadline': clock['whole_deadline'],
                  'commands': commands, 'checks_count': len(checks), 'actual_map_pids': list(maps),
                  'initialized_groups': len(groups), 'gross_highwater': gross, 'history': history,
                  'partitions': partitions, 'sampled_memory_peak': peak,
                  'controls': {'cpu': sorted(os.sched_getaffinity(0)), 'memory': (cg / 'memory.max').read_text().strip(),
                               'swap_max': (cg / 'memory.swap.max').read_text().strip(), 'swap_current': (cg / 'memory.swap.current').read_text().strip(), 'cgroup': str(cg)},
                  'limitations': ['One unchanged selected Linux CLI', 'Fresh multi-file paths only; old single-input campaign not replayed',
                                  'Map snapshots may omit fast process mappings; initialized loader logs retained per child',
                                  'No cixcat journey, native core fix, performance, relocation or full CIX11 acceptance'], 'activation': False}
        (terminal / 'STOP.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps({k:v for k,v in result.items() if k not in ['commands','history']}))
    return 0 if failure is None and status.startswith('NEW_UNCIX') else 1

if __name__ == '__main__':
    raise SystemExit(main())
