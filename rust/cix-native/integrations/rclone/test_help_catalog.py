# SPDX-License-Identifier: MIT
"""Focused parser-only help tests; no production admission or transfer."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest import mock
import uuid

import help_catalog
import transfer

_FIXED_UUID = uuid.UUID("00112233-4455-6677-8899-aabbccddeeff")
_OPERATIONS = ("pack", "upload", "download", "restore", "inspect")
_ENGLISH = {
    "rclone.help.description": "Authored, runtime-UNTESTED local staged-archive companion. No implicit admission.",
    "rclone.help.admission": "canonical explicit qualified runtime admission; not supplied by source",
}


def _legacy_parser():
    parser = transfer.Parser(description=transfer.__doc__)
    parser.add_argument("--admission", required=True, type=Path,
                        help="canonical explicit qualified runtime admission; not supplied by source")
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

def _capture(call):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            result = call()
        except SystemExit as exc:
            result = exc.code
    return result, stdout.getvalue().encode("utf-8"), stderr.getvalue().encode("utf-8")


def _legacy_parse_only(argv):
    """Frozen original parser/error envelope; successful dispatch is forbidden."""
    parser = _legacy_parser()
    operation_id = transfer.uuid.uuid4().hex
    try:
        parser.parse_args(argv)
    except transfer.Failure as exc:
        print(str(exc), file=sys.stderr)
        outcome = {
            "operation_id": operation_id, "operation": None, "status": "FAILED",
            "bundle_id": None, "commit_reached": False, "child_exit": None,
            "error_code": exc.code, "retained_paths": [],
        }
        print(json.dumps(outcome, sort_keys=True, ensure_ascii=True, allow_nan=False))
        return exc.code
    raise AssertionError("test baseline must not dispatch")


class HelpCatalogTests(unittest.TestCase):
    def test_complete_default_english_help(self):
        with mock.patch.object(sys, "argv", ["cix-rclone"]), \
             mock.patch.object(transfer.Packet, "load", side_effect=AssertionError("admission read")), \
             mock.patch.object(transfer, "Engine", side_effect=AssertionError("dispatch")):
            for argv in (["--help"], *([name, "--help"] for name in _OPERATIONS)):
                with self.subTest(argv=argv):
                    baseline = _capture(lambda: _legacy_parser().parse_args(argv))
                    actual = _capture(lambda: transfer.build_parser().parse_args(argv))
                    self.assertEqual(actual, baseline)
                    self.assertEqual(actual[0], 0)
                    self.assertEqual(actual[2], b"")

    def test_definitions_fallback_and_unicode(self):
        self.assertEqual(set(help_catalog.DEFINITIONS), set(_ENGLISH))
        for message_id, english in _ENGLISH.items():
            with self.subTest(message_id=message_id):
                definition = help_catalog.DEFINITIONS[message_id]
                self.assertEqual(definition.english, english)
                self.assertEqual(definition.parameters, ())
                self.assertIsInstance(definition.context, str)
                self.assertTrue(definition.context)
                self.assertEqual(help_catalog.render(message_id), english)
                for invalid in (None, "", " \t\n", 1, True, b"bytes", "\ud800"):
                    self.assertEqual(help_catalog.render(message_id, catalog={message_id: invalid}), english)
                self.assertEqual(help_catalog.render(message_id, catalog={}), english)
                translated = "Cafe\u0301 \U0001f9ed \u05e9\u05dc\u05d5\u05dd"
                self.assertEqual(help_catalog.render(message_id, catalog={message_id: translated}), translated)
                with mock.patch.object(sys, "argv", ["cix-rclone"]):
                    displayed = _capture(lambda: transfer.build_parser(catalog={key: translated for key in _ENGLISH}).parse_args(["--help"]))
                self.assertEqual(displayed[0], 0)
                self.assertEqual(displayed[2], b"")
                self.assertEqual(displayed[1].count(translated.encode("utf-8")), 2)
        with self.assertRaises(KeyError):
            help_catalog.render("rclone.help.unknown", catalog={})
        with self.assertRaises(TypeError):
            help_catalog.DEFINITIONS["rclone.help.extra"] = None
        with self.assertRaises(AttributeError):
            help_catalog.DEFINITIONS["rclone.help.description"].english = "changed"

    def test_literal_percent_and_braces(self):
        literal = "0% %(prog)s {operation}"
        catalog = {message_id: literal for message_id in _ENGLISH}
        self.assertEqual(help_catalog.render("rclone.help.description", catalog=catalog), literal)
        self.assertEqual(help_catalog.argparse_description("rclone.help.description", catalog=catalog),
                         "0%% %%(prog)s {operation}")
        self.assertEqual(help_catalog.argparse_help("rclone.help.admission", catalog=catalog),
                         "0%% %%(prog)s {operation}")
        self.assertEqual(help_catalog.argparse_description("rclone.help.description",
                                                          catalog={"rclone.help.description": "0% {operation}"}),
                         "0% {operation}")
        with mock.patch.object(sys, "argv", ["cix-rclone"]):
            actual = _capture(lambda: transfer.build_parser(catalog=catalog).parse_args(["--help"]))
        self.assertEqual(actual[0], 0)
        self.assertEqual(actual[2], b"")
        self.assertEqual(actual[1].count(literal.encode("utf-8")), 2)
        self.assertNotIn(b"0%%", actual[1])

    def test_main_help_and_exact_bad_args_envelope(self):
        # Both calls see the same UUID, so machine-envelope correspondence is exact.
        with mock.patch.object(sys, "argv", ["cix-rclone"]), \
             mock.patch.object(transfer.uuid, "uuid4", return_value=_FIXED_UUID) as uuid4, \
             mock.patch.object(transfer.Packet, "load", side_effect=AssertionError("admission read")) as load, \
             mock.patch.object(transfer, "Engine", side_effect=AssertionError("dispatch")) as engine:
            for argv in (["--help"], *([name, "--help"] for name in _OPERATIONS),
                         ["--bad"], ["--admission", "never-read.json", "bogus"]):
                with self.subTest(argv=argv):
                    baseline = _capture(lambda: _legacy_parse_only(argv))
                    actual = _capture(lambda: transfer.main(argv))
                    self.assertEqual(actual, baseline)
                    if "--help" in argv:
                        self.assertEqual(actual[0], 0)
                        self.assertEqual(actual[2], b"")
                    else:
                        self.assertEqual(actual[0], 2)
                        outcome = json.loads(actual[1].decode("utf-8"))
                        self.assertEqual(outcome["operation_id"], _FIXED_UUID.hex)
                        self.assertEqual(outcome["status"], "FAILED")
                        self.assertEqual(outcome["error_code"], 2)
                        self.assertFalse(outcome["commit_reached"])
            self.assertEqual(uuid4.call_count, 16)
            load.assert_not_called()
            engine.assert_not_called()


if __name__ == "__main__":
    unittest.main()
