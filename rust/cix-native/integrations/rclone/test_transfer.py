"""Synthetic source tests for the CIX139 staged-file transfer interface.

Runtime acceptance: UNRUN. These tests have not been executed.
The synthetic runner does NOT qualify CIX, Rclone, filesystem, sandbox,
provider, or real transfer runtime behavior. Packet controls are mocked only
inside this future unit-test fixture.
"""

from __future__ import annotations

import copy
import contextlib
import io
import json
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest import mock

import transfer as candidate


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class SyntheticRunner:
    """Fake codec and local copy effects; never invokes a subprocess."""

    def __init__(self, fixture: Path, tools: dict[str, Path]):
        self.fixture = fixture.resolve()
        self.tools = tools
        self.calls = []
        self.decode_calls = 0
        self.decoder_fails = False
        self.cancel_after_decode = False
        self.cancelled = False

    def confined(self, path: Path) -> Path:
        path = Path(path)
        try:
            path.resolve().relative_to(self.fixture)
        except ValueError as error:
            raise AssertionError("Synthetic effect escaped the fixture") from error
        return path

    def path_arguments(self, arguments: list[str]) -> list[Path]:
        result = []
        for argument in arguments:
            token = str(argument)
            if token.startswith("--") and "=" in token:
                token = token.split("=", 1)[1]
            path = Path(token)
            if path.is_absolute():
                result.append(self.confined(path))
        return result

    def exclusive_write(self, path: Path, data: bytes) -> None:
        path = self.confined(path)
        with path.open("xb") as output:
            output.write(data)

    def __call__(self, argv: list[str], stdout: Path | None, ctx) -> None:
        del ctx
        argv = [str(argument) for argument in argv]
        self.calls.append((tuple(argv), stdout))
        executable = Path(argv[0])

        if executable == self.tools["cix"]:
            paths = self.path_arguments(argv[1:])
            output = Path(stdout) if stdout is not None else None
            if "-o" in argv:
                output = Path(argv[argv.index("-o") + 1])
            if output is None:
                raise AssertionError("Synthetic encoder needs an output path")
            output = self.confined(output)
            inputs = [path for path in paths if path != output and path.is_file()]
            if len(inputs) != 1:
                raise AssertionError("Synthetic encoder needs one input file")
            self.exclusive_write(output, b"CIXG1" + inputs[0].read_bytes())
            return

        if executable == self.tools["cixcat"]:
            paths = self.path_arguments(argv[1:])
            if stdout is None:
                raise AssertionError("Synthetic decoder needs stdout")
            output = self.confined(Path(stdout))
            inputs = [path for path in paths if path != output and path.is_file()]
            if len(inputs) != 1:
                raise AssertionError("Synthetic decoder needs one archive")
            encoded = inputs[0].read_bytes()
            if not encoded.startswith(b"CIXG1"):
                raise candidate.Failure(4, "Synthetic archive prefix failure")
            plaintext = encoded[5:]
            self.decode_calls += 1
            if self.decoder_fails:
                self.exclusive_write(output, plaintext[: max(1, len(plaintext) // 2)])
                raise candidate.Failure(4, "Synthetic decoder failed after prefix")
            self.exclusive_write(output, plaintext)
            if self.cancel_after_decode:
                self.cancelled = True
            return

        if executable != self.tools["rclone"]:
            raise AssertionError("Unexpected synthetic executable")
        if len(argv) < 4 or argv[1] not in {"copy", "copyto"}:
            raise AssertionError("Synthetic Rclone supports copy and copyto")
        source = self.confined(Path(argv[2]))
        destination = self.confined(Path(argv[3]))
        # Validate absolute option paths, including --config, separately.
        self.path_arguments(argv[4:])

        if source.is_dir():
            if argv[1] != "copy":
                raise AssertionError("copyto requires a file")
            shutil.copytree(source, destination, dirs_exist_ok=True)
        else:
            if argv[1] == "copy":
                destination.mkdir(parents=True, exist_ok=True)
                destination = destination / source.name
            with source.open("rb") as incoming, destination.open("xb") as outgoing:
                shutil.copyfileobj(incoming, outgoing)
            shutil.copystat(source, destination)


class TransferSourceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="cix139-synthetic-")
        self.addCleanup(temporary.cleanup)
        self.fixture = Path(temporary.name)
        self.roots = {
            name: self.fixture / name
            for name in ("source", "stage", "remote", "download", "restore", "work")
        }
        for root in self.roots.values():
            root.mkdir()
        tools_root = self.fixture / "tools"
        tools_root.mkdir()
        self.tools = {
            name: tools_root / name for name in ("cix", "cixcat", "rclone")
        }
        for tool in self.tools.values():
            tool.write_bytes(b"synthetic tool placeholder\n")

        check_patch = mock.patch.object(
            candidate.Packet, "check", autospec=True, return_value=None
        )
        pins_patch = mock.patch.object(
            candidate.Packet, "verify_pins", autospec=True, return_value=None
        )
        self.check = check_patch.start()
        self.addCleanup(check_patch.stop)
        pins_patch.start()
        self.addCleanup(pins_patch.stop)

        now = time.monotonic()
        self.packet = candidate.Packet(
            roots=self.roots,
            tools=self.tools,
            pins={str(path): "0" * 64 for path in self.tools.values()},
            effects_deadline=now + 3600,
            cleanup_deadline=now + 3660,
            cpus=(0,),
            memory_max=64 * 1024 * 1024,
            storage_max=8 * 1024 * 1024,
        )
        self.runner = SyntheticRunner(self.fixture, self.tools)

    def engine(self):
        # Production CLI uses one Engine for one command.
        return candidate.Engine(self.packet, runner=self.runner)

    def source(self, name: str, data: bytes, mtime_ns: int | None = None) -> Path:
        path = self.roots["source"] / name
        path.write_bytes(data)
        if mtime_ns is not None:
            os.utime(path, ns=(mtime_ns, mtime_ns))
        return path

    def download_source(self, source: Path) -> tuple[Path, Path, Path]:
        staged = self.engine().pack(source, self.roots["stage"])
        remote = self.engine().upload(staged, self.roots["remote"])
        downloaded = self.engine().download(remote, self.roots["download"])
        return staged, remote, downloaded

    def roundtrip(self, source: Path) -> Path:
        _, _, downloaded = self.download_source(source)
        return self.engine().restore(downloaded, self.roots["restore"])

    def snapshot(self, root: Path):
        return {
            path.relative_to(root).as_posix(): (
                path.read_bytes(),
                path.stat().st_mtime_ns,
            )
            for path in root.rglob("*")
            if path.is_file()
        }

    def assert_no_restore_publication(self, name: str):
        self.assertFalse((self.roots["restore"] / name).exists())
        self.assertEqual(
            [
                path.name
                for path in self.roots["restore"].iterdir()
                if not path.name.startswith(".cix-restore-")
            ],
            [],
        )

    def assert_retained_restore_bytes(self, expected: bytes):
        retained = [
            path
            for path in self.roots["restore"].glob(".cix-restore-*")
            if path.is_file()
        ]
        self.assertTrue(retained)
        self.assertTrue(any(path.read_bytes() == expected for path in retained))

    def bundle_parts(self, bundle: Path) -> tuple[Path, Path, Path]:
        archive = bundle / "archive.cix"
        self.assertTrue(archive.is_file())
        files = [path for path in bundle.iterdir() if path.is_file()]
        manifests = []
        for path in files:
            if path == archive:
                continue
            try:
                value = candidate.parse_json(path.read_bytes())
            except candidate.Failure:
                continue
            if (
                isinstance(value, dict)
                and value.get("schema") == "cix.rclone.staged-file"
            ):
                manifests.append(path)
        self.assertEqual(len(manifests), 1)
        manifest = manifests[0]
        markers = [path for path in files if path not in {archive, manifest}]
        self.assertEqual(len(markers), 1)
        return archive, manifest, markers[0]

    def assert_main_keyboard_interrupt(
        self, committed: bool, *, interrupt_restore: bool = False
    ):
        boundary = "committed" if committed else "precommit"
        site = "handler" if interrupt_restore else "gate"
        name = (
            f"interrupt-{boundary}-{site}.bin"
            if committed
            else f".cix-restore-interrupt-{site}"
        )
        retained = self.roots["restore"] / name
        retained_bytes = b"synthetic retained interrupt evidence"
        retained.write_bytes(retained_bytes)
        engine_stub = mock.Mock()
        engine_stub.packet = self.packet
        engine_stub.operation_id = "c" * 32
        engine_stub.bundle_id = "a" * 32
        engine_stub.commit_reached = committed
        engine_stub.child_exit = None
        engine_stub.cancelled = False
        engine_stub.retained_paths = [str(retained)]
        engine_stub.inspect.return_value = "VALID_COMMITTED"
        if not interrupt_restore:
            engine_stub.gate.side_effect = KeyboardInterrupt()

        signal_calls = 0

        def signal_stub(_signal, _handler):
            nonlocal signal_calls
            signal_calls += 1
            if interrupt_restore and signal_calls == 3:
                raise KeyboardInterrupt()
            return mock.sentinel.original_signal_handler

        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(
                candidate.Packet, "load", return_value=self.packet
            ) as load_stub,
            mock.patch.object(
                candidate, "Engine", return_value=engine_stub
            ) as factory_stub,
            mock.patch.object(
                candidate.signal, "signal", side_effect=signal_stub
            ) as handlers_stub,
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            exit_code = candidate.main(
                [
                    "--admission",
                    str(self.fixture / "mocked-main-admission.json"),
                    "inspect",
                    "--bundle",
                    str(self.roots["remote"] / ("a" * 32)),
                ]
            )
        expected_code = 7 if committed else 6
        expected_status = "COMMITTED_UNCERTAIN" if committed else "FAILED"
        outcome = json.loads(stdout.getvalue())
        self.assertEqual(exit_code, expected_code)
        self.assertEqual(outcome["error_code"], expected_code)
        self.assertEqual(outcome["status"], expected_status)
        self.assertIs(outcome["commit_reached"], committed)
        self.assertEqual(outcome["retained_paths"], [str(retained)])
        self.assertIs(engine_stub.commit_reached, committed)
        self.assertEqual(engine_stub.retained_paths, [str(retained)])
        self.assertEqual(retained.read_bytes(), retained_bytes)
        self.assertTrue(stderr.getvalue())
        load_stub.assert_called_once()
        factory_stub.assert_called_once_with(self.packet)
        engine_stub.inspect.assert_called_once()
        engine_stub.gate.assert_called_once()
        self.assertGreaterEqual(handlers_stub.call_count, 3)

    def good_manifest(self):
        plaintext = b"payload"
        encoded = b"CIXG1" + plaintext
        return {
            "schema": "cix.rclone.staged-file",
            "version": 1,
            "bundle_id": "a" * 32,
            "codec": "cix",
            "format": "CIXG1",
            "archive": {
                "file": "archive.cix",
                "size": len(encoded),
                "sha256": digest(encoded),
            },
            "original": {
                "name": "sample.bin",
                "size": len(plaintext),
                "sha256": digest(plaintext),
                "mtime_ns": 1_700_000_000_123_456_789,
            },
            "metadata_scope": ["name", "mtime_ns"],
        }

    def test_01_binary_roundtrip(self):
        data = bytes(range(256)) * 129 + b"\x00\xff\r\n"
        restored = self.roundtrip(self.source("binary.bin", data))
        self.assertEqual(restored, self.roots["restore"] / "binary.bin")
        self.assertEqual(restored.read_bytes(), data)

    def test_02_empty_roundtrip(self):
        restored = self.roundtrip(self.source("empty.bin", b""))
        self.assertEqual(restored.read_bytes(), b"")
        self.assertEqual(restored.stat().st_size, 0)

    def test_03_unicode_dash_name_and_mtime(self):
        name = "--δ report 🚀.bin"
        timestamp = 1_700_000_000_123_456_789
        restored = self.roundtrip(self.source(name, b"unicode payload", timestamp))
        self.assertEqual(restored.name, name)
        self.assertEqual(restored.read_bytes(), b"unicode payload")
        self.assertEqual(restored.stat().st_mtime_ns, timestamp)

    def test_04_collisions_preserve_existing_files(self):
        source = self.source("collision.bin", b"intended payload")
        staged = self.engine().pack(source, self.roots["stage"])
        remote = self.engine().upload(staged, self.roots["remote"])
        before = self.snapshot(self.roots["remote"])
        with self.assertRaises(candidate.Failure):
            self.engine().upload(staged, self.roots["remote"])
        self.assertEqual(self.snapshot(self.roots["remote"]), before)

        downloaded = self.engine().download(remote, self.roots["download"])
        before = self.snapshot(self.roots["download"])
        with self.assertRaises(candidate.Failure):
            self.engine().download(remote, self.roots["download"])
        self.assertEqual(self.snapshot(self.roots["download"]), before)

        existing = self.roots["restore"] / source.name
        existing.write_bytes(b"preserve this unrelated file")
        before = self.snapshot(self.roots["restore"])
        with self.assertRaises(candidate.Failure):
            self.engine().restore(downloaded, self.roots["restore"])
        self.assertEqual(self.snapshot(self.roots["restore"]), before)

    def test_05_strict_json_schema_and_unsafe_paths(self):
        value = {"z": "δ", "a": 1}
        encoded = b'{"a":1,"z":"\\u03b4"}\n'
        self.assertEqual(candidate.canonical(value), encoded)
        self.assertEqual(candidate.parse_json(encoded), value)
        malformed = (
            b'{"a":1,"a":2}\n',
            b'{"a":1.0}\n',
            b'{"a":1e0}\n',
            b'{"a":NaN}\n',
            b'{"a":-0}\n',
            b'{"b":2,"a":1}\n',
            b'{"a": 1}\n',
            b'{"a":1}',
            b'{"a":1}\n{}\n',
        )
        for data in malformed:
            with self.subTest(json=data), self.assertRaises(candidate.Failure):
                candidate.parse_json(data)
        with self.assertRaises(candidate.Failure):
            candidate.parse_json(b"{}\n", max_bytes=2)
        with self.assertRaises(candidate.Failure):
            candidate.parse_json(candidate.canonical({"pad": "x" * 16384}))

        valid = self.good_manifest()
        candidate.validate_manifest(valid, valid["bundle_id"])
        mutations = (
            (("schema",), "other"),
            (("version",), True),
            (("version",), 2),
            (("bundle_id",), "A" * 32),
            (("codec",), "other"),
            (("format",), "other"),
            (("archive", "file"), "../archive.cix"),
            (("archive", "size"), True),
            (("archive", "size"), -1),
            (("archive", "size"), 147457),
            (("archive", "sha256"), "A" * 64),
            (("original", "size"), True),
            (("original", "size"), -1),
            (("original", "size"), 65537),
            (("original", "sha256"), "0" * 63),
            (("original", "mtime_ns"), True),
            (("original", "mtime_ns"), -1),
            (("original", "mtime_ns"), 2**63),
            (("metadata_scope",), ["name", "mtime_ns", "mode"]),
        )
        for location, replacement in mutations:
            bad = copy.deepcopy(valid)
            target = bad
            for key in location[:-1]:
                target = target[key]
            target[location[-1]] = replacement
            with self.subTest(field=location), self.assertRaises(candidate.Failure):
                candidate.validate_manifest(bad, valid["bundle_id"])
        unsafe_names = (
            "", ".", "..", "../x", "/x", "a/b", "a\\b",
            "a\nb", "a\x00b", "δ" * 128,
        )
        for name in unsafe_names:
            bad = copy.deepcopy(valid)
            bad["original"]["name"] = name
            with self.subTest(name=name), self.assertRaises(candidate.Failure):
                candidate.validate_manifest(bad, valid["bundle_id"])
        for location in ((), ("archive",), ("original",)):
            bad = copy.deepcopy(valid)
            target = bad if not location else bad[location[0]]
            target["unexpected"] = 1
            with self.subTest(extra=location), self.assertRaises(candidate.Failure):
                candidate.validate_manifest(bad, valid["bundle_id"])
        with self.assertRaises(candidate.Failure):
            candidate.validate_manifest(valid, "b" * 32)

        plain = self.source("fingerprint.bin", b"fingerprint")
        fingerprint = candidate.fingerprint(plain, 65536)
        self.assertEqual(fingerprint.size, 11)
        self.assertEqual(fingerprint.sha256, digest(b"fingerprint"))
        self.assertIsNotNone(fingerprint.identity)
        with self.assertRaises((AttributeError, TypeError)):
            fingerprint.size = 0
        with self.assertRaises(candidate.Failure):
            candidate.fingerprint(plain, 10)
        with self.assertRaises(candidate.Failure):
            candidate.fingerprint(self.roots["source"], 65536)
        symbolic = self.roots["source"] / "symbolic.bin"
        symbolic.symlink_to(plain)
        with self.assertRaises(candidate.Failure):
            candidate.fingerprint(symbolic, 65536)
        hard = self.roots["source"] / "hard.bin"
        os.link(plain, hard)
        for path in (plain, hard):
            with self.subTest(link=path.name), self.assertRaises(candidate.Failure):
                candidate.fingerprint(path, 65536)
        self.assertEqual(
            candidate.fingerprint(hard, 65536, allow_links=True).sha256,
            digest(b"fingerprint"),
        )

        admission = {
            "schema": "cix.rclone.admission",
            "version": 1,
            "execution_authorized": True,
            "roots": {name: str(path) for name, path in self.roots.items()},
            "tools": {name: str(path) for name, path in self.tools.items()},
            "pins": dict(self.packet.pins),
            "effects_deadline_ns": int(self.packet.effects_deadline * 1_000_000_000),
            "cleanup_deadline_ns": int(self.packet.cleanup_deadline * 1_000_000_000),
            "cpus": list(self.packet.cpus),
            "memory_max": self.packet.memory_max,
            "storage_max": self.packet.storage_max,
            "scope": "/synthetic",
            "dependency_receipt": "synthetic-test-only",
        }
        admission_path = self.fixture / "cpu-admission.json"
        admission_path.write_bytes(candidate.canonical(admission))
        loaded = candidate.Packet.load(admission_path)
        self.assertEqual(loaded.cpus, self.packet.cpus)
        for cpus in ([[]], [{}], [0, 0]):
            malformed_admission = copy.deepcopy(admission)
            malformed_admission["cpus"] = cpus
            admission_path.write_bytes(candidate.canonical(malformed_admission))
            with self.subTest(admission_cpus=cpus):
                with self.assertRaises(candidate.Failure) as caught:
                    candidate.Packet.load(admission_path)
                self.assertIn(caught.exception.code, (2, 3))

    def test_06_corruption_and_decoder_prefix_never_publish_output(self):
        plaintext = b"decoder plaintext"
        source = self.source("corrupt.bin", plaintext)
        _, _, downloaded = self.download_source(source)
        archive, manifest, _ = self.bundle_parts(downloaded)
        for path in (archive, manifest):
            saved = path.read_bytes()
            damaged = (
                saved[:-1] + bytes([saved[-1] ^ 1])
                if path == archive
                else saved + b" "
            )
            path.write_bytes(damaged)
            before = self.runner.decode_calls
            with self.subTest(file=path.name), self.assertRaises(candidate.Failure):
                self.engine().restore(downloaded, self.roots["restore"])
            self.assertEqual(self.runner.decode_calls, before)
            self.assert_no_restore_publication(source.name)
            path.write_bytes(saved)

        self.runner.decoder_fails = True
        with self.assertRaises(candidate.Failure) as caught:
            self.engine().restore(downloaded, self.roots["restore"])
        self.assertEqual(caught.exception.code, 4)
        self.assertFalse(caught.exception.commit)
        self.assertEqual(self.runner.decode_calls, 1)
        self.assert_no_restore_publication(source.name)
        self.assert_retained_restore_bytes(plaintext[: len(plaintext) // 2])

    def test_07_cancellation_code_six_before_commit(self):
        plaintext = b"cancelled plaintext"
        source = self.source("cancel.bin", plaintext)
        _, _, downloaded = self.download_source(source)
        self.check.side_effect = candidate.Failure(6, "Synthetic cancellation")
        with self.assertRaises(candidate.Failure) as caught:
            self.engine().restore(downloaded, self.roots["restore"])
        self.assertEqual(caught.exception.code, 6)
        self.assertFalse(caught.exception.commit)
        self.assertEqual(self.runner.decode_calls, 0)
        self.assert_no_restore_publication(source.name)

        def gate(_packet):
            if self.runner.cancelled:
                raise candidate.Failure(6, "Synthetic cancellation after decode")

        self.check.side_effect = gate
        self.runner.cancel_after_decode = True
        with self.assertRaises(candidate.Failure) as caught:
            self.engine().restore(downloaded, self.roots["restore"])
        self.assertEqual(caught.exception.code, 6)
        self.assertFalse(caught.exception.commit)
        self.assertEqual(self.runner.decode_calls, 1)
        self.assert_no_restore_publication(source.name)
        self.assert_retained_restore_bytes(plaintext)

        self.assert_main_keyboard_interrupt(False)

    def test_08_marker_boundary_inspection_and_uncertain_commit(self):
        first = self.source("first.bin", b"first payload")
        staged = self.engine().pack(first, self.roots["stage"])
        remote = self.engine().upload(staged, self.roots["remote"])
        _, _, marker = self.bundle_parts(remote)
        self.assertEqual(self.engine().inspect(remote), "VALID_COMMITTED")
        saved = marker.read_bytes()
        marker.unlink()
        self.assertEqual(self.engine().inspect(remote), "INCOMPLETE")
        marker.write_bytes(saved)
        self.assertEqual(self.engine().inspect(remote), "VALID_COMMITTED")

        precommit_source = self.source("precommit.bin", b"precommit payload")
        staged_precommit = self.engine().pack(
            precommit_source, self.roots["stage"]
        )
        with mock.patch.object(
            candidate.Engine,
            "link_commit",
            autospec=True,
            side_effect=candidate.Failure(6, "Synthetic failure before hard-link"),
        ):
            with self.assertRaises(candidate.Failure) as caught:
                self.engine().upload(staged_precommit, self.roots["remote"])
        self.assertEqual(caught.exception.code, 6)
        self.assertFalse(caught.exception.commit)
        precommit_bundle = self.roots["remote"] / staged_precommit.name
        self.assertFalse((precommit_bundle / marker.name).exists())
        self.assertEqual(self.engine().inspect(precommit_bundle), "INCOMPLETE")

        second = self.source("second.bin", b"distinct second payload")
        staged_second = self.engine().pack(second, self.roots["stage"])
        with mock.patch.object(
            candidate,
            "fsync_dir",
            side_effect=OSError("Synthetic postcommit directory fsync failure"),
        ):
            with self.assertRaises(candidate.Failure) as caught:
                self.engine().upload(staged_second, self.roots["remote"])
        self.assertEqual(caught.exception.code, 7)
        self.assertTrue(caught.exception.commit)
        uncertain_bundle = self.roots["remote"] / staged_second.name
        self.assertTrue((uncertain_bundle / marker.name).is_file())
        # A retained .commit-temp is permitted after the postcommit failure.
        self.assertEqual(
            self.engine().inspect(uncertain_bundle), "VALID_COMMITTED"
        )

        with self.subTest(main_interrupt="postcommit final gate"):
            self.assert_main_keyboard_interrupt(True)
        with self.subTest(main_interrupt="postcommit handler restoration"):
            self.assert_main_keyboard_interrupt(True, interrupt_restore=True)


if __name__ == "__main__":
    unittest.main()
