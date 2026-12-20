#!/usr/bin/python3
"""Bounded acceptance of the frozen installed native runtime; no writes."""
import hashlib, json, pathlib, subprocess, sys, urllib.request
def digest(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()
cfg_path = pathlib.Path(sys.argv[1])
cfg = json.loads(cfg_path.read_text())
assert cfg["boot_id"] == pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()
assert digest(cfg["runtime_path"]) == cfg["runtime_sha256"]
assert digest(__file__) == cfg["verifier_sha256"]
for member in cfg["source_inventory"]:
    path = pathlib.Path(member["path"])
    assert path.stat().st_size == member["bytes"] and digest(path) == member["sha256"], str(path)
pid = subprocess.check_output(["/usr/bin/systemctl", "show", "cix-symphony-primary.service", "--property=MainPID", "--value"], text=True).strip()
assert pid.isdigit() and int(pid) > 0
argv = pathlib.Path("/proc/" + pid + "/cmdline").read_bytes().split(b"\0")
assert cfg["runtime_path"].encode() in argv
status = pathlib.Path("/proc/" + pid + "/status").read_text()
assert "Uid:\t1000\t1000\t1000\t1000" in status
with urllib.request.urlopen("http://127.0.0.1:8791/api/v1/state", timeout=5) as response:
    state = json.load(response)
assert isinstance(state, dict)
print("ACTUAL_FROZEN_NATIVE_REVIEW_PASS " + cfg["plan_template"]["candidate"]["head_sha"])
