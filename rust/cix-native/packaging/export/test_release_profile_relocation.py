#!/usr/bin/env python3
"""Focused release-profile relocation contracts; AUTHORED_UNRUN in CIX350."""
from __future__ import annotations

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("export_source", HERE / "export_source.py")
assert SPEC is not None and SPEC.loader is not None
EXPORT_SOURCE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXPORT_SOURCE)

PROFILE = b'[profile.release-lto]\ninherits = "release"\nlto = true\ncodegen-units = 1\n'
CURRENT_MANIFEST = "[package]\nname = \"cix-native\"\nversion = \"0.1.0\"\nedition = \"2021\"\nrust-version = \"1.98\"\ndescription = \"CIX lossless command-line compressor\"\nreadme = \"README.md\"\nlicense = \"MIT\"\nautobins = false\n# Research microbenchmarks are preserved outside the shipping target set.\n# They have independent harness dependencies and are not product build targets.\nautobenches = false\nautoexamples = false\nkeywords = [\"compression\", \"lossless\", \"archive\", \"cli\"]\ncategories = [\"command-line-utilities\", \"compression\"]\n\n[features]\ndefault = []\n# The process-free SDK and ordinary CLI do not link the service runtime.\nserver = [\"dep:axum\", \"dep:tokio\", \"dep:tokio-util\", \"dep:serde\", \"dep:serde_json\", \"dep:schemars\", \"dep:sqlx\", \"dep:toml\", \"dep:uuid\", \"dep:rmcp\", \"dep:base64\", \"dep:tower\", \"dep:futures-util\", \"dep:argon2\", \"dep:zeroize\"]\n\n[lib]\ncrate-type = [\"cdylib\", \"staticlib\", \"rlib\"]\n\n[[bin]]\nname = \"cix\"\npath = \"src/main.rs\"\n\n[[bin]]\nname = \"uncix\"\npath = \"src/uncix.rs\"\n\n[[bin]]\nname = \"cixcat\"\npath = \"src/cixcat.rs\"\n\n[[example]]\nname = \"native_buffer\"\npath = \"examples/native_buffer.rs\"\n\n[dependencies]\ncix-codec-primitives = { version = \"=0.1.0\", path = \"../cix-codec-primitives\" }\nsha2 = \"0.10\"\ncrc32fast = \"1\"\nflate2 = { version = \"1\", default-features = false, features = [\"zlib\"] }\nlibc = \"0.2\"\nctrlc = { version = \"3\", features = [\"termination\"] }\nnum-bigint = \"0.4\"\nnum-traits = \"0.2\"\naxum = { version = \"=0.8.9\", optional = true, features = [\"http2\", \"ws\"] }\ntokio = { version = \"1\", optional = true, features = [\"rt-multi-thread\", \"macros\", \"net\", \"fs\", \"io-util\", \"io-std\", \"process\", \"signal\", \"sync\", \"time\"] }\ntokio-util = { version = \"0.7\", optional = true, features = [\"rt\", \"io\"] }\nserde = { version = \"1\", optional = true, features = [\"derive\"] }\nserde_json = { version = \"1\", optional = true }\nschemars = { version = \"=1.2.2\", optional = true }\nsqlx = { version = \"=0.9.0\", optional = true, default-features = false, features = [\"runtime-tokio\", \"tls-rustls-ring-native-roots\", \"sqlite\", \"postgres\", \"any\"] }\ntoml = { version = \"0.9\", optional = true }\nuuid = { version = \"1\", optional = true, features = [\"v4\"] }\nrmcp = { version = \"=3.5.0\", optional = true, default-features = false, features = [\"server\", \"transport-io\", \"transport-streamable-http-server\"] }\nbase64 = { version = \"0.22\", optional = true }\ntower = { version = \"0.5\", optional = true, features = [\"util\", \"limit\"] }\nfutures-util = { version = \"0.3\", optional = true }\nargon2 = { version = \"0.5\", optional = true }\nzeroize = { version = \"1\", optional = true }\n\n[build-dependencies]\ncc = \"1\"\n\n[profile.release-lto]\ninherits = \"release\"\nlto = true\ncodegen-units = 1\n\n[[example]]\nname = \"incremental_stdio\"\npath = \"examples/incremental_stdio.rs\"\n".encode("utf-8")
CURRENT_SHA256 = "5911530cf1789eca872b328a051026c35ac04200bf5e935b1419b667ea846f23"
ROOT_SHA256 = "e5922448faa73bd3d7a09a470ec1837bc620bff4545f1a60b984e681f67f4850"
TRAILING_EXAMPLE = b'\n[[example]]\nname = "incremental_stdio"\npath = "examples/incremental_stdio.rs"\n'


