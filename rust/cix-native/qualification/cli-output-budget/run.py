#!/usr/bin/python3
"""Focused actual-binary tests; invoked only inside selected shared native scope."""
import hashlib
import json
import os
from pathlib import Path
import signal
import struct
import subprocess
import sys
import time


def main():
    if len(sys.argv) != 3:
        raise RuntimeError("pass selected CLI binary and new fixture root")
    binary, root = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    root.mkdir(exist_ok=False)
    native_root = root.parents[1]
    clock = json.loads((native_root/"START.json").read_text())
    cg = Path("/sys/fs/cgroup")/Path("/proc/self/cgroup").read_text().strip().split("::")[1].lstrip("/")
    if sorted(os.sched_getaffinity(0)) != [0] or not 0 < int((cg/"memory.max").read_text()) <= 1979998208 or (cg/"memory.swap.max").read_text().strip() != "0":
        raise RuntimeError("selected hard scope required before actual tests")
    records, checks = [], []
    def require(condition, name):
        if not condition: raise RuntimeError(name)
        checks.append(name)
    def run(args, data=None):
        if time.monotonic() >= clock["effects_stop"]: raise RuntimeError("original effects deadline")
        index = len(records)
        inp, out, err = [root/(str(index)+suffix) for suffix in [".stdin", ".stdout", ".stderr"]]
        inp.write_bytes(data or b"")
        with inp.open("rb") as i, out.open("wb") as o, err.open("wb") as e:
            child = subprocess.Popen([str(binary), *map(str,args)], stdin=i, stdout=o, stderr=e, start_new_session=False)
            try:
                while child.poll() is None:
                    if time.monotonic() >= clock["effects_stop"] or out.stat().st_size > 2<<20 or err.stat().st_size > 256<<10:
                        raise RuntimeError("fixture clock/output cap")
                    time.sleep(.02)
            except BaseException:
                child.kill(); child.wait(); raise
        records.append({"args":list(map(str,args)),"exit":child.returncode,"stdout":out.name,"stderr":err.name})
        return child.returncode, out.read_bytes(), err.read_bytes()
    memory = ["--memory", "64MiB", "--threads", "1"]
    fixtures = [("empty", b""), ("binary", bytes((i*31+(i>>4))&255 for i in range(4097))), ("multiblock", bytes((i*17+(i>>8))&255 for i in range(196613)))]
    result = {"status":"FAIL", "binary":str(binary), "binary_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(), "commands":records,"checks":checks}
    try:
        code, help_text, _ = run(["--help"])
        require(code == 0 and b"--max-output" in help_text, "help advertises decoded byte budget")
        for name, data in fixtures:
            original = root/(name+".input"); original.write_bytes(data)
            generator = binary.parent.parent / "cfixtures"
            generated_path = root/(name+".generated.cix")
            with (root/(name+"-generator.stdout")).open("wb") as out, (root/(name+"-generator.maps")).open("wb") as err:
                generated=subprocess.run([str(generator),str(original),str(generated_path)],stdout=out,stderr=err,timeout=max(.1,clock["effects_stop"]-time.monotonic()))
            require(generated.returncode==0,name+" fresh public CABI stream encoder fixture")
            archive=generated_path.read_bytes()
            result.setdefault("fixture_generators",[]).append({"path":str(generator),"sha256":hashlib.sha256(generator.read_bytes()).hexdigest(),"archive_sha256":hashlib.sha256(archive).hexdigest(),"maps":name+"-generator.maps"})
            packed = root/(name+".cix"); packed.write_bytes(archive)
            for cap in [len(data), len(data)+1]:
                for input_name, stdin in [(packed,None),("-",archive)]:
                    code, restored, _ = run(["-d", "-k", "-c", *memory, "--max-output", str(cap), input_name], stdin)
                    require(code == 0 and restored == data, name+" exact/above cap file/stdin restore")
            code, restored, _ = run(["-d", "-k", "-c", *memory, packed])
            require(code == 0 and restored == data, name+" omitted limit compatibility")
            for mode in ["-t", "-l"]:
                code, _, _ = run([mode,*memory,"--max-output",str(len(data)),packed])
                require(code == 0, name+" test/list exact cap")
            if data:
                for cap in [0,len(data)-1]:
                    code, prefix, _ = run(["-d","-k","-c",*memory,"--max-output",str(cap),packed])
                    require(code != 0 and len(prefix)<=cap, name+" stdout refuses without exceeding cap")
                for mode in ["-t","-l"]:
                    code, _, _ = run([mode,*memory,"--max-output",str(len(data)-1),packed])
                    require(code != 0, name+" test/list insufficient cap")
                destination = root/(name+".restored"); destination.write_bytes(b"KEEP")
                code, _, _ = run(["-d","-k","-f","-o",destination,*memory,"--max-output",str(len(data)-1),packed])
                require(code != 0 and destination.read_bytes()==b"KEEP" and packed.read_bytes()==archive, name+" forced named refusal preserves destination/input")
                require(not list(root.glob("."+destination.name+".cix-tmp-*")),name+" failed atomic temporary removed")
                code, _, _ = run(["-d","-k","-f","-o",destination,*memory,"--max-output",str(len(data)),packed])
                require(code == 0 and destination.read_bytes()==data,name+" exact cap atomic success")
                code, _, _ = run(["-d","-k","-o",destination,*memory,"--max-output",str(len(data)),packed])
                require(code != 0 and destination.read_bytes()==data,name+" no overwrite without force")
        archive = root/"binary.cix"
        sentinel = root/"parse-sentinel"; sentinel.write_bytes(b"KEEP")
        for value in ["bad","1bogus","-1",str(1<<64),str((1<<64)-1)+"GiB"]:
            code, _, _ = run(["-d","-f","-o",sentinel,"--max-output",value,archive])
            require(code != 0 and sentinel.read_bytes()==b"KEEP", "invalid cap refused before output")
        code, _, _ = run(["-d","-f","-o",sentinel,"--max-output"])
        require(code != 0 and sentinel.read_bytes()==b"KEEP", "missing cap refused before output")
        code, _, _ = run(["-c","--max-output","1",root/"binary.input"])
        require(code != 0, "explicit encoding cap refused")
        code, _, _ = run(["-d","-f","-o",sentinel,"--input-format","gzip","--max-output","1",archive])
        require(code != 0 and sentinel.read_bytes()==b"KEEP", "explicit standard-format cap refused before output")
        require(not list(root.glob(".*.cix-tmp-*")),"all owned atomic temporaries absent")
        result["status"] = "PASS"
    except BaseException as error:
        result["failure"] = str(error)
    finally:
        result["stopped"] = time.monotonic()
        (root/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    return 0 if result["status"]=="PASS" else 1

if __name__=="__main__": sys.exit(main())
