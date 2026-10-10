"""Ordinary CIX command for the integrated, explicitly bounded runtime."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import resource
import stat
import subprocess
import sys
import tempfile
import time

from . import __version__, engine


def _bounded_decode(data: bytes, max_output_bytes: int, memory_bytes: int) -> bytes:
    """Contain native-library allocations as well as Python output buffers."""
    previous = resource.getrlimit(resource.RLIMIT_AS)
    baseline = int(Path("/proc/self/statm").read_text().split()[0]) * os.sysconf("SC_PAGE_SIZE")
    limit = baseline + memory_bytes
    if previous[0] != resource.RLIM_INFINITY:
        limit = min(limit, previous[0])
    resource.setrlimit(resource.RLIMIT_AS, (limit, previous[1]))
    try:
        return engine.decode(data, max_output_bytes=max_output_bytes, memory_bytes=memory_bytes)
    except MemoryError as error:
        raise ValueError("decoder exceeded the declared allocation budget") from error
    finally:
        resource.setrlimit(resource.RLIMIT_AS, previous)


def memory(value: str) -> int:
    value = value.strip().upper()
    for suffix, multiplier in (("GIB", 1 << 30), ("MIB", 1 << 20), ("KIB", 1 << 10),
                               ("GB", 10**9), ("MB", 10**6), ("KB", 10**3), ("B", 1)):
        if value.endswith(suffix):
            return int(value[:-len(suffix)]) * multiplier
    return int(value)


def _atomic_write(path: Path, data: bytes, force: bool) -> None:
    path = path.absolute()
    with tempfile.NamedTemporaryFile(prefix="." + path.name + ".", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        if force:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)  # Exclusive commit without an overwrite race.
    finally:
        temporary.unlink(missing_ok=True)


def _native_stream(args: argparse.Namespace, profile: str) -> int:
    from .backends import _native_binary
    command = [str(_native_binary("uncix-native" if args.decompress else "cix-native")),
               "--memory", str(args.memory) + "B"]
    if args.decompress:
        command += ["-d", "--max-output", str(args.max_output) + "B"]
    else:
        command += {"best": ["--best"], "fast": ["--fast"], "default": []}[profile]
        command += ["--threads", str(args.threads)]
    if args.stdout:
        command.append("-c")
    if args.output:
        command += ["-o", str(args.output)]
    if args.force:
        command.append("-f")
    if args.explain:
        command.append("--explain")
    command.append(args.input)
    if args.report:
        engine._save(args.report, {
            "schema": "cix-runtime-selection-v1", "status": "native-streaming-delegation",
            "reason": "non-seekable input or input exceeds bounded whole-input search",
            "specialist_coverage": "not evaluated on delegated streaming input",
            "command_profile": profile,
        })
    return subprocess.call(command)


def _argument_parser(program: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=program, description=
        "Lossless CIX compression with automatic content-derived models. "
        "This integrated candidate is awaiting full qualification.")
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--best", action="store_true", help="complete generic and specialist archive search")
    profile.add_argument("--fast", action="store_true", help="native low-latency profile")
    inspection = parser.add_mutually_exclusive_group()
    inspection.add_argument("-l", "--list", action="store_true", help="list identifier metadata; integrity is not checked")
    inspection.add_argument("-t", "--test", action="store_true", help="run bounded decoder validation without publishing restored bytes")
    parser.add_argument("--json", action="store_true", help="JSON identifier metadata or decoder completion; requires --list or --test")
    parser.add_argument("-d", "--decompress", action="store_true")
    parser.add_argument("-c", "--stdout", action="store_true")
    parser.add_argument("-o", "--output", type=Path, help="output file; '-' means binary stdout for a single ordinary operation")
    parser.add_argument("-f", "--force", action="store_true")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--memory", type=memory, default=engine.DEFAULT_MEMORY)
    parser.add_argument("--max-output", type=memory, default=engine.MAX_INPUT)
    parser.add_argument("--report", type=Path, help="complete candidate coverage and measured search report")
    parser.add_argument("--explain", action="store_true")
    parser.add_argument("--version", action="version", version="CIX " + __version__)
    parser.add_argument("input", nargs="*", default=[])
    return parser


def _validate_arguments(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.stdout and args.output:
        parser.error("choose either standard output or an output file")
    if not 1 <= args.threads <= 4 or args.memory < (64 << 20) or args.max_output < 0:
        parser.error("invalid thread/memory/output bound")


def _profile(args: argparse.Namespace) -> str:
    if args.best:
        return "best"
    if args.fast:
        return "fast"
    return "default"


def _requires_native(args: argparse.Namespace, source: Path | None) -> bool:
    if not args.decompress and (source is None or not source.is_file() or source.stat().st_size > engine.MAX_INPUT):
        return True
    if args.decompress and source is not None and source.stat().st_size > engine.MAX_INPUT + (16 << 20):
        with source.open("rb") as stream:
            return stream.read(5) in {b"CIXG1", b"CIXG2", b"CIXZ1", b"CIXM6", b"CIXM5", b"CIXF1"}
    return False


def _read_input(parser: argparse.ArgumentParser, source: Path | None, *, decompress: bool = True) -> bytes:
    if source is None:
        frame = sys.stdin.buffer.read(engine.MAX_INPUT + (16 << 20) + 1)
        if len(frame) > engine.MAX_INPUT + (16 << 20):
            parser.error("specialist archive input exceeds bounded reader; use a named file for native streaming archives")
        return frame
    return _read_named_input(parser, source, TEST_INPUT_LIMIT if decompress else engine.MAX_INPUT,
                             nofollow=False, context="single")


TEST_INPUT_LIMIT = engine.MAX_INPUT + (16 << 20)


def _read_test_input(parser: argparse.ArgumentParser, source: Path | None) -> bytes:
    """Admit regular named files and cap actual bytes, including file growth."""
    if source is None:
        frame = sys.stdin.buffer.read(TEST_INPUT_LIMIT + 1)
    else:
        fd = os.open(source, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                parser.error("archive testing requires a regular file or standard input")
            if info.st_size > TEST_INPUT_LIMIT:
                parser.error("archive test input exceeds bounded reader")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                frame = stream.read(TEST_INPUT_LIMIT + 1)
        finally:
            os.close(fd)
    if len(frame) > TEST_INPUT_LIMIT:
        parser.error("archive test input exceeds bounded reader")
    return frame


def _destination(parser: argparse.ArgumentParser, args: argparse.Namespace, source: Path | None) -> Path | None:
    destination = args.output
    if not args.stdout and destination is None:
        if source is None:
            args.stdout = True
        elif args.decompress:
            destination = source.with_suffix("") if source.suffix == ".cix" else Path(str(source) + ".out")
        else:
            destination = Path(str(source) + ".cix")
    if destination and source and destination.resolve() == source.resolve():
        parser.error("input and output must be different files")
    if destination and destination.exists() and not args.force:
        parser.error("output exists; use --force to replace it")
    return destination


def _read_named_input(parser: argparse.ArgumentParser, source: Path, limit: int,
                      *, nofollow: bool, context: str) -> bytes:
    """Bound actual bytes from an opened regular file, including file growth."""
    flags = os.O_RDONLY | os.O_NONBLOCK
    if nofollow:
        flags |= os.O_NOFOLLOW
    fd = os.open(source, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            parser.error(f"{context} input must be a regular file")
        if info.st_size > limit:
            parser.error(f"{context} input exceeds bounded reader")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(limit + 1)
    finally:
        os.close(fd)
    if len(data) > limit:
        parser.error(f"{context} input exceeds bounded reader")
    return data


def _read_batch_input(parser: argparse.ArgumentParser, source: Path | None, decompress: bool) -> bytes:
    """Batch files are regular and bounded; never delegate before admission."""
    if source is None:
        parser.error("multiple inputs cannot contain standard input")
    limit = TEST_INPUT_LIMIT if decompress else engine.MAX_INPUT
    return _read_named_input(parser, source, limit, nofollow=True, context="batch")


def _validate_batch_plan(parser: argparse.ArgumentParser, args: argparse.Namespace, inputs: list[str]) -> None:
    if len(inputs) < 2:
        return
    if "-" in inputs:
        parser.error("multiple inputs cannot contain standard input")
    if args.output or args.report or (args.stdout and not (args.list or args.test)):
        parser.error("multiple inputs require separate file outputs; no --output, --report, or binary stdout")
    if args.list or args.test:
        return
    identities = {Path(name).resolve() for name in inputs}
    outputs: set[Path] = set()
    for name in inputs:
        source = Path(name)
        output = source.with_suffix("") if args.decompress and source.suffix == ".cix" else Path(str(source) + (".out" if args.decompress else ".cix"))
        identity = output.resolve()
        if identity in identities:
            parser.error("derived output conflicts with an input path")
        if identity in outputs:
            parser.error("multiple inputs derive the same output path")
        outputs.add(identity)


class _BatchParser:
    def error(self, message: str) -> None:
        raise ValueError(message)


def main(argv: list[str] | None = None) -> int:
    program = os.environ.get("CIX_RUNTIME_PROGRAM", "cix")
    parser = _argument_parser(program)
    args = parser.parse_args(argv)
    args.decompress = args.decompress or program in {"uncix", "cixcat"}
    args.stdout = args.stdout or program == "cixcat"
    _validate_arguments(parser, args)
    if args.json and not (args.list or args.test):
        parser.error("--json requires --list or --test")
    if (args.list or args.test) and (args.output or args.report or args.explain or args.best or args.fast or args.force):
        parser.error("inspection cannot publish outputs or select encoding profiles")
    inputs = args.input or ["-"]
    _validate_batch_plan(parser, args, inputs)
    selected_profile = _profile(args)
    if len(inputs) == 1:
        # Preserve original conflict/inspection/batch refusals before normalization.
        if args.output == Path("-"):
            args.stdout = True
            args.output = None
        args.input = inputs[0]
        return _run_one(parser, args, selected_profile)
    failures = 0
    for name in inputs:
        per_file = argparse.Namespace(**vars(args))
        per_file.input = name
        try:
            code = _run_one(_BatchParser(), per_file, selected_profile, batch=True)
            if code:
                raise RuntimeError(f"operation returned status {code}")
        except (OSError, ValueError, RuntimeError) as error:
            failures += 1
            print(f"cix: {json.dumps(name, ensure_ascii=False)}: {error}", file=sys.stderr)
    if failures:
        print(f"cix: {failures} of {len(inputs)} input files failed", file=sys.stderr)
    return 1 if failures else 0


def _validate_report_paths(parser: argparse.ArgumentParser, args: argparse.Namespace,
                           source: Path | None) -> None:
    """Reject known report/scratch aliases before any report or codec effect."""
    if args.report is None:
        return
    destination = args.output
    if destination is None and not args.stdout and source is not None:
        if args.decompress:
            destination = source.with_suffix("") if source.suffix == ".cix" else Path(str(source) + ".out")
        else:
            destination = Path(str(source) + ".cix")
    protected = [path for path in (source, destination) if path is not None]
    report_paths = (args.report, args.report.with_suffix(args.report.suffix + ".tmp"))
    for report_path in report_paths:
        for protected_path in protected:
            if report_path.resolve() == protected_path.resolve() or (
                report_path.exists() and protected_path.exists()
                and report_path.samefile(protected_path)
            ):
                parser.error("report and report temporary file must be distinct from input and output")


def _run_one(parser: argparse.ArgumentParser, args: argparse.Namespace, selected_profile: str, *, batch: bool = False) -> int:
    source = Path(args.input) if args.input != "-" else None
    if args.json and not (args.list or args.test):
        parser.error("--json requires --list or --test")
    if args.list:
        if args.output or args.report or args.explain or args.best or args.fast or args.force:
            parser.error("metadata listing cannot create archive outputs or select encoding profiles")
        from .metadata import read_metadata
        report = read_metadata(source, sys.stdin.buffer)
        if args.json:
            if batch:
                report = {"input": args.input, **report}
            print(json.dumps(report, sort_keys=True, separators=(",", ":")))
        else:
            print(f"{report['format']} {report['archive_bytes']} bytes; integrity not checked")
        return 0
    if args.test:
        if args.output or args.report or args.explain or args.best or args.fast or args.force:
            parser.error("archive testing cannot publish outputs or select encoding profiles")
        data = _read_test_input(parser, source)
        restored = _bounded_decode(data, max_output_bytes=args.max_output, memory_bytes=args.memory)
        report = {"schema": "cix-decoder-test-v1", "status": "decoder_validation_completed",
                  "archive_bytes": len(data), "output_bytes": len(restored)}
        del restored
        if args.json:
            if batch:
                report = {"input": args.input, **report}
            print(json.dumps(report, sort_keys=True, separators=(",", ":")))
        return 0
    _validate_report_paths(parser, args, source)
    if not batch and _requires_native(args, source):
        return _native_stream(args, selected_profile)
    data = _read_batch_input(parser, source, args.decompress) if batch else _read_input(parser, source, decompress=args.decompress)
    destination = _destination(parser, args, source)
    started = time.perf_counter()
    if args.decompress:
        output = _bounded_decode(data, max_output_bytes=args.max_output, memory_bytes=args.memory)
        report = {"schema": "cix-runtime-decode-v1", "status": "completed",
                  "archive_bytes": len(data), "output_bytes": len(output),
                  "decode_wall_seconds": time.perf_counter()-started}
        if args.report:
            engine._save(args.report, report)
    else:
        output, report = engine.encode(data, profile=selected_profile, memory_bytes=args.memory,
                                       threads=args.threads, progress_path=args.report)
    if args.stdout:
        sys.stdout.buffer.write(output)
        sys.stdout.buffer.flush()
    elif destination:
        _atomic_write(destination, output, args.force)
    if args.explain:
        print(json.dumps(report, sort_keys=True), file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError) as error:
        print(f"cix: {error}", file=sys.stderr)
        raise SystemExit(1)