class ReleaseProfileRelocationTest(unittest.TestCase):
    def relocate(self, original: bytes, expected: bytes) -> None:
        self.assertLess(len(original), 16384)
        with tempfile.TemporaryDirectory() as temporary:
            manifest = Path(temporary) / "Cargo.toml"
            manifest.write_bytes(original)
            EXPORT_SOURCE.relocate_member_release_profile(manifest)
            self.assertEqual(manifest.read_bytes(), expected)

    def refuse(self, original: bytes) -> None:
        self.assertLess(len(original), 16384)
        with tempfile.TemporaryDirectory() as temporary:
            manifest = Path(temporary) / "Cargo.toml"
            manifest.write_bytes(original)
            # Observe pre-write refusal, rather than just equal final contents.
            with mock.patch.object(Path, "write_bytes",
                                   side_effect=AssertionError("unexpected manifest write")):
                with self.assertRaisesRegex(ValueError, "export contract"):
                    EXPORT_SOURCE.relocate_member_release_profile(manifest)
            self.assertEqual(manifest.read_bytes(), original)

    def test_selected_current_manifest_retains_trailing_example(self) -> None:
        self.assertEqual(hashlib.sha256(CURRENT_MANIFEST).hexdigest(), CURRENT_SHA256)
        self.assertTrue(CURRENT_MANIFEST.endswith(TRAILING_EXAMPLE))
        before = CURRENT_MANIFEST.split(PROFILE)[0]
        self.assertEqual(CURRENT_MANIFEST.count(PROFILE), 1)
        self.relocate(CURRENT_MANIFEST, before + TRAILING_EXAMPLE)

    def test_accepted_eof_layout(self) -> None:
        before = CURRENT_MANIFEST.split(PROFILE)[0]
        self.relocate(before + PROFILE, before)

    def test_first_middle_last_and_unrelated_bytes(self) -> None:
        before = b'# opaque comment\r\n[package]\r\nname = "sample"\r\n\n'
        after = b'\n# keep this byte sequence\n[[example]]\nname = "other"\npath = "other.rs"\n'
        for prefix, suffix in ((b"", after), (before, after), (before, b"")):
            with self.subTest(prefix=bool(prefix), suffix=bool(suffix)):
                self.relocate(prefix + PROFILE + suffix, prefix + suffix)

    def test_profile_text_inside_unrelated_strings_is_preserved(self) -> None:
        decoy = b'[package]\nnotes = """\n' + PROFILE + b'"""\n\n'
        tail = b'\n[dependencies]\nnote = "[profile.release-lto]"\n'
        self.relocate(decoy + PROFILE + tail, decoy + tail)
        literal = b"[package]\nnotes = '''\n" + PROFILE + b"'''\n\n"
        self.relocate(literal + PROFILE + tail, literal + tail)

    def test_other_profile_names_are_preserved(self) -> None:
        after = b'\n[profile.release-lto-other]\ninherits = "dev"\n'
        self.relocate(PROFILE + after, after)

    def test_profile_comment_and_surrounding_comments_are_preserved(self) -> None:
        before = b'# [profile.release-lto]\n[package]\nname = "x"\n\n'
        after = b'# comment still belongs to the manifest\n\n[dependencies]\n'
        self.relocate(before + PROFILE + after, before + after)

    def test_missing_and_duplicate_profile_refuse_before_write(self) -> None:
        self.refuse(b'[package]\nname = "x"\n')
        self.refuse(PROFILE + b"\n" + PROFILE)
        self.refuse(PROFILE + b'\n[profile . "release-lto"]\ninherits = "release"\n')
        self.refuse(PROFILE + b"\n[profile.release-lto.package.example]\nopt-level = 1\n")
        self.refuse(PROFILE + b"\n[profile.release-lto!]\n")

    def test_changed_malformed_and_extra_key_profile_refuse_before_write(self) -> None:
        cases = (
            PROFILE.replace(b'lto = true', b'lto = false'),
            PROFILE.replace(b'codegen-units = 1', b'codegen-units = 2'),
            PROFILE.replace(b'inherits = "release"', b'inherits = "dev"'),
            PROFILE.replace(b'codegen-units = 1\n', b''),
            PROFILE.replace(b'[profile.release-lto]', b'[profile.release-lto'),
            PROFILE.replace(b'lto = true', b'lto ='),
            PROFILE + b'opt-level = 3\n',
            PROFILE + b'lto = true\n',
            PROFILE.replace(b"\n", b"\r\n"),
        )
        for original in cases:
            with self.subTest(original=original):
                self.refuse(b'[package]\nname = "x"\n\n' + original +
                            b'\n[[example]]\nname = "tail"\n')

    def test_escaped_guarded_headers_refuse_before_write(self) -> None:
        aliases = (
            br'["\u0070rofile".release-lto]',
            br'["\U00000070rofile".release-lto]',
            br'[profile."release-\u006cto"]',
            br'[profile."release-\U0000006cto"]',
            br'["\u0070rofile"."release-\u006cto".package.example]',
            br'[profile."release-\u006cto".package.example]',
        )
        for header in aliases:
            with self.subTest(header=header):
                guarded = header + b'\ninherits = "release"\nlto = true\ncodegen-units = 1\n'
                # Alias alone is noncanonical; a following alias/descendant
                # must also make the canonical declaration non-unique.
                self.refuse(guarded)
                self.refuse(PROFILE + b"\n" + guarded)
                self.refuse(guarded + b"\n" + PROFILE)

    def test_escaped_unrelated_header_names_are_preserved(self) -> None:
        for header in (
            br'["\u006fther".release-lto]',
            br'[profile."release-\u006cto-other"]',
            br'[profile."release-\U0000006cto-other"]',
        ):
            with self.subTest(header=header):
                tail = b"\n" + header + b'\ninherits = "dev"\n'
                self.relocate(PROFILE + tail, tail)

    def test_multiline_four_and_five_quote_closings_keep_real_header(self) -> None:
        for quote in (b'"', b"'"):
            for run in (4, 5):
                with self.subTest(quote=quote, run=run):
                    # The header-looking bytes belong to an unrelated TOML
                    # string; one/two content quotes precede its closing triple.
                    before = (b'[package]\nnotes = ' + quote * 3 + b"\n" +
                              PROFILE + b"ok" + quote * run + b"\n\n")
                    after = b'\n[[example]]\nname = "tail"\npath = "tail.rs"\n'
                    self.relocate(before + PROFILE + after, before + after)

    def test_generated_root_template_retains_qualified_values(self) -> None:
        path = HERE / "ROOT-Cargo.toml.in"
        original = path.read_bytes()
        self.assertEqual(hashlib.sha256(original).hexdigest(), ROOT_SHA256)
        self.assertEqual(original.count(PROFILE), 1)
        self.assertTrue(original.endswith(PROFILE))
        self.relocate(CURRENT_MANIFEST, CURRENT_MANIFEST.split(PROFILE)[0] + TRAILING_EXAMPLE)
        self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
