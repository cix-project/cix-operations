"""STAGED vanilla Gitflow source fetch; preserve resumed custody, no promotion service."""
import argparse
import datetime
import json
import os
import re
import subprocess
from pathlib import Path

PROVENANCE = ".cix-source.json"
EXPECTED_REMOTE = "https://github.com/cix-project/cix-operations"
FETCH_REMOTE = "git@github.com:cix-project/cix-operations.git"


def git(*args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_SSH_COMMAND="ssh -oBatchMode=yes -oStrictHostKeyChecking=yes -oConnectTimeout=5")
    env.pop("SSH_AUTH_SOCK", None)
    env.pop("SSH_AGENT_PID", None)
    try:
        result = subprocess.run(["git", *args], text=True, env=env, timeout=45,
                                capture_output=True, check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Git operation timed out; workspace setup held") from None
    if result.returncode:
        # Git/helper stderr can contain credentials; never forward it into hook logs.
        raise RuntimeError("Git operation failed (exit " + str(result.returncode) + "); workspace setup held")
    return result.stdout.strip()


def prepare(mode, cwd, mirror, remote, kind="feature", released_main=None):
    if kind not in ("feature", "release", "hotfix"):
        raise RuntimeError("explicit vanilla Gitflow task kind required")
    source_ref = "refs/heads/main" if kind == "hotfix" else "refs/heads/develop"
    pr_target = "main" if kind in ("release", "hotfix") else "develop"
    if mode == "init" and kind == "hotfix" and not (isinstance(released_main, str) and re.fullmatch(r"[0-9a-f]{40}", released_main)):
        raise RuntimeError("hotfix requires the selected accepted released-main commit")
    repo = cwd / "repo"
    provenance = cwd / PROVENANCE
    if mode == "verify":
        assert repo.is_dir() and not repo.is_symlink()
        assert git("-C", str(repo), "rev-parse", "--is-bare-repository") == "false"
        assert Path(git("-C", str(repo), "rev-parse", "--show-toplevel")).resolve() == repo.resolve(), "workspace is not an independent checkout"
        origin = git("-C", str(repo), "remote", "get-url", "origin")
        if origin != remote:
            # The ORIGINAL initializer cloned this exact mirror without resetting origin.
            # Only legacy roots can use that known mapping; never alter their remotes.
            assert not provenance.exists() and origin == str(mirror), "retained origin differs; owner reconciliation required"
            assert mirror.is_absolute() and mirror.exists() and not mirror.is_symlink()
            assert git("-C", str(mirror), "rev-parse", "--is-bare-repository") == "false"
            assert Path(git("-C", str(mirror), "rev-parse", "--show-toplevel")).resolve() == mirror.resolve()
            assert git("-C", str(mirror), "remote", "get-url", "origin") == remote
        if not provenance.exists():
            return "legacy workspace preserved; source provenance unrecorded"
        assert not provenance.is_symlink()
        record = json.loads(provenance.read_text())
        assert record["schema"] == 1 and record["issue"] == cwd.name
        assert record["repository"] == remote and record["ref"] in ("refs/heads/main", "refs/heads/develop")
        if remote == EXPECTED_REMOTE:
            assert record["repository_id"] == 1404988562 and record["fetch_remote"] == FETCH_REMOTE
        assert re.fullmatch(r"[0-9a-f]{40}", record["commit"])
        assert re.fullmatch(r"[0-9a-f]{40}", record["tree"])
        assert git("-C", str(repo), "rev-parse", record["commit"] + "^{tree}") == record["tree"]
        # Provenance is the immutable BASE, not the task's current HEAD/branch.
        return "workspace resume preserved"
    assert not list(cwd.iterdir()), "refuse overwrite of preserved workspace"
    assert mirror.is_absolute() and mirror.exists() and not mirror.is_symlink()
    assert git("-C", str(mirror), "remote", "get-url", "origin") == remote
    git("clone", "--no-hardlinks", "--no-checkout", "--", str(mirror), str(repo))
    git("-C", str(repo), "remote", "set-url", "origin", remote)
    # This fetch is the ONLY freshness resolution. Seeded mirror refs never qualify.
    fetch_remote = FETCH_REMOTE if remote == EXPECTED_REMOTE else remote
    git("-C", str(repo), "fetch", "--no-tags", "--no-recurse-submodules", fetch_remote,
        source_ref + ":refs/cix/resolved-source")
    commit = git("-C", str(repo), "rev-parse", "--verify", "refs/cix/resolved-source^{commit}")
    if kind == "hotfix" and commit != released_main:
        raise RuntimeError("main differs from accepted release; hotfix held without fallback")
    tree = git("-C", str(repo), "rev-parse", commit + "^{tree}")
    assert re.fullmatch(r"[0-9a-f]{40}", commit) and re.fullmatch(r"[0-9a-f]{40}", tree)
    resolved_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    git("-C", str(repo), "sparse-checkout", "init", "--no-cone")
    git("-C", str(repo), "sparse-checkout", "set", "--no-cone", "--", "/*", "!/docs/")
    git("-C", str(repo), "checkout", "--detach", commit)
    assert git("-C", str(repo), "rev-parse", "HEAD", "HEAD^{tree}").splitlines() == [commit, tree]
    record = {"schema": 1, "issue": cwd.name, "repository": remote,
              "repository_id": 1404988562 if remote == EXPECTED_REMOTE else None,
              "ref": source_ref, "kind": kind, "pr_target": pr_target, "fetch_remote": fetch_remote, "commit": commit, "tree": tree,
              "resolved_at": resolved_at, "freshness": "successful owned-repository git fetch"}
    with provenance.open("x") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")
    return "workspace initialized at " + commit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["init", "verify"])
    parser.add_argument("source_mirror")
    parser.add_argument("expected_remote")
    parser.add_argument("--fixture-root", help="Explicit private test root; never actual dispatch")
    parser.add_argument("--kind", choices=["feature", "release", "hotfix"], default="feature",
                        help="Owner-selected task kind; normal feature/bugfix work uses develop")
    parser.add_argument("--released-main", help="Exact accepted released-main SHA for explicit hotfix")
    args = parser.parse_args()
    cwd = Path.cwd()
    root = Path("/home/user/.local/share/cix/workspaces")
    if args.fixture_root:
        root = Path(args.fixture_root)
        assert root.resolve() == Path(__file__).resolve().parent / "init-resume-fixture"
    assert re.fullmatch(r"CIX-[0-9]+", cwd.name)
    assert cwd.resolve().parent == root.resolve() and not cwd.is_symlink()
    assert args.expected_remote == EXPECTED_REMOTE
    print(prepare(args.mode, cwd, Path(args.source_mirror), args.expected_remote, args.kind, args.released_main))


if __name__ == "__main__":
    main()
