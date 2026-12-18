"""tools/collect-runs.sh: 운영 복제본을 건드리지 않고 새 실행 기록을 원본으로 들여 검토 요청을 만드는지 본다.

origin은 로컬 bare 저장소이고 gh는 받은 인자를 적기만 하는 가짜다.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


class CollectRunsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        seed = self.tmp / "seed"
        (seed / "tools").mkdir(parents=True)
        (seed / "raw").mkdir()
        for d in ("wiki", "norms"):
            (seed / d).mkdir()
        shutil.copy(REPO / "tools" / "lint.py", seed / "tools" / "lint.py")
        shutil.copy(REPO / "tools" / "collect-runs.sh", seed / "tools" / "collect-runs.sh")
        (seed / "raw" / "MANIFEST").write_text("", encoding="utf-8")
        git(seed, "init", "-q", "-b", "main")
        git(seed, "add", "-A")
        git(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
        self.origin = self.tmp / "origin.git"
        git(self.tmp, "clone", "-q", "--bare", str(seed), str(self.origin))
        self.ops = self.tmp / "ops"
        git(self.tmp, "clone", "-q", str(self.origin), str(self.ops))
        git(self.ops, "config", "user.name", "t")
        git(self.ops, "config", "user.email", "t@t")
        self.runs = self.ops / "norms" / "runs"
        self.runs.mkdir(parents=True)
        # 가짜 gh: 인자를 적고, pr list에는 OPEN_PR 값을 낸다
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        self.gh_log = self.tmp / "gh.log"
        (bin_dir / "gh").write_text(
            '#!/bin/sh\necho "$@" >> "$GH_LOG"\n'
            'if [ "$1 $2" = "pr list" ]; then printf "%s" "${OPEN_PR:-}"; fi\n', encoding="utf-8")
        (bin_dir / "gh").chmod(0o755)
        self.env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "GH_LOG": str(self.gh_log),
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

    def collect(self, **env):
        return subprocess.run(["sh", str(self.ops / "tools" / "collect-runs.sh"), str(self.runs)],
                              capture_output=True, text=True, env={**self.env, **env})

    def gh_calls(self):
        return self.gh_log.read_text(encoding="utf-8") if self.gh_log.exists() else ""

    def test_opens_a_pr_with_new_records_and_leaves_ops_clone_alone(self):
        (self.runs / "sf--1.md").write_text("### 2026-12-18 09:00 published\n\n- 일감: 1 제목\n", encoding="utf-8")
        r = self.collect()
        self.assertEqual(r.returncode, 0, r.stderr)
        branches = git(self.origin, "branch", "--list", "runs/*").split()
        self.assertEqual(len(branches), 1)
        files = git(self.origin, "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", branches[0])
        self.assertRegex(files, r"raw/\d{4}-\d{2}-\d{2}-실행-sf--1\.md")
        calls = self.gh_calls()
        self.assertIn("pr create --base main --head runs/", calls)
        self.assertIn("실행-sf--1.md", calls)
        # 운영 복제본은 main 그대로이고 작업 트리와 임시 브랜치가 남지 않는다
        self.assertEqual(git(self.ops, "branch", "--show-current").strip(), "main")
        self.assertEqual(git(self.ops, "status", "--porcelain", "--", "raw"), "")
        self.assertEqual(len(git(self.ops, "worktree", "list").splitlines()), 1)
        self.assertEqual(git(self.ops, "branch", "--list", "runs/*"), "")

    def test_waits_while_a_collect_pr_is_open(self):
        (self.runs / "sf--1.md").write_text("### 2026-12-18 09:00 published\n", encoding="utf-8")
        r = self.collect(OPEN_PR="runs/20261218-090000\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("기다립니다", r.stdout)
        self.assertEqual(git(self.origin, "branch", "--list", "runs/*"), "")
        self.assertNotIn("pr create", self.gh_calls())

    def test_nothing_new_makes_no_branch(self):
        r = self.collect()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("새 실행 기록이 없습니다", r.stdout)
        self.assertEqual(git(self.ops, "branch", "--list", "runs/*"), "")
        self.assertEqual(git(self.origin, "branch", "--list", "runs/*"), "")

    def test_secret_in_record_stops_without_pr(self):
        key = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
        (self.runs / "sf--1.md").write_text(f"### 2026-12-18 09:00 published\n\n{key}\n", encoding="utf-8")
        r = self.collect()
        self.assertEqual(r.returncode, 1)
        self.assertIn("비밀값으로 보이는 글자", r.stdout)
        self.assertNotIn("pr create", self.gh_calls())
        self.assertEqual(git(self.origin, "branch", "--list", "runs/*"), "")
        self.assertEqual(git(self.ops, "branch", "--list", "runs/*"), "")


if __name__ == "__main__":
    unittest.main()
