import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / "ops/symphony/primary/prepare_workspace.py"
spec = importlib.util.spec_from_file_location("workspace_source", MODULE)
source = importlib.util.module_from_spec(spec)
spec.loader.exec_module(source)


def git(*args):
    return subprocess.check_output(["git", *map(str, args)], stderr=subprocess.DEVNULL, text=True).strip()


class SourceSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.remote = self.root / "remote.git"
        self.author = self.root / "author"
        git("init", "--bare", self.remote)
        git("init", "-b", "main", self.author)
        git("-C", self.author, "config", "user.email", "fixture@example.invalid")
        git("-C", self.author, "config", "user.name", "fixture")
        git("-C", self.author, "remote", "add", "origin", self.remote)
        self.main_first = self.advance("released-first", branch="main")
        git("-C", self.author, "checkout", "-b", "develop")
        self.first = self.advance("develop-first")
        self.mirror = self.root / "mirror"
        git("clone", "--branch", "main", self.remote, self.mirror)

    def advance(self, content, branch="develop"):
        if git("-C", self.author, "branch", "--show-current") != branch:
            git("-C", self.author, "checkout", branch)
        (self.author / "work.txt").write_text(content)
        git("-C", self.author, "add", "work.txt")
        git("-C", self.author, "commit", "-m", content)
        git("-C", self.author, "push", "origin", branch)
        return git("-C", self.author, "rev-parse", "HEAD")

    def workspace(self, number):
        p = self.root / ("CIX-" + str(number))
        p.mkdir()
        return p

    def init(self, workspace, kind="feature", released_main=None):
        source.prepare("init", workspace, self.mirror, str(self.remote), kind, released_main)
        return json.loads((workspace / source.PROVENANCE).read_text())

    def test_feature_uses_advanced_develop_not_main_or_stale_mirror(self):
        old = self.init(self.workspace(1))
        latest = self.advance("second")
        new = self.init(self.workspace(2))
        self.assertEqual(old["commit"], self.first)
        self.assertEqual(new["commit"], latest)
        self.assertNotEqual(new["commit"], self.main_first)
        self.assertEqual(git("-C", self.mirror, "rev-parse", "HEAD"), self.main_first)
        self.assertEqual(new["ref"], "refs/heads/develop")
        self.assertEqual(new["kind"], "feature")
        self.assertEqual(new["pr_target"], "develop")
        self.assertEqual(new["repository"], str(self.remote))

    def test_advance_after_fetch_keeps_captured_snapshot(self):
        original = source.git
        fetches = []
        def racing_git(*args):
            result = original(*args)
            if "fetch" in args:
                fetches.append(args)
                self.advance("after-fetch")
            return result
        with patch.object(source, "git", side_effect=racing_git):
            record = self.init(self.workspace(3))
        self.assertEqual(record["commit"], self.first)
        self.assertEqual(len(fetches), 1)

    def test_resume_preserves_task_branch_dirty_files_and_provenance(self):
        w = self.workspace(4)
        self.init(w)
        git("-C", w / "repo", "checkout", "-b", "task-progress")
        (w / "repo/work.txt").write_text("dirty")
        (w / "repo/untracked").write_text("retain")
        before = (w / source.PROVENANCE).read_bytes()
        self.remote.rename(self.root / "unavailable")
        source.prepare("verify", w, self.mirror, str(self.remote))
        self.assertEqual(git("-C", w / "repo", "branch", "--show-current"), "task-progress")
        self.assertEqual((w / "repo/work.txt").read_text(), "dirty")
        self.assertEqual((w / "repo/untracked").read_text(), "retain")
        self.assertEqual((w / source.PROVENANCE).read_bytes(), before)

    def test_legacy_resume_needs_no_remote_or_main_resolution(self):
        w = self.workspace(5)
        git("clone", "--branch", "main", self.remote, w / "repo")
        self.remote.rename(self.root / "unavailable")
        self.assertIn("unrecorded", source.prepare("verify", w, self.mirror, str(self.remote)))
        self.assertFalse((w / source.PROVENANCE).exists())

    def test_failed_fetch_has_no_stale_fallback(self):
        w = self.workspace(6)
        self.remote.rename(self.root / "unavailable")
        with self.assertRaises(RuntimeError):
            self.init(w)
        self.assertFalse((w / source.PROVENANCE).exists())
        with self.assertRaises(AssertionError):
            self.init(w)  # Partial roots must be reconciled, never silently retried.

    def test_wrong_repository_rejected_before_clone(self):
        w = self.workspace(7)
        with self.assertRaises(AssertionError):
            source.prepare("init", w, self.mirror, str(self.root / "wrong.git"))
        self.assertEqual(list(w.iterdir()), [])

    def test_legacy_resume_accepts_only_verified_original_mirror_origin(self):
        w = self.workspace(13)
        git("clone", self.mirror, w / "repo")
        (w / "repo/work.txt").write_text("legacy dirty")
        self.remote.rename(self.root / "unavailable")
        self.assertIn("unrecorded", source.prepare("verify", w, self.mirror, str(self.remote)))
        self.assertEqual(git("-C", w / "repo", "remote", "get-url", "origin"), str(self.mirror))
        self.assertEqual((w / "repo/work.txt").read_text(), "legacy dirty")
        git("-C", self.mirror, "remote", "set-url", "origin", self.root / "wrong.git")
        with self.assertRaises(AssertionError):
            source.prepare("verify", w, self.mirror, str(self.remote))

    def test_resume_rejects_ancestor_repository_discovery(self):
        w = self.workspace(9)
        git("clone", "--branch", "main", self.remote, w / "repo")
        nested = w / "repo/CIX-10"
        (nested / "repo").mkdir(parents=True)
        with self.assertRaises(AssertionError):
            source.prepare("verify", nested, self.mirror, str(self.remote))
        self.assertEqual(list((nested / "repo").iterdir()), [])

    def test_resume_rejects_wrong_origin_with_and_without_provenance(self):
        for number, provenance in [(11, True), (12, False)]:
            with self.subTest(provenance=provenance):
                w = self.workspace(number)
                if provenance:
                    self.init(w)
                else:
                    git("clone", "--branch", "main", self.remote, w / "repo")
                git("-C", w / "repo", "remote", "set-url", "origin", self.root / "wrong.git")
                before = git("-C", w / "repo", "rev-parse", "HEAD")
                (w / "repo/work.txt").write_text("retain dirty")
                with self.assertRaises(AssertionError):
                    source.prepare("verify", w, self.mirror, str(self.remote))
                self.assertEqual(git("-C", w / "repo", "rev-parse", "HEAD"), before)
                self.assertEqual((w / "repo/work.txt").read_text(), "retain dirty")
                self.assertEqual(git("-C", w / "repo", "remote", "get-url", "origin"), str(self.root / "wrong.git"))

    def test_missing_develop_does_not_fall_back_to_main(self):
        git("--git-dir", self.remote, "update-ref", "-d", "refs/heads/develop")
        w = self.workspace(8)
        with self.assertRaises(RuntimeError):
            self.init(w)
        self.assertFalse((w / source.PROVENANCE).exists())
        self.assertEqual(git("--git-dir", self.remote, "rev-parse", "main"), self.main_first)

    def test_release_uses_develop_with_main_pr_target(self):
        latest = self.advance("release-candidate")
        record = self.init(self.workspace(14), kind="release")
        self.assertEqual(record["commit"], latest)
        self.assertNotEqual(record["commit"], self.main_first)
        self.assertEqual(record["ref"], "refs/heads/develop")
        self.assertEqual(record["kind"], "release")
        self.assertEqual(record["pr_target"], "main")

    def test_hotfix_uses_exact_accepted_main(self):
        record = self.init(self.workspace(15), kind="hotfix", released_main=self.main_first)
        self.assertEqual(record["commit"], self.main_first)
        self.assertNotEqual(record["commit"], self.first)
        self.assertEqual(record["ref"], "refs/heads/main")
        self.assertEqual(record["kind"], "hotfix")
        self.assertEqual(record["pr_target"], "main")

    def test_hotfix_requires_valid_selected_release_before_clone(self):
        for number, pin in enumerate((None, "main", "f" * 39), 16):
            with self.subTest(pin=pin):
                w = self.workspace(number)
                with self.assertRaises(RuntimeError):
                    self.init(w, kind="hotfix", released_main=pin)
                self.assertEqual(list(w.iterdir()), [])

    def test_changed_main_rejects_old_hotfix_pin_without_fallback(self):
        latest = self.advance("new-release", branch="main")
        w = self.workspace(19)
        with self.assertRaises(RuntimeError):
            self.init(w, kind="hotfix", released_main=self.main_first)
        self.assertFalse((w / source.PROVENANCE).exists())
        self.assertEqual(git("-C", w / "repo", "rev-parse", "refs/cix/resolved-source"), latest)
        with self.assertRaises(AssertionError):
            self.init(w, kind="hotfix", released_main=latest)

    def test_missing_main_hotfix_does_not_fall_back_to_develop(self):
        git("--git-dir", self.remote, "update-ref", "-d", "refs/heads/main")
        w = self.workspace(20)
        with self.assertRaises(RuntimeError):
            self.init(w, kind="hotfix", released_main=self.main_first)
        self.assertFalse((w / source.PROVENANCE).exists())
        self.assertEqual(git("--git-dir", self.remote, "rev-parse", "develop"), self.first)

    def test_unknown_task_kind_rejected_before_clone(self):
        w = self.workspace(21)
        with self.assertRaises(RuntimeError):
            self.init(w, kind="unknown")
        self.assertEqual(list(w.iterdir()), [])

    def test_legacy_main_provenance_remains_unchanged_on_resume(self):
        w = self.workspace(22)
        record = self.init(w, kind="hotfix", released_main=self.main_first)
        del record["kind"]
        del record["pr_target"]
        (w / source.PROVENANCE).write_text(json.dumps(record))
        before = (w / source.PROVENANCE).read_bytes()
        self.remote.rename(self.root / "unavailable")
        self.assertEqual(source.prepare("verify", w, self.mirror, str(self.remote)), "workspace resume preserved")
        self.assertEqual((w / source.PROVENANCE).read_bytes(), before)
        self.assertEqual(git("-C", w / "repo", "rev-parse", "HEAD"), self.main_first)


if __name__ == "__main__":
    unittest.main()
