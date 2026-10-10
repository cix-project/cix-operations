#!/usr/bin/python3
"""Actual integrated --report JSON selection-schema assertion in shared scope."""
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from cix_runtime import cli

binary, archive, expected, root = map(Path,sys.argv[1:])
root.mkdir(exist_ok=False)
report = root/"selection.json"
actual_run = subprocess.run
calls=[]
def capture(command):
    result=actual_run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,check=False,cwd=root)
    (root/"stdout.bin").write_bytes(result.stdout)
    (root/"stderr.txt").write_bytes(result.stderr)
    calls.append(result)
    return result.returncode
with patch.object(cli,"_requires_native",return_value=True),patch("cix_runtime.backends._native_binary",return_value=binary),patch.object(cli.subprocess,"call",side_effect=capture):
    code=cli.main(["-d",str(archive),"-o","-","--memory","256MiB","--max-output",str(expected.stat().st_size),"--report",str(report)])
if code or len(calls)!=1 or calls[0].stdout!=expected.read_bytes():raise RuntimeError("actual integrated report-route restore failed")
data=json.loads(report.read_text())
if data.get("schema")!="cix-runtime-selection-v1" or data.get("status")!="native-streaming-delegation" or data.get("command_profile")!="default" or data.get("specialist_coverage")!="not evaluated on delegated streaming input" or not isinstance(data.get("reason"),str) or not data["reason"]:raise RuntimeError("delegation selection report schema/fields mismatch")
(root/"result.json").write_text(json.dumps({"status":"PASS","report":data,"scope":"Actual small selected native branch. Report is a delegation selection record written before execution, not a decoder completion report or >144MiB routing-threshold acceptance."},indent=2)+"\n")
print("PASS actual integrated report JSON delegation schema")
