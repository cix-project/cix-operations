# SPDX-License-Identifier: MIT
"""NEW direct isolated-entry checks; no production admission or transfer."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import uuid

RUNS = []
_LIMIT = 65536

class IsolatedEntryTests(unittest.TestCase):
    def setUp(self):
        if not os.environ.get("CIX_RCLONE_ENTRY_FIXTURES"):
            self.skipTest("requires CIX_RCLONE_ENTRY_FIXTURES")
        if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
            self.skipTest("requires parent Python -I -S -B")
        self.root = Path(os.environ["CIX_RCLONE_ENTRY_FIXTURES"]).resolve()
        self.pins = json.loads((self.root / "evidence" / "source-pins.json").read_text())
        self.assertTrue(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)

    def invoke(self, variant, args, case):
        script = self.root / "cases" / variant / "transfer.py"
        self.assertEqual(hashlib.sha256(script.read_bytes()).hexdigest(), self.pins[str(script)])
        helper = script.with_name("help_catalog.py")
        if variant != "pre-helper":
            self.assertEqual(hashlib.sha256(helper.read_bytes()).hexdigest(), self.pins[str(helper)])
        env = {
            "PATH": "/usr/bin:/bin", "HOME": str(self.root / "home"),
            "TMPDIR": str(self.root / "tmp"), "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8",
            "LD_DEBUG": "libs,files", "LD_DEBUG_OUTPUT": str(self.root / "loader" / case),
        }
        argv = ["/usr/bin/python3.12", "-I", "-S", "-B", str(script), *args]
        with subprocess.Popen(argv, cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                stdout, stderr = child.communicate(timeout=10)
            except BaseException:
                child.kill()
                child.wait()
                raise
            code, pid = child.returncode, child.pid
        self.assertLessEqual(len(stdout), _LIMIT)
        self.assertLessEqual(len(stderr), _LIMIT)
        (self.root / "logs" / (case + ".stdout")).write_bytes(stdout)
        (self.root / "logs" / (case + ".stderr")).write_bytes(stderr)
        RUNS.append({"case": case, "variant": variant, "argv": argv, "pid": pid,
                     "returncode": code, "reaped": True, "stdout_bytes": len(stdout),
                     "stderr_bytes": len(stderr),
                     "stdout_sha256": hashlib.sha256(stdout).hexdigest(),
                     "stderr_sha256": hashlib.sha256(stderr).hexdigest()})
        return code, stdout, stderr

    def test_current_head_isolated_import_failure_is_preserved(self):
        code, stdout, stderr = self.invoke("current-broken", ["--help"], "current-broken-help")
        self.assertEqual(code, 1)
        self.assertEqual(stdout, b"")
        self.assertIn(b"ModuleNotFoundError", stderr)
        self.assertIn(b"help_catalog", stderr)

    def test_corrected_direct_help_matches_pre_helper_english(self):
        baseline = self.invoke("pre-helper", ["--help"], "pre-helper-help")
        actual = self.invoke("corrected", ["--help"], "corrected-help")
        self.assertEqual(baseline[0], 0)
        self.assertEqual(baseline[2], b"")
        self.assertEqual(actual, baseline)

    def test_corrected_direct_bad_args_preserve_machine_envelope(self):
        missing = self.root / "must-not-load.json"
        self.assertFalse(missing.exists())
        args = ["--admission", str(missing), "bogus"]
        baseline = self.invoke("pre-helper", args, "pre-helper-bad-args")
        actual = self.invoke("corrected", args, "corrected-bad-args")
        self.assertEqual(baseline[0], 2)
        self.assertEqual(actual[0], 2)
        self.assertEqual(actual[2], baseline[2])
        bodies = [json.loads(row[1].decode("utf-8")) for row in (baseline, actual)]
        normalized = []
        for row, body in zip((baseline, actual), bodies):
            operation_id = body.pop("operation_id")
            self.assertEqual(len(operation_id), 32)
            parsed = uuid.UUID(hex=operation_id)
            self.assertEqual(parsed.hex, operation_id)
            self.assertEqual(parsed.version, 4)
            self.assertEqual(row[1].count(operation_id.encode("ascii")), 1)
            normalized.append(row[1].replace(operation_id.encode("ascii"), b"0" * 32, 1))
            self.assertEqual(body["status"], "FAILED")
            self.assertEqual(body["error_code"], 2)
            self.assertFalse(body["commit_reached"])
            self.assertIsNone(body["operation"])
            self.assertIsNone(body["bundle_id"])
            self.assertIsNone(body["child_exit"])
            self.assertEqual(body["retained_paths"], [])
        self.assertEqual(bodies[0], bodies[1])
        self.assertEqual(normalized[0], normalized[1])
        self.assertFalse(missing.exists())

if __name__ == "__main__":
    unittest.main()
