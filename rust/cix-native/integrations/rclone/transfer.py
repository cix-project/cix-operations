#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Authored, runtime-UNTESTED local staged-archive companion. No implicit admission."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field

def _load_sibling_help_catalog():
    module_name = "_cix_rclone_help_catalog"
    path = Path(__file__).resolve().with_name("help_catalog.py")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(module_name)
    module = importlib.util.module_from_spec(spec)
    missing = object()
    previous = sys.modules.get(module_name, missing)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if previous is missing:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = previous
        raise
    return module


_help_catalog = _load_sibling_help_catalog()
argparse_description = _help_catalog.argparse_description
argparse_help = _help_catalog.argparse_help

INPUT_MAX = 65536
ARCHIVE_MAX = 147456
JSON_MAX = 16384
STDERR_MAX = 65536
INT_MAX = (1 << 63) - 1
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
HEX32 = re.compile(r"[0-9a-f]{32}\Z")
ROOT_NAMES = {"source", "stage", "remote", "download", "restore", "work"}


class Failure(Exception):
    def __init__(self, code, message, commit=False):
        super().__init__(message)
        self.code, self.commit = code, commit


def canonical(value):
    try:
        return (json.dumps(value, sort_keys=True, ensure_ascii=True,
                           separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    except (ValueError, TypeError, UnicodeError) as exc:
        raise Failure(2, "unencodable JSON") from exc


def parse_json(data, max_bytes=JSON_MAX):
    if not isinstance(data, bytes) or len(data) > max_bytes:
        raise Failure(2, "JSON byte cap")
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise Failure(2, "duplicate JSON key")
            value[key] = item
        return value
    def reject(_):
        raise Failure(2, "JSON floating or nonfinite number")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs,
                           parse_float=reject, parse_constant=reject)
        if canonical(value) != data:
            raise Failure(2, "noncanonical JSON")
        return value
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise Failure(2, "malformed JSON") from exc


def keys(value, expected):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise Failure(2, "unexpected JSON keys")


def integer(value, ceiling=INT_MAX):
    if type(value) is not int or not 0 <= value <= ceiling:
        raise Failure(2, "integer out of bounds")
    return value


def hash_text(value):
    if not isinstance(value, str) or HEX64.fullmatch(value) is None:
        raise Failure(2, "invalid SHA-256")
    return value


def valid_name(value):
    if not isinstance(value, str):
        raise Failure(2, "invalid basename")
    try:
        length = len(value.encode("utf-8"))
    except UnicodeError as exc:
        raise Failure(2, "invalid basename UTF-8") from exc
    if (not 1 <= length <= 255 or value in {".", ".."} or
        any(c in "/\\" or ord(c) < 32 or 127 <= ord(c) < 160 for c in value)):
        raise Failure(2, "unsafe basename")
    return value


def validate_manifest(value, bundle_id):
    keys(value, {"schema", "version", "bundle_id", "codec", "format",
                 "archive", "original", "metadata_scope"})
    if (not isinstance(bundle_id, str) or HEX32.fullmatch(bundle_id) is None or
        value["schema"] != "cix.rclone.staged-file" or
        type(value["version"]) is not int or value["version"] != 1 or
        value["bundle_id"] != bundle_id or value["codec"] != "cix" or
        value["format"] != "CIXG1" or value["metadata_scope"] != ["name", "mtime_ns"]):
        raise Failure(2, "unsupported manifest")
    a, o = value["archive"], value["original"]
    keys(a, {"file", "size", "sha256"})
    keys(o, {"name", "size", "sha256", "mtime_ns"})
    if a["file"] != "archive.cix":
        raise Failure(2, "invalid archive filename")
    integer(a["size"], ARCHIVE_MAX)
    integer(o["size"], INPUT_MAX)
    integer(o["mtime_ns"])
    hash_text(a["sha256"])
    hash_text(o["sha256"])
    valid_name(o["name"])
    return value


def absolute(path):
    try:
        path = Path(path)
    except (TypeError, ValueError) as exc:
        raise Failure(2, "invalid path type") from exc
    if not path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise Failure(2, "absolute normal path required")
    return path


def no_symlinks(path):
    path = absolute(path)
    for part in [*reversed(path.parents), path]:
        try:
            st = part.lstat()
        except FileNotFoundError:
            raise Failure(4, "missing path: " + str(part))
        if stat.S_ISLNK(st.st_mode):
            raise Failure(2, "symlink component")
    return path


def present(path):
    try:
        Path(path).lstat()
        return True
    except FileNotFoundError:
        return False


@dataclass(frozen=True)
class Fingerprint:
    size: int
    sha256: str
    identity: tuple


def fingerprint(path, cap, allow_links=False, checkpoint=None):
    path = no_symlinks(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or
            (not allow_links and before.st_nlink != 1) or before.st_size > cap):
            raise Failure(2, "regular single-link file/size required")
        digest = hashlib.sha256()
        total = 0
        while True:
            if checkpoint is not None:
                checkpoint()
            block = os.read(fd, min(65536, cap + 1 - total))
            if not block:
                break
            total += len(block)
            if total > cap:
                raise Failure(5, "file exceeded byte cap")
            digest.update(block)
        after = os.fstat(fd)
        identity = lambda st: (st.st_dev, st.st_ino, st.st_size,
                               st.st_mtime_ns, st.st_ctime_ns, st.st_nlink)
        if identity(before) != identity(after) or total != before.st_size:
            raise Failure(5, "file changed during read")
        if identity(path.lstat()) != identity(after):
            raise Failure(5, "file path replaced during read")
        return Fingerprint(total, digest.hexdigest(), identity(after))
    finally:
        os.close(fd)


def read_regular(path, cap, allow_links=False):
    before = fingerprint(path, cap, allow_links)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        data = bytearray()
        while len(data) <= cap:
            block = os.read(fd, min(65536, cap + 1 - len(data)))
            if not block:
                break
            data.extend(block)
        if len(data) > cap:
            raise Failure(2, "read byte cap")
    finally:
        os.close(fd)
    after = fingerprint(path, cap, allow_links)
    if before != after or hashlib.sha256(data).hexdigest() != before.sha256:
        raise Failure(5, "file changed between reads")
    return bytes(data), after


def fsync_dir(path):
    fd = os.open(no_symlinks(path), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_new(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                 os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(data)
            stream.flush()
        os.fsync(fd)
    finally:
        os.close(fd)


@dataclass
class Packet:
    roots: dict
    tools: dict
    pins: dict
    effects_deadline: float
    cleanup_deadline: float
    cpus: tuple
    memory_max: int
    storage_max: int
    scope: str = ""
    root_identities: dict = field(default_factory=dict)
    pin_identities: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path):
        data, _ = read_regular(path, 262144)
        value = parse_json(data, 262144)
        keys(value, {"schema", "version", "execution_authorized", "roots", "tools",
                     "pins", "effects_deadline_ns", "cleanup_deadline_ns", "cpus",
                     "memory_max", "storage_max", "scope", "dependency_receipt"})
        if (value["schema"] != "cix.rclone.admission" or type(value["version"]) is not int or
            value["version"] != 1 or value["execution_authorized"] is not True or
            not isinstance(value["dependency_receipt"], str) or not value["dependency_receipt"]):
            raise Failure(3, "explicit qualified admission required")
        keys(value["roots"], ROOT_NAMES)
        keys(value["tools"], {"cix", "cixcat", "rclone"})
        if not isinstance(value["pins"], dict) or not value["pins"]:
            raise Failure(3, "dependency pins required")
        pins = {str(absolute(k)): hash_text(v) for k, v in value["pins"].items()}
        cpus = value["cpus"]
        if not isinstance(cpus, list) or not cpus:
            raise Failure(3, "CPU admission required")
        for cpu in cpus:
            integer(cpu, 4096)
        if len(set(cpus)) != len(cpus):
            raise Failure(3, "CPU admission required")
        effect, cleanup = integer(value["effects_deadline_ns"]), integer(value["cleanup_deadline_ns"])
        if effect >= cleanup:
            raise Failure(3, "finite cleanup allowance required")
        if not isinstance(value["scope"], str) or not value["scope"].startswith("/"):
            raise Failure(3, "scope identity required")
        packet = cls({k: absolute(v) for k, v in value["roots"].items()},
                     {k: absolute(v) for k, v in value["tools"].items()},
                     pins, effect / 1e9, cleanup / 1e9, tuple(cpus),
                     integer(value["memory_max"]), integer(value["storage_max"]), value["scope"])
        packet.check()
        packet.verify_pins()
        return packet

    def check(self):
        if sys.platform != "linux" or sys.version_info < (3, 11):
            raise Failure(3, "Linux/Python >=3.11 required")
        if time.monotonic() >= self.effects_deadline:
            raise Failure(6, "effects deadline")
        if self.cleanup_deadline <= self.effects_deadline or self.memory_max <= 0 or self.storage_max <= 0:
            raise Failure(3, "invalid finite resource admission")
        actual = Path("/proc/self/cgroup").read_text().strip()
        if actual != "0::" + self.scope:
            raise Failure(3, "unexpected primary scope")
        cg = Path("/sys/fs/cgroup") / self.scope.lstrip("/")
        controls = {k: (cg / k).read_text().strip() for k in
                    ("memory.max", "memory.swap.max", "memory.swap.current")}
        if (controls != {"memory.max": str(self.memory_max), "memory.swap.max": "0",
                         "memory.swap.current": "0"} or
            os.sched_getaffinity(0) != set(self.cpus)):
            raise Failure(3, "resource controls do not match admission")
        paths = []
        for name in ROOT_NAMES:
            root = no_symlinks(self.roots[name])
            st = root.stat()
            if (not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or
                stat.S_IMODE(st.st_mode) & 0o077):
                raise Failure(3, "private owned roots required")
            identity = (st.st_dev, st.st_ino, st.st_uid, stat.S_IMODE(st.st_mode))
            if name in self.root_identities and self.root_identities[name] != identity:
                raise Failure(3, "owned root identity changed")
            self.root_identities[name] = identity
            paths.append(root)
        for i, a in enumerate(paths):
            for b in paths[i + 1:]:
                if a == b or a in b.parents or b in a.parents or a.samefile(b):
                    raise Failure(3, "roots must be disjoint")

    def verify_pins(self, full=True):
        try:
            self._verify_pins(full)
        except Failure as exc:
            if exc.code == 6:
                raise
            raise Failure(3, "dependency unavailable or changed: " + str(exc)) from exc
        except OSError as exc:
            raise Failure(3, "dependency I/O failure") from exc

    def _verify_pins(self, full=True):
        for name in ("cix", "rclone"):
            tool = no_symlinks(self.tools[name])
            if str(tool) not in self.pins or not os.access(tool, os.X_OK):
                raise Failure(3, "unbound executable: " + name)
        alias = absolute(self.tools["cixcat"])
        no_symlinks(alias.parent)
        if (not alias.is_symlink() or os.readlink(alias) != self.tools["cix"].name or
            alias.parent != self.tools["cix"].parent or alias.resolve() != self.tools["cix"]):
            raise Failure(3, "cixcat must be a relative alias of pinned cix")
        for path, sha in self.pins.items():
            st = no_symlinks(Path(path)).stat()
            identity = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink)
            if not full and path in self.pin_identities:
                if identity != self.pin_identities[path]:
                    raise Failure(3, "dependency identity changed")
                continue
            def deadline():
                if time.monotonic() >= self.effects_deadline:
                    raise Failure(6, "dependency read deadline")
            fp = fingerprint(Path(path), INT_MAX, checkpoint=deadline)
            if fp.sha256 != sha:
                raise Failure(3, "dependency pin mismatch")
            self.pin_identities[path] = fp.identity


class Engine:
    def __init__(self, packet, runner=None):
        self.packet, self.runner = packet, runner
        self.operation_id = uuid.uuid4().hex
        self.commit_reached = False
        self.child_exit = None
        self.retained_paths = []
        self.work = None
        self.cancelled = False
        self.highwater = {}
        self.bundle_id = None

    def gate(self):
        if self.cancelled:
            raise Failure(6, "cancelled", self.commit_reached)
        self.packet.check()
        self.packet.verify_pins(full=False)
        self.account()

    def account(self):
        # Retain cumulative per-path physical/logical high-water, never refund deletions.
        for root in self.packet.roots.values():
            rst = root.lstat()
            self.highwater[str(root)] = max(self.highwater.get(str(root), 0), rst.st_size, rst.st_blocks * 512)
            for directory, dirs, files in os.walk(root, followlinks=False):
                for name in [*dirs, *files]:
                    path = Path(directory) / name
                    st = path.lstat()
                    if stat.S_ISLNK(st.st_mode) or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
                        raise Failure(2, "unexpected entry in owned roots")
                    key = str(path)
                    self.highwater[key] = max(self.highwater.get(key, 0), st.st_size, st.st_blocks * 512)
        if sum(self.highwater.values()) + 65536 > self.packet.storage_max:
            raise Failure(6, "gross storage cap", self.commit_reached)

    def under(self, path, name, direct=False):
        path = absolute(path)
        root = self.packet.roots[name]
        if path == root or root not in path.parents or (direct and path.parent != root):
            raise Failure(2, "path outside declared root")
        no_symlinks(path.parent)
        return path

    def root(self, path, name):
        if absolute(path) != self.packet.roots[name]:
            raise Failure(2, "unexpected root argument")
        self.gate()
        return path

    def start_work(self):
        self.gate()
        if self.work is None:
            self.work = self.packet.roots["work"] / self.operation_id
            self.work.mkdir(mode=0o700)
            self.retained_paths.append(str(self.work))
            write_new(self.work / "empty-rclone.conf", b"")
            (self.work / "home").mkdir(mode=0o700)
            (self.work / "tmp").mkdir(mode=0o700)
        return self.work

    def reserve(self, root, bundle_id):
        self.gate()
        target = root / bundle_id
        try:
            target.mkdir(mode=0o700)
        except FileExistsError as exc:
            raise Failure(2, "bundle already exists") from exc
        self.retained_paths.append(str(target))
        self.bundle_id = bundle_id
        return target

    def run(self, argv, stdout=None):
        self.gate()
        self.start_work()
        self.packet.verify_pins()
        if self.runner is not None:
            # Dependency injection is used only by authored synthetic test source.
            self.runner(argv, stdout, self)
            self.child_exit = 0
            self.gate()
            return
        self._run_child(argv, stdout)
        self.packet.verify_pins()
        self.gate()

    def _run_child(self, argv, stdout):
        if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
            raise Failure(3, "pidfd lifecycle support required")
        cg = Path("/sys/fs/cgroup") / self.packet.scope.lstrip("/")
        own = os.getpid()
        def members():
            return {int(p) for p in (cg / "cgroup.procs").read_text().split()}
        if members() != {own}:
            raise Failure(3, "runtime scope must be exclusive before child launch")
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.work / "home"),
               "TMPDIR": str(self.work / "tmp"), "LANG": "C", "LC_ALL": "C",
               "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
               "PYTHONDONTWRITEBYTECODE": "1"}
        log = self.work / (uuid.uuid4().hex + ".stderr")
        fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        unexpected_stdout = self.work / (uuid.uuid4().hex + ".stdout") if stdout is None else None
        out, child, tracked = None, None, {}
        def capture(validate=True):
            for pid in members() - {own}:
                if pid in tracked:
                    if validate:
                        try:
                            if os.sched_getaffinity(pid) != set(self.packet.cpus):
                                raise Failure(3, "child CPU affinity differs")
                        except ProcessLookupError:
                            pass
                    continue
                try:
                    handle = os.pidfd_open(pid)
                    if pid not in members():
                        os.close(handle)
                        continue
                    tracked[pid] = handle
                    if validate and os.sched_getaffinity(pid) != set(self.packet.cpus):
                        raise Failure(3, "child CPU affinity differs")
                except ProcessLookupError:
                    continue
        def send(sig):
            for handle in tracked.values():
                try:
                    signal.pidfd_send_signal(handle, sig)
                except ProcessLookupError:
                    pass
        def child_limits():
            # A file cannot exceed the archive cap even between monitor samples.
            import resource
            resource.setrlimit(resource.RLIMIT_FSIZE, (ARCHIVE_MAX, ARCHIVE_MAX))
        try:
            if stdout is not None:
                out = os.open(stdout, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            else:
                out = os.open(unexpected_stdout, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=fd,
                                     env=env, cwd=self.work, start_new_session=True, close_fds=True,
                                     preexec_fn=child_limits)
            while child.poll() is None:
                capture()
                self.gate()
                if log.stat().st_size > STDERR_MAX:
                    raise Failure(6, "child stderr cap")
                if stdout is not None and stdout.stat().st_size > INPUT_MAX:
                    raise Failure(6, "child stdout cap")
                if unexpected_stdout is not None and unexpected_stdout.stat().st_size:
                    raise Failure(4, "unexpected child stdout")
                time.sleep(0.01)
            self.child_exit = child.returncode
            capture()
            if members() - {own}:
                raise Failure(4, "residual child scope members")
            if log.stat().st_size > STDERR_MAX:
                raise Failure(6, "child stderr cap")
            if unexpected_stdout is not None and unexpected_stdout.stat().st_size:
                raise Failure(4, "unexpected child stdout")
            if child.returncode != 0:
                raise Failure(4, "child failed: " + str(child.returncode))
        finally:
            try:
                if child is not None:
                    # Dedicated admitted cgroup makes newly observed members owned.
                    # Repeated pidfd capture catches forked descendants without PID reuse signalling.
                    capture(validate=False)
                    send(signal.SIGTERM)
                    end = min(time.monotonic() + 1, self.packet.cleanup_deadline)
                    while members() - {own} and time.monotonic() < end:
                        capture(validate=False)
                        if child.poll() is not None:
                            self.child_exit = child.returncode
                        time.sleep(0.01)
                    capture(validate=False)
                    send(signal.SIGKILL)
                    try:
                        child.wait(timeout=max(0.001, self.packet.cleanup_deadline - time.monotonic()))
                    except subprocess.TimeoutExpired as exc:
                        raise Failure(4, "child wait uncertain", self.commit_reached) from exc
                    self.child_exit = child.returncode
                    while members() - {own} and time.monotonic() < self.packet.cleanup_deadline:
                        capture(validate=False)
                        send(signal.SIGKILL)
                        time.sleep(0.01)
                    if members() - {own}:
                        raise Failure(4, "owned descendants remain; retain/fence", self.commit_reached)
            finally:
                for handle in tracked.values():
                    os.close(handle)
                os.close(fd)
                if out is not None:
                    os.close(out)

    def validate_bundle(self, bundle, area):
        bundle = self.under(bundle, area, direct=True)
        no_symlinks(bundle)
        if HEX32.fullmatch(bundle.name) is None or not bundle.is_dir():
            raise Failure(2, "invalid bundle directory")
        marker, mfp = read_regular(bundle / "COMMITTED.json", JSON_MAX, allow_links=True)
        commit = parse_json(marker)
        keys(commit, {"schema", "version", "bundle_id", "manifest_sha256"})
        if (commit["schema"] != "cix.rclone.commit" or type(commit["version"]) is not int or
            commit["version"] != 1 or commit["bundle_id"] != bundle.name):
            raise Failure(2, "invalid completion marker")
        hash_text(commit["manifest_sha256"])
        raw, jfp = read_regular(bundle / "manifest.json", JSON_MAX)
        if jfp.sha256 != commit["manifest_sha256"]:
            raise Failure(5, "manifest hash mismatch")
        value = validate_manifest(parse_json(raw), bundle.name)
        afp = fingerprint(bundle / "archive.cix", ARCHIVE_MAX)
        if (afp.size != value["archive"]["size"] or afp.sha256 != value["archive"]["sha256"]):
            raise Failure(5, "archive hash/size mismatch")
        fd = os.open(bundle / "archive.cix", os.O_RDONLY | os.O_NOFOLLOW)
        try:
            signature = os.read(fd, 5)
        finally:
            os.close(fd)
        if signature != b"CIXG1":
            raise Failure(5, "archive signature mismatch")
        return value, (mfp, jfp, afp)

    def same_bundle(self, bundle, area, expected):
        self.gate()
        if self.validate_bundle(bundle, area)[1] != expected:
            raise Failure(5, "bundle changed")

    def link_commit(self, temporary, final, parent):
        self.gate()
        try:
            os.link(temporary, final, follow_symlinks=False)
        except FileExistsError as exc:
            raise Failure(2, "destination exists") from exc
        self.commit_reached = True
        try:
            fsync_dir(parent)
            temporary.unlink()
            fsync_dir(parent)
        except OSError as exc:
            raise Failure(7, "post-commit durability/cleanup uncertain", True) from exc

    def publish_bundle(self, bundle, value):
        self.gate()
        raw, _ = read_regular(bundle / "manifest.json", JSON_MAX)
        if validate_manifest(parse_json(raw), bundle.name) != value:
            raise Failure(5, "publication manifest changed")
        afp = fingerprint(bundle / "archive.cix", ARCHIVE_MAX)
        if afp.size != value["archive"]["size"] or afp.sha256 != value["archive"]["sha256"]:
            raise Failure(5, "publication archive mismatch")
        for path in (bundle / "archive.cix", bundle / "manifest.json"):
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        marker = canonical({"schema": "cix.rclone.commit", "version": 1, "bundle_id": bundle.name,
                            "manifest_sha256": hashlib.sha256(raw).hexdigest()})
        temporary = bundle / (".commit-" + self.operation_id)
        write_new(temporary, marker)
        self.link_commit(temporary, bundle / "COMMITTED.json", bundle)

    def pack(self, input, bundle_root):
        self.root(bundle_root, "stage")
        source = self.under(input, "source")
        valid_name(source.name)
        before = fingerprint(source, INPUT_MAX)
        mtime = integer(source.stat().st_mtime_ns)
        bundle = self.reserve(bundle_root, uuid.uuid4().hex)
        archive = bundle / "archive.cix"
        self.run([str(self.packet.tools["cix"]), "--fast", "--format", "cixg1",
                  "--memory", "256MiB", "--threads", "1", "-k", "-o", str(archive),
                  "--", str(source)])
        if fingerprint(source, INPUT_MAX) != before:
            raise Failure(5, "input changed while encoding")
        afp = fingerprint(archive, ARCHIVE_MAX)
        fd = os.open(archive, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            if os.read(fd, 5) != b"CIXG1":
                raise Failure(5, "encoder produced unexpected format")
        finally:
            os.close(fd)
        value = {"schema": "cix.rclone.staged-file", "version": 1, "bundle_id": bundle.name,
                 "codec": "cix", "format": "CIXG1",
                 "archive": {"file": "archive.cix", "size": afp.size, "sha256": afp.sha256},
                 "original": {"name": source.name, "size": before.size, "sha256": before.sha256,
                              "mtime_ns": mtime}, "metadata_scope": ["name", "mtime_ns"]}
        validate_manifest(value, bundle.name)
        write_new(bundle / "manifest.json", canonical(value))
        if fingerprint(source, INPUT_MAX) != before:
            raise Failure(5, "input changed before publication")
        self.publish_bundle(bundle, value)
        return bundle

    def copy_bundle(self, source, source_area, destination_root, destination_area):
        self.root(destination_root, destination_area)
        value, identity = self.validate_bundle(source, source_area)
        target = self.reserve(destination_root, source.name)
        work = self.start_work()
        for name in ("archive.cix", "manifest.json"):
            self.same_bundle(source, source_area, identity)
            final = target / name
            if present(final):
                raise Failure(2, "transfer destination exists")
            self.run([str(self.packet.tools["rclone"]), "copyto", str(source / name), str(final),
                      "--config", str(work / "empty-rclone.conf"), "--transfers", "1",
                      "--checkers", "1", "--multi-thread-streams", "0", "--retries", "1",
                      "--low-level-retries", "1"])
            cap = ARCHIVE_MAX if name == "archive.cix" else JSON_MAX
            if fingerprint(final, cap).sha256 != fingerprint(source / name, cap).sha256:
                raise Failure(5, "copied file mismatch")
        self.same_bundle(source, source_area, identity)
        self.publish_bundle(target, value)
        return target

    def upload(self, bundle, remote_root):
        return self.copy_bundle(bundle, "stage", remote_root, "remote")

    def download(self, bundle, download_root):
        return self.copy_bundle(bundle, "remote", download_root, "download")

    def restore(self, bundle, restore_root):
        self.root(restore_root, "restore")
        value, identity = self.validate_bundle(bundle, "download")
        self.bundle_id = bundle.name
        destination = restore_root / value["original"]["name"]
        if present(destination):
            raise Failure(2, "restore destination exists")
        # The private restore temporary must share the destination filesystem.
        temporary = restore_root / (".cix-restore-" + self.operation_id)
        self.retained_paths.append(str(temporary))
        self.run([str(self.packet.tools["cixcat"]), "--memory", "64MiB", "--threads", "1",
                  "--max-output", str(value["original"]["size"]), "--", str(bundle / "archive.cix")],
                 temporary)
        fp = fingerprint(temporary, INPUT_MAX)
        o = value["original"]
        if fp.size != o["size"] or fp.sha256 != o["sha256"]:
            raise Failure(5, "restored size/hash mismatch")
        self.same_bundle(bundle, "download", identity)
        os.utime(temporary, ns=(o["mtime_ns"], o["mtime_ns"]), follow_symlinks=False)
        if temporary.stat().st_mtime_ns != o["mtime_ns"]:
            raise Failure(3, "mtime precision unsupported")
        fd = os.open(temporary, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        self.same_bundle(bundle, "download", identity)
        self.link_commit(temporary, destination, restore_root)
        return destination

    def inspect(self, bundle):
        self.gate()
        self.bundle_id = Path(bundle).name if HEX32.fullmatch(Path(bundle).name) else None
        area = next((name for name in ("stage", "remote", "download")
                     if Path(bundle).parent == self.packet.roots[name]), None)
        if area is None:
            raise Failure(2, "inspect path outside declared roots")
        bundle = self.under(bundle, area, direct=True)
        if not present(bundle):
            return "ABSENT"
        no_symlinks(bundle)
        if not present(bundle / "COMMITTED.json"):
            return "INCOMPLETE"
        try:
            self.validate_bundle(bundle, area)
        except (Failure, OSError):
            return "INVALID_COMMITTED"
        return "VALID_COMMITTED"


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Failure(2, message)


def build_parser(*, catalog=None):
    parser = Parser(description=argparse_description("rclone.help.description", catalog=catalog))
    parser.add_argument("--admission", required=True, type=Path,
                        help=argparse_help("rclone.help.admission", catalog=catalog))
    subs = parser.add_subparsers(dest="operation", required=True)
    for name, options in {
        "pack": ("input", "bundle-root", "work-root"),
        "upload": ("bundle", "remote-root", "work-root"),
        "download": ("remote-bundle", "download-root", "work-root"),
        "restore": ("bundle", "restore-root", "work-root"),
        "inspect": ("bundle",),
    }.items():
        child = subs.add_parser(name)
        for option in options:
            child.add_argument("--" + option, type=Path, required=True)
    return parser


def main(argv=None):
    parser = build_parser()
    engine = None
    operation_id = uuid.uuid4().hex
    try:
        args = parser.parse_args(argv)
        packet = Packet.load(args.admission)
        if args.operation != "inspect" and absolute(args.work_root) != packet.roots["work"]:
            raise Failure(2, "work-root differs from admission")
        engine = Engine(packet)
        operation_id = engine.operation_id
        def cancel(_signum, _frame):
            engine.cancelled = True
        old = {sig: signal.signal(sig, cancel) for sig in (signal.SIGINT, signal.SIGTERM)}
        try:
            if args.operation == "pack":
                result = engine.pack(args.input, args.bundle_root)
            elif args.operation == "upload":
                result = engine.upload(args.bundle, args.remote_root)
            elif args.operation == "download":
                result = engine.download(args.remote_bundle, args.download_root)
            elif args.operation == "restore":
                result = engine.restore(args.bundle, args.restore_root)
            else:
                result = engine.inspect(args.bundle)
            engine.gate()
            engine.packet.verify_pins()
        finally:
            for sig, handler in old.items():
                signal.signal(sig, handler)
        code, message = 0, "complete"
    except Failure as exc:
        code, message = exc.code, str(exc)
        if engine and engine.commit_reached:
            code = 7
    except OSError as exc:
        code, message = (7 if engine and engine.commit_reached else 4), str(exc)
    except KeyboardInterrupt:
        code, message = (7 if engine and engine.commit_reached else 6), "cancelled"
    if code:
        print(message, file=sys.stderr)
    outcome = {"operation_id": operation_id, "operation": getattr(locals().get("args"), "operation", None),
               "status": (result if code == 0 and args.operation == "inspect" else "COMPLETE") if code == 0 else ("COMMITTED_UNCERTAIN" if code == 7 else "FAILED"),
               "bundle_id": engine.bundle_id if engine else None, "commit_reached": bool(engine and engine.commit_reached),
               "child_exit": engine.child_exit if engine else None, "error_code": code,
               "retained_paths": engine.retained_paths if engine else []}
    print(json.dumps(outcome, sort_keys=True, ensure_ascii=True, allow_nan=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
