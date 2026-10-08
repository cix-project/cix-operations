"""Inactive successor for existing native hooks; uses normal Git state only."""
import argparse
import re
import subprocess
from pathlib import Path

PRIVATE_REMOTE = "https://github.com/maldous/colour-index-compression.git"
WORKSPACE_ROOT = Path("/home/user/src/cix-approved-migration/disposable-issues")


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def run(*args):
    subprocess.run(["git", *args], check=True)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["init", "verify"])
    parser.add_argument("source_mirror")
    parser.add_argument("--branch", help="Owner-supplied native issue branch; otherwise cix/CIX-ID")
    args = parser.parse_args()
    cwd = Path.cwd()
    require(re.fullmatch(r"CIX-[0-9]+", cwd.name), "unexpected issue root")
    require(cwd.resolve().parent == WORKSPACE_ROOT.resolve() and not cwd.is_symlink(), "unexpected workspace boundary")
    repo = cwd / "repo"
    if args.mode == "verify":
        # Do not inspect or refresh the source mirror on resume: preserve its base,
        # branch, staged changes, dirty files and untracked work without mutation.
        require(repo.is_dir() and not repo.is_symlink(), "missing retained checkout")
        require(git("-C", str(repo), "rev-parse", "--is-bare-repository") == "false", "retained checkout must not be bare")
        require(Path(git("-C", str(repo), "rev-parse", "--show-toplevel")).resolve() == repo.resolve(), "retained repo must be its own checkout; ancestor repository refused")
        require(git("-C", str(repo), "remote", "get-url", "origin") == PRIVATE_REMOTE, "publication remote needs owner reconciliation; no automatic repair")
        print("workspace resume preserved")
        return

    require(not list(cwd.iterdir()), "refuse overwrite of preserved workspace")
    mirror = Path(args.source_mirror)
    require(mirror.is_absolute() and mirror.is_dir() and not mirror.is_symlink(), "invalid local mirror")
    require(git("-C", str(mirror), "remote", "get-url", "origin") == PRIVATE_REMOTE, "mirror must belong to the private canonical repository")
    # The serialized integration owner refreshes this ordinary remote ref only
    # after actual main acceptance. Read it once; all initialization uses this SHA.
    base = git("-C", str(mirror), "rev-parse", "refs/remotes/origin/main^{commit}")
    tree = git("-C", str(mirror), "rev-parse", base + "^{tree}")
    branch = args.branch or "cix/" + cwd.name.lower()
    run("check-ref-format", "--branch", branch)
    run("clone", "--no-hardlinks", "--no-checkout", "--", str(mirror), str(repo))
    run("-C", str(repo), "sparse-checkout", "init", "--no-cone")
    run("-C", str(repo), "sparse-checkout", "set", "--no-cone", "--", "/*", "!/docs/")
    run("-C", str(repo), "checkout", "-b", branch, base)
    require(git("-C", str(repo), "rev-parse", "HEAD^{tree}") == tree, "unexpected initialized tree")
    run("-C", str(repo), "remote", "set-url", "origin", PRIVATE_REMOTE)
    run("-C", str(repo), "config", "cix.acceptedMain", base)
    run("-C", str(repo), "config", "cix.acceptedTree", tree)
    print("workspace initialized base=" + base + " tree=" + tree + " branch=" + branch)


if __name__ == "__main__":
    main()
