"""Synthetic regressions for the route report consistency checker.

No historical route report, session identifier, credential, or live probe is used.
These cases cover the existing v1 checks, not a full JSON schema or live health.
"""

import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_report.py"
SPEC = importlib.util.spec_from_file_location("cix_route_report_checker", SCRIPT)
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)
UTC = "2026-01-01T00:00:00Z"


def report():
    stages = {
        name: {"status": "unknown", "evidence": None, "observed_at": UTC}
        for name in VALIDATOR.STAGES
    }
    return {
        "schema_version": 1,
        "observed_at": UTC,
        "scope": "synthetic fixture; no live route",
        "coverage": {"requested": 1, "inspected": 1, "uninspected": []},
        "environment": {"caller_host": "fixture", "tools": [], "ui": "none"},
        "routes": [{
            "target_id": "fixture-target",
            "target_host": "fixture",
            "caller_host": "fixture",
            "path": "message",
            "observed_at": UTC,
            "stages": stages,
            "blocker": "unknown",
            "next_action": "No action: synthetic fixture",
        }],
        "next_action": "No action: synthetic fixture",
    }


class ReportContract(unittest.TestCase):
    def reject(self, value):
        with self.assertRaises((ValueError, KeyError, TypeError)):
            VALIDATOR.validate(value)

    def test_unknown_stages_remain_unknown(self):
        value = report()
        original = copy.deepcopy(value)
        self.assertIs(VALIDATOR.validate(value), value)
        self.assertEqual(value, original)

    def test_admission_does_not_fill_later_stages(self):
        value = report()
        value["routes"][0]["stages"]["admitted"].update(
            status="passed", evidence="fixture-admission"
        )
        VALIDATOR.validate(value)
        for name in ("consumed", "executed", "replied", "acknowledged"):
            self.assertEqual(value["routes"][0]["stages"][name]["status"], "unknown")

    def test_complete_evidenced_path(self):
        value = report()
        for name, stage in value["routes"][0]["stages"].items():
            stage.update(status="passed", evidence="fixture-" + name)
        VALIDATOR.validate(value)

    def test_not_applicable_needs_no_receipt(self):
        value = report()
        for stage in value["routes"][0]["stages"].values():
            stage["status"] = "not_applicable"
        VALIDATOR.validate(value)

    def test_missing_top_level_fields(self):
        for key in report():
            with self.subTest(key=key):
                value = report()
                del value[key]
                self.reject(value)

    def test_unsupported_schema_version(self):
        value = report()
        value["schema_version"] = 2
        self.reject(value)

    def test_top_timestamp_requires_utc(self):
        for timestamp in ("2026-01-01T00:00:00", "2026-01-01T00:00:00+01:00", "invalid"):
            with self.subTest(timestamp=timestamp):
                value = report()
                value["observed_at"] = timestamp
                self.reject(value)

    def test_route_timestamp_requires_utc(self):
        value = report()
        value["routes"][0]["observed_at"] = "2026-01-01T00:00:00"
        self.reject(value)

    def test_stage_timestamp_requires_utc(self):
        value = report()
        value["routes"][0]["stages"]["resolved"]["observed_at"] = "invalid"
        self.reject(value)

    def test_coverage_bounds(self):
        for requested, inspected in ((1, 2), (1, -1), (-1, 0), ("1", 1), (1, 1.5)):
            with self.subTest(requested=requested, inspected=inspected):
                value = report()
                value["coverage"].update(requested=requested, inspected=inspected)
                self.reject(value)

    def test_uninspected_is_list(self):
        value = report()
        value["coverage"]["uninspected"] = "unknown"
        self.reject(value)

    def test_missing_environment_fields(self):
        for key in report()["environment"]:
            with self.subTest(key=key):
                value = report()
                del value["environment"][key]
                self.reject(value)

    def test_missing_route_fields(self):
        for key in report()["routes"][0]:
            with self.subTest(key=key):
                value = report()
                del value["routes"][0][key]
                self.reject(value)

    def test_missing_stage(self):
        value = report()
        del value["routes"][0]["stages"]["consumed"]
        self.reject(value)

    def test_invalid_stage_status(self):
        value = report()
        value["routes"][0]["stages"]["resolved"]["status"] = "probably"
        self.reject(value)

    def test_pass_or_failure_requires_evidence(self):
        for status in ("passed", "failed"):
            with self.subTest(status=status):
                value = report()
                value["routes"][0]["stages"]["resolved"]["status"] = status
                self.reject(value)

    def test_same_operation_failure_blocks_downstream_success(self):
        value = report()
        stages = value["routes"][0]["stages"]
        stages["admitted"].update(status="failed", evidence="fixture-denial")
        stages["replied"].update(status="passed", evidence="unrelated-fixture-reply")
        self.reject(value)

    def test_separate_operations_do_not_share_failure(self):
        value = report()
        second = copy.deepcopy(value["routes"][0])
        value["routes"][0]["stages"]["admitted"].update(
            status="failed", evidence="fixture-direct-failure"
        )
        second["path"] = "callback"
        second["stages"]["replied"].update(status="passed", evidence="fixture-callback")
        value["routes"].append(second)
        value["coverage"].update(requested=2, inspected=2)
        VALIDATOR.validate(value)

    def test_cli_valid_report(self):
        with tempfile.TemporaryDirectory(prefix="cix-route-synthetic-") as directory:
            path = Path(directory) / "report.json"
            path.write_text(json.dumps(report()), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), str(path)],
                capture_output=True, text=True, timeout=5, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "valid route report")

    def test_cli_invalid_json(self):
        with tempfile.TemporaryDirectory(prefix="cix-route-synthetic-") as directory:
            path = Path(directory) / "report.json"
            path.write_text("{", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), str(path)],
                capture_output=True, text=True, timeout=5, check=False,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("invalid route report:", result.stderr)


if __name__ == "__main__":
    unittest.main()
