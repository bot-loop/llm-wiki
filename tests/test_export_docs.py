import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "export-docs.py"


def page(title, *extra):
    lines = ["---", f"title: {title}", "sources: [raw/2026-12-01-메모.md]", "updated: 2026-12-01", *extra, "---", "본문"]
    return "\n".join(lines) + "\n"


class ExportDocsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def run_export(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root), *args],
            capture_output=True, text=True, encoding="utf-8",
        )

    def assert_rejected(self, *words):
        result = self.run_export()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        for word in words:
            self.assertIn(word, result.stderr)

    def test_exports_pages_as_doc_objects(self):
        norm = page("배포 절차", "canonical: true", "owner: platform")
        note = page("조사")
        self.write("norms/배포 절차.md", norm)
        self.write("wiki/조사.md", note)
        result = self.run_export("--repo", "acme/notes", "--branch", "trunk")
        self.assertEqual(result.returncode, 0, result.stderr)
        base = "https://github.com/acme/notes/blob/trunk/"
        self.assertEqual(json.loads(result.stdout), {
            "objects": [
                {
                    "id": "doc:github/acme/notes/wiki/조사.md",
                    "type": "Doc",
                    "source_system": "llm-wiki",
                    "kind": "wiki",
                    "title": "조사",
                    "url": base + "wiki/%EC%A1%B0%EC%82%AC.md",
                    "source_hash": hashlib.sha256(note.encode("utf-8")).hexdigest(),
                    "canonical": False,
                },
                {
                    "id": "doc:github/acme/notes/norms/배포 절차.md",
                    "type": "Doc",
                    "source_system": "llm-wiki",
                    "kind": "wiki",
                    "title": "배포 절차",
                    "url": base + "norms/%EB%B0%B0%ED%8F%AC%20%EC%A0%88%EC%B0%A8.md",
                    "source_hash": hashlib.sha256(norm.encode("utf-8")).hexdigest(),
                    "canonical": True,
                },
            ],
            "links": [{"type": "doc_owned_by", "from": "doc:github/acme/notes/norms/배포 절차.md", "to": "team:platform"}],
        })

    def test_skips_raw_index_and_run_records(self):
        self.write("wiki/조사.md", page("조사"))
        self.write("wiki/index.md", "# 목차\n")
        self.write("raw/2026-12-01-메모.md", page("원본", "canonical: true"))
        self.write("raw/머리말 없음.md", "머리말 없는 원본\n")
        self.write("norms/runs/2026-12-01.md", "실행 기록\n")
        result = self.run_export()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([o["title"] for o in json.loads(result.stdout)["objects"]], ["조사"])

    def test_rejects_two_canonical_pages_with_one_title(self):
        self.write("wiki/배포.md", page("배포", "canonical: true"))
        self.write("norms/배포.md", page("배포", "canonical: true"))
        self.assert_rejected("norms/배포.md", "wiki/배포.md", "겹칩니다")

    def test_one_canonical_page_among_same_title_is_allowed(self):
        self.write("wiki/배포.md", page("배포", "canonical: false"))
        self.write("norms/배포.md", page("배포", "canonical: true"))
        result = self.run_export()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([o["canonical"] for o in json.loads(result.stdout)["objects"]], [False, True])

    def test_rejects_canonical_key_written_twice(self):
        self.write("wiki/배포.md", page("배포", "canonical: true", "canonical: false"))
        self.assert_rejected("wiki/배포.md", "두 번")

    def test_rejects_unreadable_values(self):
        cases = {
            "canonical": page("배포", "canonical: yes"),
            "owner": page("배포", "owner: Platform Team"),
            "title": "---\nupdated: 2026-12-01\n---\n본문\n",
            "frontmatter": "본문뿐\n",
        }
        for word, text in cases.items():
            with self.subTest(word):
                self.write("wiki/배포.md", text)
                self.assert_rejected("wiki/배포.md", word)

    def test_rejects_non_utf8_page(self):
        (self.root / "wiki").mkdir()
        (self.root / "wiki" / "배포.md").write_bytes(b"\xff\xfe")
        self.assert_rejected("wiki/배포.md", "utf-8")

    def test_rejects_root_without_page_folders(self):
        self.assert_rejected("폴더가 없습니다")


if __name__ == "__main__":
    unittest.main()
