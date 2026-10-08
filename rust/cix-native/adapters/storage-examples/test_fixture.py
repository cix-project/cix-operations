#!/usr/bin/env python3
"""Generated-fixture contract harness; Python is not part of the product."""
import pathlib, shutil, subprocess, sys, tempfile
import hashlib, json
exe = pathlib.Path(sys.argv[1]).resolve()

def symlink_only():
    """Bounded local refusal checks; leave the historical matrix unselected."""
    def checked(*args, error=None):
        p = subprocess.run([exe, *map(str, args)], capture_output=True)
        stderr = p.stderr.decode()
        print(json.dumps({"command": [str(exe), *map(str, args)],
                          "status": p.returncode, "stderr": stderr}), flush=True)
        assert p.returncode == (1 if error else 0), stderr
        if error:
            assert stderr.strip() == "cix-backup: " + error, stderr

    def snapshot(root):
        return {str(p.relative_to(root)): ("link", str(p.readlink()))
                if p.is_symlink() else ("dir",) if p.is_dir()
                else ("file", hashlib.sha256(p.read_bytes()).hexdigest())
                for p in root.rglob("*")}

    with tempfile.TemporaryDirectory(prefix="cix-symlink-") as tmp:
        d = pathlib.Path(tmp)
        data = b"bounded non-symlink positive control\n"
        src, repo, out = d/"input", d/"repo", d/"control-output"
        src.write_bytes(data)
        checked("pack", src, repo, 64)
        checked("restore", repo, out, len(data))
        assert out.read_bytes() == data
        print(json.dumps({"case": "positive-control", "bytes": len(data),
                          "sha256": hashlib.sha256(data).hexdigest()}), flush=True)
        for kind, error in (("input", "input must be a regular non-symlink file"),
                            ("chunk", "extra or unsafe repository object"),
                            ("manifest", "unsafe, missing, or oversized object"),
                            ("output", "existing output")):
            target = d/(kind + "-sentinel")
            # Valid original object bytes distinguish refusal from malformed data.
            original = (repo/"chunk-0000000000000000.cix" if kind == "chunk"
                        else repo/"manifest.cixb1" if kind == "manifest" else src)
            sentinel = original.read_bytes()
            target.write_bytes(sentinel)
            destination = d/(kind + "-publication")
            if kind == "input":
                link = d/"input-link"
                link.symlink_to(target)
                args = ("pack", link, destination, 64)
            elif kind == "output":
                destination.symlink_to(target)
                args = ("restore", repo, destination, len(data))
            else:
                q = d/(kind + "-repo")
                shutil.copytree(repo, q)
                link = q/original.name
                link.unlink()
                link.symlink_to(target)
                args = ("restore", q, destination, len(data))
            before = snapshot(d)
            checked(*args, error=error)
            assert target.read_bytes() == sentinel, kind
            assert snapshot(d) == before, (kind, "mutation or staged publication")
            assert destination.is_symlink() if kind == "output" else not destination.exists()
            print(json.dumps({"case": kind, "sentinel_sha256": hashlib.sha256(sentinel).hexdigest(),
                              "sentinel_unchanged": True, "no_publication_or_staging": True}), flush=True)
    print("storage symlink-only contract passed")

if len(sys.argv) > 2:
    if sys.argv[2:] != ["--symlink-only"]:
        raise SystemExit("usage: test_fixture.py EXECUTABLE [--symlink-only]")
    symlink_only()
    raise SystemExit(0)
def run(*a, ok=True):
    p = subprocess.run([exe, *map(str,a)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert (p.returncode == 0) == ok, p.stderr.decode()
def case(data):
    d=pathlib.Path(tempfile.mkdtemp()); src=d/"in"; repo=d/"repo"; out=d/"out"; src.write_bytes(data)
    run("pack",src,repo,17); run("restore",repo,out,268435456); assert out.read_bytes()==data
    for kind in ("corrupt","truncate","missing","extra","manifest","sidecar","badrows"):
        q=d/(kind+"repo"); shutil.copytree(repo,q)
        if kind=="corrupt": (q/"chunk-0000000000000000.cix").write_bytes(b"x")
        elif kind=="truncate": (q/"chunk-0000000000000000.cix").write_bytes(b"")
        elif kind=="missing": (q/"chunk-0000000000000000.cix").unlink()
        elif kind=="extra": (q/"extra").write_bytes(b"x")
        elif kind=="manifest": (q/"manifest.cixb1").write_bytes(b"changed\n")
        elif kind=="sidecar": (q/"manifest.cixb1.sha256").write_bytes(b"0 " + b"0"*64 + b"\n")
        else:
            m=q/"manifest.cixb1"; text=m.read_text().splitlines(); text[1]="999999 1 17 " + text[1].split()[3]; raw=("\n".join(text)+"\n").encode(); m.write_bytes(raw)
            import hashlib; (q/"manifest.cixb1.sha256").write_text(f"{len(raw)} {hashlib.sha256(raw).hexdigest()}\n")
        run("restore",q,d/(kind+"out"),268435456,ok=False)
    run("restore",repo,d/"wrongcap",max(0,len(data)-1),ok=not data); run("pack",src,repo,17,ok=False); run("restore",repo,out,len(data),ok=False); shutil.rmtree(d)
case(b""); case(bytes(range(256))*3)
print("storage fixture contract passed")
