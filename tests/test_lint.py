import io
import sys
import datetime
import tempfile
import unicodedata
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import lint  # noqa: E402

PAGE = "---\ntitle: {title}\nsources: [{sources}]\nupdated: 2026-12-08\n---\n{body}\n"
NORM = "---\ntitle: {title}\nsources: [{sources}]\nupdated: 2026-12-08\napproved_by: me\napproved_on: 2026-12-08\n---\n{body}\n"


class LintTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for d in ("raw", "wiki", "norms"):
            (self.root / d).mkdir()
        self.write("raw/2026-12-08-a.md", "원본")
        lint.add_raw(self.root)
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="본문"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n")

    def write(self, rel, text):
        (self.root / rel).write_text(text, encoding="utf-8")

    def problems(self):
        return lint.check(self.root)

    def assertProblem(self, part):
        found = self.problems()
        self.assertTrue(any(part in p for p in found), f"{part!r}가 없음: {found}")

    def test_uncited_lists_raw_without_a_page(self):
        self.assertEqual(lint.uncited(self.root), [])
        self.write("raw/2026-12-08-b.md", "새 원본")
        lint.add_raw(self.root)
        self.assertEqual(lint.uncited(self.root), ["raw/2026-12-08-b.md"])
        self.assertEqual(lint.main(["--root", str(self.root), "--uncited"]), 1)

    def test_collect_runs_brings_in_only_new_content(self):
        runs = self.root / "norms" / "runs"
        runs.mkdir()
        (runs / "T-1.md").write_text("### 첫 실행\n", encoding="utf-8")
        self.assertEqual(lint.collect_runs(self.root, runs, "2026-12-09"), ["raw/2026-12-09-실행-T-1.md"])
        self.assertEqual(lint.collect_runs(self.root, runs, "2026-12-09"), [])
        (runs / "T-1.md").write_text("### 첫 실행\n### 둘째 실행\n", encoding="utf-8")
        self.assertEqual(lint.collect_runs(self.root, runs, "2026-12-09"), ["raw/2026-12-09-실행-T-1-2.md"])
        self.assertEqual(self.problems(), [])
        # 앞서 들여온 원본은 그대로이고, 새 원본에는 덧붙은 기록만 들어간다.
        self.assertEqual((self.root / "raw" / "2026-12-09-실행-T-1.md").read_text(encoding="utf-8"), "### 첫 실행\n")
        self.assertEqual((self.root / "raw" / "2026-12-09-실행-T-1-2.md").read_text(encoding="utf-8"), "### 둘째 실행\n")
        # 다른 일감의 기록 파일은 처음 들여올 때 전체가 들어간다.
        (runs / "T-2.md").write_text("### 첫 실행\n\n- 일감: T-2\n\n### 둘째 실행\n", encoding="utf-8")
        self.assertEqual(lint.collect_runs(self.root, runs, "2026-12-10"), ["raw/2026-12-10-실행-T-2.md"])
        self.assertEqual((self.root / "raw" / "2026-12-10-실행-T-2.md").read_text(encoding="utf-8"), "### 첫 실행\n\n- 일감: T-2\n\n### 둘째 실행\n")

    def run_record(self, head, *issues, note="시도 1 리뷰 지적:"):
        return f"### {head}\n\n- 일감: 1 제목\n\n{note}\n" + "".join(f"  - {i}\n" for i in issues) + "\n"

    def test_repeated_findings_counts_distinct_runs(self):
        runs = self.root / "norms" / "runs"
        runs.mkdir()
        # 한 실행 안에서 두 번 나온 지문은 한 번으로 센다
        (runs / "sf--1.md").write_text(
            self.run_record("2026-12-01 10:00 escalated", "[arg-boundary-lost] internal/a_test.go:22에서 인자 경계가 사라진다",
                            "[arg-boundary-lost] 또 같은 원인")
            + self.run_record("2026-12-01 11:00 published", "[only-once] 한 번만 나온 지적"),
            encoding="utf-8")
        lint.collect_runs(self.root, runs, "2026-12-01")
        self.assertEqual(lint.repeated_findings(self.root), [])
        # 다른 실행에서 다시 나오면 후보가 된다. 사람의 수정 요청 메모의 [x]는 지문이 아니다
        (runs / "wk--2.md").write_text(
            self.run_record("2026-12-02 09:00 published", "[arg-boundary-lost] cmd/b.go에서 인자를 합친다")
            + self.run_record("2026-12-02 10:00 published", "[x] 체크 상자", note="사람의 수정 요청:")
            + self.run_record("2026-12-02 11:00 published", "[x] 체크 상자"),
            encoding="utf-8")
        lint.collect_runs(self.root, runs, "2026-12-02")
        found = lint.repeated_findings(self.root)
        self.assertEqual(found[0], "지문 arg-boundary-lost: 다른 실행 2개에서 나온 리뷰 지적인데 다룬 페이지가 없습니다")
        self.assertEqual(found[1], "  원본: raw/2026-12-01-실행-sf--1.md, raw/2026-12-02-실행-wk--2.md")
        self.assertEqual(found[2], "  경로: cmd/b.go, internal/a_test.go")
        self.assertTrue(found[3].startswith("  예: internal/a_test.go:22"))
        self.assertEqual(len(found), 4)
        self.assertEqual(lint.main(["--root", str(self.root), "--repeated-findings"]), 1)
        # 어느 페이지가 지문을 적으면 다룬 것이다
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="지문 `arg-boundary-lost`를 다룸"))
        self.assertEqual(lint.repeated_findings(self.root), [])
        self.assertEqual(lint.main(["--root", str(self.root), "--repeated-findings"]), 0)

    def test_retire_candidates_gathers_reasons_per_norm(self):
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="지문 arg-boundary-lost를 막는다"))
        self.write("norms/다른.md", NORM.format(title="다른", sources="wiki/가.md", body="지문 arg-boundary-lost-more는 다른 지문"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[규칙]]\n- [[다른]]\n")
        self.assertEqual(lint.retire_candidates(self.root, None, datetime.date(2026, 12, 20), 90), [])
        self.assertEqual(lint.main(["--root", str(self.root), "--retire-candidates"]), 0)
        runs = self.root / "norms" / "runs"
        runs.mkdir()
        # 승인한 날(2026-12-08)과 그 전의 실행은 세지 않는다. 뒤의 실행만 센다
        (runs / "sf--1.md").write_text(
            self.run_record("2026-12-08 10:00 escalated", "[arg-boundary-lost] 승인한 날")
            + self.run_record("2026-12-10 10:00 escalated", "[arg-boundary-lost] 다시 나옴")
            + self.run_record("2026-12-11 10:00 published", "[arg-boundary-lost] 또 나옴"),
            encoding="utf-8")
        lint.collect_runs(self.root, runs, "2026-12-11")
        self.write("raw-reading.txt", "raw/2026-12-08-a.md -> 초록만\n")
        found = lint.retire_candidates(self.root, {"다른.md"}, datetime.date(2026, 12, 20), 5)
        self.assertEqual(found[:4], [
            "norms/규칙.md: 폐기 후보",
            "  - 근거 원본이 모두 약한 방식으로 읽은 것입니다 (raw/2026-12-08-a.md 초록만). 원문을 읽은 원본을 근거에 더하거나 규범을 다시 보세요",
            "  - 지난 5일의 사용 기록에 없습니다 (승인 2026-12-08). 제목을 일감 글에 나올 낱말로 바꾸거나 superseded_by로 대체 표시를 하세요",
            "  - 승인(2026-12-08) 뒤에도 본문의 지문 arg-boundary-lost의 리뷰 지적이 실행 2개에서 다시 나왔습니다",
        ])
        # 지문이 더 긴 지문의 일부로만 들어 있는 규범은 그 지문을 적은 것이 아니다
        # (다른.md는 쓰였고 근거가 약한 것만 이유로 남는다)
        self.assertEqual(found[4], "norms/다른.md: 폐기 후보")
        self.assertEqual(len(found), 7)
        self.assertTrue(found[5].startswith("  - 근거 원본이 모두 약한"))
        self.assertTrue(found[-1].startswith("효과는 factory replay로"))
        self.assertEqual(lint.main(["--root", str(self.root), "--retire-candidates"]), 1)

    def test_clean_wiki_passes(self):
        self.assertEqual(self.problems(), [])

    def test_raw_changed_after_registration(self):
        self.write("raw/2026-12-08-a.md", "고친 원본")
        self.assertProblem("raw/2026-12-08-a.md: 등록한 뒤에 내용이 바뀌었습니다")

    def test_raw_deleted_or_unregistered(self):
        (self.root / "raw/2026-12-08-a.md").unlink()
        self.write("raw/2026-12-08-b.md", "새 원본")
        self.assertProblem("raw/2026-12-08-a.md: 원본 목록에 있는데 파일이 없습니다")
        self.assertProblem("raw/2026-12-08-b.md: 원본 목록")

    def test_add_raw_never_rewrites_existing_entries(self):
        self.write("raw/2026-12-08-a.md", "고친 원본")
        self.write("raw/2026-12-08-b.md", "새 원본")
        self.assertEqual(lint.add_raw(self.root), ["raw/2026-12-08-b.md"])
        self.assertProblem("raw/2026-12-08-a.md: 등록한 뒤에 내용이 바뀌었습니다")

    def test_add_raw_skips_names_outside_the_rule(self):
        (self.root / "raw/sub").mkdir()
        for rel in ("raw/.DS_Store", "raw/메모.md", "raw/2026-12-08-표.txt", "raw/sub/2026-12-08-c.md"):
            self.write(rel, "원본이 아닌 것")
        self.write("raw/2026-12-08-b.md", "새 원본")
        self.assertProblem("raw/2026-12-08-b.md: 원본 목록(raw/MANIFEST)에 없습니다. `tools/lint.py --add-raw`로 등록하세요")
        for rel in ("raw/메모.md", "raw/2026-12-08-표.txt", "raw/sub/2026-12-08-c.md"):
            self.assertProblem(f"{rel}: 이름이 raw/YYYY-MM-DD-무엇.md 모양이 아니라 등록하지 않습니다")
        self.assertFalse(any(".DS_Store" in p for p in self.problems()))
        # 이름이 맞는 것은 등록하고, 맞지 않는 것이 남아 있으면 1로 끝난다.
        self.assertEqual(lint.main(["--root", str(self.root), "--add-raw"]), 1)
        self.assertEqual(sorted(lint.read_manifest(self.root)), ["raw/2026-12-08-a.md", "raw/2026-12-08-b.md"])
        for rel in ("raw/메모.md", "raw/2026-12-08-표.txt", "raw/sub/2026-12-08-c.md"):
            (self.root / rel).unlink()
        self.assertEqual(lint.main(["--root", str(self.root), "--add-raw"]), 0)

    def test_date_must_be_on_the_calendar(self):
        self.write("raw/2026-13-99-b.md", "날짜를 잘못 친 원본")
        self.write("raw/2026-02-28-c.md", "새 원본")
        self.assertProblem("raw/2026-13-99-b.md: 이름의 날짜(2026-13-99)가 달력에 없어 등록하지 않습니다")
        self.assertEqual(lint.main(["--root", str(self.root), "--add-raw"]), 1)
        self.assertEqual(sorted(lint.read_manifest(self.root)), ["raw/2026-02-28-c.md", "raw/2026-12-08-a.md"])
        (self.root / "raw/2026-13-99-b.md").unlink()
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md, raw/2026-02-28-c.md", body="본문").replace("2026-12-08\n---", "2026-02-30\n---"))
        self.assertEqual(self.problems(), ["wiki/가.md: updated가 달력에 없는 날짜입니다: '2026-02-30'"])

    def test_page_needs_existing_source_under_raw(self):
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/없음.md, wiki/index.md", body="본문"))
        self.assertProblem("근거 raw/없음.md가 없습니다")
        self.assertProblem("근거 wiki/index.md는 raw/ 아래여야 합니다")
        self.write("wiki/가.md", PAGE.format(title="가", sources="", body="본문"))
        self.assertProblem("sources가 비어 있습니다")

    def test_frontmatter_rules(self):
        self.write("wiki/가.md", "본문만")
        self.assertProblem("frontmatter(---)가 없습니다")
        self.write("wiki/가.md", "---\ntitle: 나\nsources: [raw/2026-12-08-a.md]\nupdated: 어제\nextra: 1\n---\n")
        for part in ("title('나')이 파일 이름('가')과 다릅니다", "updated는 YYYY-MM-DD", "extra는 모르는 항목"):
            self.assertProblem(part)

    def test_frontmatter_reads_the_same_as_yaml(self):
        # software-factory는 머리말을 YAML로 읽는다. YAML이 오류를 내거나 다른 값으로 읽는 모양은 받지 않는다.
        head = "---\ntitle: 가\nsources: [raw/2026-12-08-a.md]\nupdated: 2026-12-08\n"
        for line, part in (
            ("superseded_by: @나", "superseded_by에 적은 '@나': 첫 글자가 YAML 기호(@)입니다"),
            ('superseded_by: "나"', '첫 글자가 YAML 기호(")입니다'),
            ("superseded_by: #2 나", "첫 글자가 YAML 기호(#)입니다"),
            ("superseded_by: [초안] 나", "첫 글자가 YAML 기호([)입니다"),
            ("superseded_by: - 나", "YAML이 목록이나 키로 읽습니다"),
            ("superseded_by: 나: 다", "YAML이 키로 읽습니다"),
            ("superseded_by: 나:", "YAML이 키로 읽습니다"),
            ("superseded_by: 나 #2", "YAML이 주석으로 읽습니다"),
            ("superseded_by: null", "YAML이 빈 값으로 읽습니다"),
            ("superseded_by:나", "줄 앞 공백 없이 `키: 값`으로 적으세요"),
            ("  superseded_by: 나", "줄 앞 공백 없이 `키: 값`으로 적으세요"),
            ("superseded_by:\t나", "탭이나 보이지 않는 글자가 있습니다"),
            ("old_terms: [a,, b]", "old_terms의 목록에 빈 항목이 있습니다"),
            ("old_terms: [a[1]]", "YAML이 목록의 구조로 읽습니다"),
            ("old_terms: [a?]", "YAML이 목록의 구조로 읽습니다"),
            ("old_terms: [a #1]", "YAML이 주석으로 읽습니다"),
        ):
            self.write("wiki/가.md", head + line + "\n---\n본문\n")
            self.assertProblem(part)
        page = head + "---\n본문\n"
        for text, part in (
            (page.replace("\n", "\r\n"), "줄바꿈이 CRLF입니다"),
            (page.replace("---\n", "--- \n", 1), "첫 줄은 `---`뿐이어야 합니다"),
            (head + "--- \n본문\n", "frontmatter를 닫는 ---가 없습니다"),
            (head + "---", "frontmatter를 닫는 ---가 없습니다"),
        ):
            (self.root / "wiki/가.md").write_bytes(text.encode("utf-8"))
            self.assertProblem(part)
        # 값 가운데의 기호와 공백 없는 -는 YAML도 같은 글로 읽는다.
        self.write("wiki/-z 옵션 (a:b).md", PAGE.format(title="-z 옵션 (a:b)", sources="raw/2026-12-08-a.md", body="본문"))
        self.write("wiki/가.md", page)
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[-z 옵션 (a:b)]]\n")
        self.assertEqual(self.problems(), [])

    def test_decomposed_file_name(self):
        # macOS는 한글 파일 이름의 자모를 풀어(NFD) 두기도 한다. 글 안의 제목과 링크는 조합형(NFC)이다.
        def nfd(text):
            return unicodedata.normalize("NFD", text)

        self.write(nfd("wiki/회의.md"), PAGE.format(title="회의", sources="raw/2026-12-08-a.md", body="본문"))
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="[[회의]]"))
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/회의.md", body="본문"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[회의]]\n- [[규칙]]\n")
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        self.assertIn("wiki/회의.md: 파일 이름의 자모가 풀려 있습니다(NFD)", found[0])
        (self.root / nfd("wiki/회의.md")).rename(self.root / "wiki/회의.md")
        self.assertEqual(self.problems(), [])
        # 글 안의 제목과 링크가 풀린 자모로 적혀 있어도 같은 글자로 견준다.
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body=nfd("[[회의]]")))
        self.write("wiki/index.md", nfd("# 목차\n- [[가]]\n- [[회의]]\n- [[규칙]]\n"))
        self.assertEqual(self.problems(), [])
        # 원본은 등록하면 이름을 바꿀 수 없으므로 자모가 풀린 이름은 등록하지 않는다.
        self.write(nfd("raw/2026-12-08-회의.md"), "새 원본")
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        self.assertIn("raw/2026-12-08-회의.md: 파일 이름의 자모가 풀려 있습니다(NFD)", found[0])
        self.assertIn("등록하지 않습니다", found[0])
        self.assertEqual(lint.main(["--root", str(self.root), "--add-raw"]), 1)
        self.assertEqual(sorted(lint.read_manifest(self.root)), ["raw/2026-12-08-a.md"])
        (self.root / nfd("raw/2026-12-08-회의.md")).unlink()
        # 실행 기록 파일 이름의 자모가 풀려 있어도 새 원본의 이름은 조합형이다.
        runs = self.root / "norms" / "runs"
        runs.mkdir()
        (runs / nfd("앱--1.md")).write_text("### 첫 실행\n", encoding="utf-8")
        self.assertEqual(lint.collect_runs(self.root, runs, "2026-12-09"), ["raw/2026-12-09-실행-앱--1.md"])
        self.assertEqual(lint.collect_runs(self.root, runs, "2026-12-09"), [])

    def test_broken_link_and_missing_index_entry(self):
        self.write("wiki/나.md", PAGE.format(title="나", sources="raw/2026-12-08-a.md", body="[[가]] [[없는 페이지]]\n```\n[[코드 안은 무시]]\n```"))
        self.assertProblem("wiki/나.md: [[없는 페이지]]")
        self.assertProblem("wiki/index.md: wiki/나.md가 목차에 없습니다")
        self.assertFalse(any("코드 안은 무시" in p for p in self.problems()))

    def test_updated_before_source_date(self):
        self.write("raw/2026-12-10-b.md", "나중 원본")
        self.write("raw/2026-12-11-c.md", "더 나중 원본")
        lint.add_raw(self.root)
        # 근거 날짜와 같은 updated는 된다.
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md, raw/2026-12-10-b.md", body="본문").replace("updated: 2026-12-08", "updated: 2026-12-10"))
        self.assertEqual(self.problems(), [])
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md, raw/2026-12-10-b.md, raw/2026-12-11-c.md", body="본문"))
        found = [p for p in self.problems() if "보다 이릅니다" in p]
        self.assertEqual(found, [
            "wiki/가.md: updated(2026-12-08)가 근거 raw/2026-12-10-b.md의 날짜(2026-12-10)보다 이릅니다. 근거를 더한 날로 updated를 고치세요",
            "wiki/가.md: updated(2026-12-08)가 근거 raw/2026-12-11-c.md의 날짜(2026-12-11)보다 이릅니다. 근거를 더한 날로 updated를 고치세요",
        ])
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[규칙]]\n")
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="raw/2026-12-10-b.md", body="본문"))
        self.assertProblem("norms/규칙.md: updated(2026-12-08)가 근거 raw/2026-12-10-b.md의 날짜(2026-12-10)보다 이릅니다")
        # 날짜 모양이 아니거나 달력에 없는 updated는 날짜 검사만 알린다.
        for bad in ("2026-1-08", "2026-02-30"):
            self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-10-b.md", body="본문").replace("2026-12-08", bad))
            self.assertFalse(any("wiki/가.md" in p and "보다 이릅니다" in p for p in self.problems()), bad)

    def test_body_cites_raw_missing_from_sources(self):
        self.write("raw/2026-12-08-b.md", "다른 원본")
        lint.add_raw(self.root)
        body = (
            "근거는 raw/2026-12-08-a.md와 `raw/2026-12-08-b.md`, (raw/2026-12-09-없는-원본.md)\n"
            "다시 `raw/2026-12-08-b.md`\n"
            "날짜 없는 raw/…와 raw/README.md\n"
            "```\nraw/2026-12-08-코드-안.md\n```"
        )
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body=body))
        found = [p for p in self.problems() if "본문이 적은 원본" in p]
        self.assertEqual(found, [
            "wiki/가.md: 본문이 적은 원본 raw/2026-12-08-b.md가 sources에 없습니다. sources에 더하거나 본문에서 빼세요. 이름 규칙 예시라면 펜스 코드 블록(```)에 두세요",
            "wiki/가.md: 본문이 적은 원본 raw/2026-12-09-없는-원본.md가 sources에 없습니다. sources에 더하거나 본문에서 빼세요. 이름 규칙 예시라면 펜스 코드 블록(```)에 두세요",
        ])
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md, raw/2026-12-08-b.md", body=body.replace("(raw/2026-12-09-없는-원본.md)", "")))
        self.assertEqual(self.problems(), [])
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[규칙]]\n")
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="raw/2026-12-08-a.md에서 나왔다"))
        self.assertProblem("norms/규칙.md: 본문이 적은 원본 raw/2026-12-08-a.md가 sources에 없습니다")

    def test_body_cites_url_encoded_raw(self):
        # GitHub 링크는 한글 이름을 퍼센트 인코딩으로 적는다. 풀어서 조합형으로 맞춘 뒤 sources와 견준다.
        self.write("raw/2026-12-08-조사.md", "조사 원본")
        lint.add_raw(self.root)
        cited = urllib.parse.quote("raw/2026-12-08-조사.md")
        decomposed = urllib.parse.quote(unicodedata.normalize("NFD", "raw/2026-12-08-조사.md"))
        missing = urllib.parse.quote("raw/2026-12-09-없는 원본.md")
        body = f"- [원본](../{cited})\n- [풀린 이름](../{decomposed})\n- [없는 원본](../{missing})"
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md, raw/2026-12-08-조사.md", body=body))
        found = [p for p in self.problems() if "본문이 적은 원본" in p]
        self.assertEqual([p.split(" sources에")[0] for p in found], ["wiki/가.md: 본문이 적은 원본 raw/2026-12-09-없는 원본.md가"])

    def test_body_cite_needs_a_boundary_before_raw(self):
        # 다른 낱말에 이어 붙은 raw/는 원본 경로가 아니다.
        self.assertEqual(lint.raw_mentions("myraw/2026-12-08-b.md, x_raw/2026-12-08-c.md, 2raw/2026-12-08-d.md"), [])

    def test_body_cite_skips_raw_inside_urls(self):
        # 다른 저장소의 원본 URL은 이 위키의 근거가 될 수 없어 세지 않는다. 상대 경로는 센다.
        body = (
            "참고 https://github.com/someone/wiki/blob/main/raw/2026-11-01-notes.md\n"
            "[링크](https://example.com/raw/2026-11-02-b.md), <http://example.com/x/raw/2026-11-03-c.md>\n"
            "[여기](../raw/2026-12-09-없는.md)"
        )
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body=body))
        found = [p for p in self.problems() if "본문이 적은 원본" in p]
        self.assertEqual([p.split(" sources에")[0] for p in found], ["wiki/가.md: 본문이 적은 원본 raw/2026-12-09-없는.md가"])
        # 인라인 코드 안의 이름 규칙 예시는 센다(이슈 #85). 문제 줄이 펜스 블록으로 옮기는 길을 알린다.
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="예: `raw/2026-12-08-무엇.md`처럼 짓는다"))
        self.assertEqual(self.problems(), ["wiki/가.md: 본문이 적은 원본 raw/2026-12-08-무엇.md가 sources에 없습니다. sources에 더하거나 본문에서 빼세요. 이름 규칙 예시라면 펜스 코드 블록(```)에 두세요"])

    def test_fences_close_like_commonmark(self):
        # 펜스는 여는 줄과 같은 글자로, 여는 길이 이상일 때만 닫힌다. 링크와 원본 경로가 같은 판정을 쓴다.
        nested = "````md\n```\nraw/2026-12-08-안.md [[안]]\n```\n````\nraw/2026-12-08-밖.md [[밖]]"
        self.assertEqual(lint.raw_mentions(nested), ["raw/2026-12-08-밖.md"])
        self.assertEqual(lint.links(nested), ["밖"])
        tilde = "~~~\n```\n~~~\nraw/2026-12-08-밖.md [[밖]]"
        self.assertEqual(lint.raw_mentions(tilde), ["raw/2026-12-08-밖.md"])
        self.assertEqual(lint.links(tilde), ["밖"])
        longer = "```\n[[안]]\n`````\n[[밖]]"
        self.assertEqual(lint.links(longer), ["밖"])
        self.assertEqual(lint.links("~~~~\n~~~\n[[안]]\n~~~~\n[[밖]]"), ["밖"])
        # 여는 줄 뒤에 백틱이 더 있으면 펜스가 아니라 인라인 코드다.
        self.assertEqual(lint.links("```a`b\n[[밖]]"), ["밖"])
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body=nested.replace("[[밖]]", "")))
        self.assertEqual([p.split(" sources에")[0] for p in self.problems()], ["wiki/가.md: 본문이 적은 원본 raw/2026-12-08-밖.md가"])

    def test_page_in_subfolder(self):
        for d in ("wiki/sub", "norms/sub", "norms/runs"):
            (self.root / d).mkdir()
        self.write("norms/runs/T-1.md", "### 실행 기록\n")
        self.assertEqual(self.problems(), [])
        self.write("wiki/sub/나.md", PAGE.format(title="나", sources="raw/2026-12-08-a.md", body="본문"))
        self.write("norms/sub/규칙.md", "머리말 없는 글")
        self.assertProblem("wiki/sub/나.md: 하위 폴더의 글은 검사도 받지 않고 목차에서도 닿지 않습니다. wiki/ 바로 아래에 두세요")
        self.assertProblem("norms/sub/규칙.md: 하위 폴더의 글은")
        self.assertFalse(any("norms/runs" in p for p in self.problems()))

    def test_norm_needs_approval_and_stays_short(self):
        self.write("wiki/index.md", "- [[가]]\n- [[규칙]]\n")
        self.write("norms/규칙.md", PAGE.format(title="규칙", sources="wiki/가.md", body="본문"))
        self.assertProblem("norms/규칙.md: frontmatter에 approved_by가 없습니다")
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="본문"))
        self.assertEqual(self.problems(), [])
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="줄\n" * 81))
        self.assertProblem("norms/규칙.md: 본문이 81줄")

    def test_norm_fits_factory_context(self):
        # software-factory는 규범 파일을 머리말까지 통째로 넣고, 합이 memory.max_bytes를 넘게 하는 규범은 지시에서 뺀다.
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[규칙]]\n")
        head = len(NORM.format(title="규칙", sources="wiki/가.md", body="").encode("utf-8"))
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="a" * (4000 - head)))
        self.assertEqual(self.problems(), [])
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="a" * (4001 - head)))
        self.assertProblem("norms/규칙.md: 파일이 4001바이트입니다 (상한 4000바이트). software-factory의 문맥 상한(max_bytes)을 넘겨 지시에서 빠질 수 있습니다. 나누거나 줄이세요")
        # 글자 수가 아니라 바이트로 센다. 한글 1,400자는 4,200바이트다.
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="가" * 1400))
        self.assertProblem("바이트입니다 (상한 4000바이트)")
        # 대체된 규범은 지시에 들어가지 않고, 관찰 페이지는 크기를 보지 않는다.
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="가" * 1400).replace("---\n가", "superseded_by: 새 규칙\n---\n가", 1))
        self.write("norms/새 규칙.md", NORM.format(title="새 규칙", sources="wiki/가.md", body="[[규칙]]을 대신한다"))
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="가" * 3000))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[규칙]]\n- [[새 규칙]]\n")
        self.assertEqual(self.problems(), [])

    def test_norm_title_reaches_the_right_tasks(self):
        # software-factory는 규범의 제목이 일감 글에 나올 때만 그 규범을 지시에 넣는다.
        for title, part in (
            ("완료 조건", "모든 일감의 지시에 넣습니다"),
            ("조건", "모든 일감의 지시에 넣습니다"),
            ("Criteria", "모든 일감의 지시에 넣습니다"),
            ("나", "어느 일감의 지시에도 넣지 않습니다"),
        ):
            path = self.root / f"norms/{title}.md"
            path.write_text(NORM.format(title=title, sources="raw/2026-12-08-a.md", body="본문"), encoding="utf-8")
            self.write("wiki/index.md", f"# 목차\n- [[가]]\n- [[{title}]]\n")
            found = [p for p in self.problems() if p.startswith(f"norms/{title}.md")]
            self.assertEqual(len(found), 1, found)
            self.assertIn(part, found[0])
            path.unlink()
        # 대체된 규범은 문맥에 들어가지 않으므로 보지 않는다. 관찰 페이지(wiki/가.md)도 대상이 아니다.
        self.write("norms/조건.md", NORM.format(title="조건", sources="raw/2026-12-08-a.md", body="본문").replace("---\n본문", "superseded_by: 배포 조건\n---\n본문"))
        self.write("norms/배포 조건.md", NORM.format(title="배포 조건", sources="raw/2026-12-08-a.md", body="[[조건]]을 대신한다"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[조건]]\n- [[배포 조건]]\n")
        self.assertEqual(self.problems(), [])

    def test_stale_norms_lists_norms_approved_before_their_source_changed(self):
        def page(updated):
            return PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="본문").replace("updated: 2026-12-08", f"updated: {updated}")

        self.write("norms/규칙.md", NORM.format(title="규칙", sources="raw/2026-12-08-a.md, wiki/가.md", body="본문"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[규칙]]\n")
        self.assertEqual(lint.stale_norms(self.root), [])
        self.assertEqual(lint.main(["--root", str(self.root), "--stale-norms"]), 0)
        # 관찰 페이지가 승인한 날(2026-12-08) 뒤에 고쳐졌다.
        self.write("wiki/가.md", page("2026-12-09"))
        self.assertEqual(lint.stale_norms(self.root), ["norms/규칙.md: 근거 wiki/가.md가 승인한 날(2026-12-08) 뒤인 2026-12-09에 고쳐졌습니다. 규범을 다시 읽고 approved_on을 고치세요"])
        self.assertEqual(lint.main(["--root", str(self.root), "--stale-norms"]), 1)
        # 구조 검사는 그대로 통과한다. 관찰 페이지를 고친 에이전트의 검증을 막지 않는다.
        self.assertEqual(self.problems(), [])
        # 사람이 다시 읽고 승인한 날을 올리면 풀린다.
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="본문").replace("approved_on: 2026-12-08", "approved_on: 2026-12-09"))
        self.assertEqual(lint.stale_norms(self.root), [])
        # 대체된 규범은 문맥에 들어가지 않으므로 보지 않는다.
        self.write("wiki/가.md", page("2026-12-10"))
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="본문").replace("---\n본문", "superseded_by: 새 규칙\n---\n본문"))
        self.assertEqual(lint.stale_norms(self.root), [])

    def test_unused_norms_lists_norms_missing_from_the_usage_list(self):
        def norm(title, approved, extra=""):
            text = NORM.format(title=title, sources="raw/2026-12-08-a.md", body="본문").replace("approved_on: 2026-12-08", f"approved_on: {approved}")
            self.write(f"norms/{title}.md", text.replace("---\n본문", f"{extra}---\n본문"))

        norm("쓰인 규범", "2026-08-01")
        norm("안 쓰인 규범", "2026-08-01")
        norm("새 규범", "2026-12-01")
        norm("낡은 규범", "2026-08-01", "superseded_by: 쓰인 규범\n")
        today = lint.datetime.date(2026, 12, 10)
        # 빈 줄, 앞뒤 공백, norms/에 없는 이름은 무시하고, 자모가 풀린 이름은 조합형으로 맞춰 견준다.
        used = {"", "  ", unicodedata.normalize("NFD", " 쓰인 규범.md "), "runs/app--42.md"}
        self.assertEqual(
            lint.unused_norms(self.root, used, today, 90),
            ["norms/안 쓰인 규범.md: 지난 90일의 사용 기록에 없습니다 (승인 2026-08-01). 제목을 일감 글에 나올 낱말로 바꾸거나 superseded_by로 대체 표시를 하세요"],
        )
        # 승인한 지 기간이 안 된 규범은 적지 않는다. 승인한 지 꼭 기간만큼 지난 날부터 적는다.
        self.assertEqual(len(lint.unused_norms(self.root, set(), lint.datetime.date(2026, 10, 30), 90)), 2)
        self.assertEqual(len(lint.unused_norms(self.root, set(), lint.datetime.date(2026, 10, 29), 90)), 0)
        self.assertEqual(len(lint.unused_norms(self.root, set(), today, 9)), 3)
        self.assertEqual(lint.unused_norms(self.root, {"쓰인 규범.md", "안 쓰인 규범.md"}, today, 90), [])
        # 명령줄: 파일이나 표준 입력(-)에서 이름을 읽는다.
        listed = self.root / "used.txt"
        listed.write_text("쓰인 규범.md\n안 쓰인 규범.md\n새 규범.md\n", encoding="utf-8")
        self.assertEqual(lint.main(["--root", str(self.root), "--unused-norms", str(listed)]), 0)
        listed.write_text("쓰인 규범.md\n", encoding="utf-8")
        self.assertEqual(lint.main(["--root", str(self.root), "--unused-norms", str(listed), "--since-days", "1"]), 1)
        with mock.patch("sys.stdin", io.StringIO("쓰인 규범.md\n안 쓰인 규범.md\n새 규범.md\n")):
            self.assertEqual(lint.main(["--root", str(self.root), "--unused-norms", "-"]), 0)
        with mock.patch("sys.stdin", io.StringIO("")):
            self.assertEqual(lint.main(["--root", str(self.root), "--unused-norms", "-"]), 1)

    def test_co_trigger_lists_norms_that_enter_the_same_tasks(self):
        def norm(title, extra=""):
            text = NORM.format(title=title, sources="wiki/가.md", body="- 배포 전에 검증 결과를 남긴다.\n" * 10)
            self.write(f"norms/{title}.md", text.replace("---\n-", f"{extra}---\n-", 1))

        def section(title):
            # software-factory가 문맥에 붙이는 모양: `## 파일 이름`, 빈 줄, 파일 전체, 빈 줄
            text = (self.root / f"norms/{title}.md").read_text(encoding="utf-8").strip()
            return len(f"## {title}.md\n\n{text}\n\n".encode("utf-8"))

        norm("배포")
        norm("검토")
        self.assertEqual(lint.co_trigger(self.root, 8000), [])
        self.assertEqual(lint.main(["--root", str(self.root), "--co-trigger"]), 0)
        norm("배포 절차")
        norm("API")
        norm("api 한도")
        self.assertEqual(
            lint.co_trigger(self.root, 8000),
            [
                "norms/api 한도.md: 제목에 규범 「API」의 제목이 들어 있어 이 규범이 들어가는 일감에는 norms/API.md도 함께 들어갑니다",
                "norms/배포 절차.md: 제목에 규범 「배포」의 제목이 들어 있어 이 규범이 들어가는 일감에는 norms/배포.md도 함께 들어갑니다",
            ],
        )
        # 함께 들어가는 묶음의 합이 예산을 넘으면 하나는 빠진다. 크기는 팩토리가 붙이는 머리줄까지 센다.
        norm("배포 절차 점검")
        total = section("배포 절차 점검") + section("배포") + section("배포 절차")
        found = lint.co_trigger(self.root, total - 1)
        self.assertIn(f"norms/배포 절차 점검.md: 이 규범이 들어가는 일감에 함께 들어가는 규범(norms/배포.md, norms/배포 절차.md)과 합이 {total}바이트입니다 (예산 {total - 1}바이트). software-factory가 이름순으로 담다가 넘는 규범을 지시에서 뺍니다", found)
        self.assertFalse(any("합이" in line for line in lint.co_trigger(self.root, total)))
        self.assertEqual(lint.main(["--root", str(self.root), "--co-trigger", "--max-bytes", str(total - 1)]), 1)
        # 대체된 규범과 두 글자 미만 제목은 팩토리가 넣지 않으므로 보지 않는다.
        for title in ("배포 절차", "배포 절차 점검", "API", "api 한도"):
            (self.root / f"norms/{title}.md").unlink()
        norm("배포 절차", "superseded_by: 배포\n")
        norm("배")
        self.assertEqual(lint.co_trigger(self.root, 10), [])

    def test_co_trigger_lowercases_like_go(self):
        # 팩토리는 Go strings.ToLower로 글자마다 소문자로 바꾼다. İ는 i가 되고 낱말 끝 Σ도 σ가 된다.
        # software-factory Memory.Context로 확인: 일감 「İzmir 배포 작업」에 izmir.md와 İzmir 배포.md가 함께 들어간다.
        for short_title, long_title in (("izmir", "İzmir 배포"), ("ΟΔΟΣ", "οδοσ 배포")):
            for title in (short_title, long_title):
                self.write(f"norms/{title}.md", NORM.format(title=title, sources="wiki/가.md", body="본문"))
            self.assertEqual(
                lint.co_trigger(self.root, 8000),
                [f"norms/{long_title}.md: 제목에 규범 「{short_title}」의 제목이 들어 있어 이 규범이 들어가는 일감에는 norms/{short_title}.md도 함께 들어갑니다"],
            )
            for title in (short_title, long_title):
                (self.root / f"norms/{title}.md").unlink()
        self.assertEqual(lint.go_lower("İzmir ΟΔΟΣ API"), "izmir οδοσ api")

    def test_co_trigger_trims_like_go(self):
        # 팩토리는 Go strings.TrimSpace로 파일 앞뒤의 공백(유니코드 White_Space)만 지운다. \x1c는 남기고 \u3000은 지운다.
        self.write("norms/배포 절차.md", NORM.format(title="배포 절차", sources="wiki/가.md", body="본문"))
        self.write("norms/배포.md", NORM.format(title="배포", sources="wiki/가.md", body="본문\n\x1c\n\u3000"))
        total = sum(
            len(f"## {title}.md\n\n{text}\n\n".encode("utf-8"))
            for title, text in (
                ("배포 절차", NORM.format(title="배포 절차", sources="wiki/가.md", body="본문").rstrip("\n")),
                ("배포", NORM.format(title="배포", sources="wiki/가.md", body="본문\n\x1c").rstrip("\n")),
            )
        )
        self.assertTrue(any(f"합이 {total}바이트입니다" in line for line in lint.co_trigger(self.root, total - 1)))
        self.assertFalse(any("합이" in line for line in lint.co_trigger(self.root, total)))

    def test_co_trigger_reports_composed_titles(self):
        # 파일 이름의 자모가 풀려 있어도(NFD) 제목은 조합형으로 적는다. 구조 검사는 이름을 따로 알린다.
        for title in ("배포", "배포 절차"):
            self.write(unicodedata.normalize("NFD", f"norms/{title}.md"), NORM.format(title=title, sources="wiki/가.md", body="본문"))
        self.assertEqual(
            lint.co_trigger(self.root, 8000),
            ["norms/배포 절차.md: 제목에 규범 「배포」의 제목이 들어 있어 이 규범이 들어가는 일감에는 norms/배포.md도 함께 들어갑니다"],
        )

    def test_co_trigger_budget_zero_or_less_is_unlimited(self):
        # 팩토리는 MaxBytes > 0일 때만 상한을 건다. 0 이하는 무제한이라 예산 줄을 내지 않는다.
        for title in ("배포", "배포 절차"):
            self.write(f"norms/{title}.md", NORM.format(title=title, sources="wiki/가.md", body="본문"))
        pair = "norms/배포 절차.md: 제목에 규범 「배포」의 제목이 들어 있어 이 규범이 들어가는 일감에는 norms/배포.md도 함께 들어갑니다"
        for budget in (0, -1):
            self.assertEqual(lint.co_trigger(self.root, budget), [pair])
        self.assertEqual(len(lint.co_trigger(self.root, 1)), 2)

    def test_norm_effect_compares_runs_with_and_without_the_norm(self):
        self.write("norms/배포 절차.md", NORM.format(title="배포 절차", sources="wiki/가.md", body="본문"))
        self.write("norms/코드 리뷰.md", NORM.format(title="코드 리뷰", sources="wiki/가.md", body="본문"))
        # 열 순서와 남는 열은 상관없다. norms/에 없는 이름(runs/)은 세지 않는다.
        rows = ["run_id\toutcome\tpage\tattempts\tdropped"]
        rows += [f"r{i}\t{'published' if i < 5 else 'failed'}\t배포 절차.md\t{1 if i < 3 else 2}\t0" for i in range(6)]
        rows += [f"s{i}\t{'published' if i < 2 else 'escalated'}\t배포 절차.md\t3\t1" for i in range(5)]
        rows += ["t1\tpublished\t코드 리뷰.md\t1\t0", "t2\tfailed\t코드 리뷰.md\t2\t1", "t3\tpublished\truns/T-1.md\t1\t0", ""]
        report, problems = lint.norm_effect(self.root, "\n".join(rows), "runs.tsv")
        self.assertEqual(problems, [])
        self.assertEqual(
            report,
            [
                "norms/배포 절차.md: 들어간 실행 6건 published 83% 평균 시도 1.5, 빠진 실행 5건 published 40% 평균 시도 3.0 (승인 2026-12-08)",
                "norms/코드 리뷰.md: 판단 불가 (들어간 실행 1건, 빠진 실행 1건. 각 5건 이상일 때만 비교합니다) (승인 2026-12-08)",
            ],
        )
        # 읽지 못한 행이 있으면 표 없이 줄 번호와 사유만 낸다.
        report, problems = lint.norm_effect(self.root, "page\tdropped\toutcome\tattempts\n배포 절차.md\t2\tpublished\t1\n배포 절차.md\t0\tfailed\t0\n배포 절차.md\t0\n", "runs.tsv")
        self.assertEqual(report, [])
        self.assertEqual(
            problems,
            [
                "runs.tsv:2: dropped는 0이나 1이어야 합니다: '2'",
                "runs.tsv:3: attempts는 1 이상의 정수여야 합니다: '0'",
                "runs.tsv:4: 열이 2개입니다. 머리줄은 4개입니다",
            ],
        )
        self.assertEqual(lint.norm_effect(self.root, "page\tdropped\n", "-")[1], ["-:1: 머리줄에 outcome, attempts 열이 없습니다"])
        # 명령줄: 입력이 읽히면 표를 내고 0, 아니면 1. -는 표준 입력.
        listed = self.root / "runs.tsv"
        listed.write_text("\n".join(rows), encoding="utf-8")
        self.assertEqual(lint.main(["--root", str(self.root), "--norm-effect", str(listed)]), 0)
        with mock.patch("sys.stdin", io.StringIO("page\tdropped\n")):
            self.assertEqual(lint.main(["--root", str(self.root), "--norm-effect", "-"]), 1)

    def test_norm_effect_needs_enough_runs_on_both_sides(self):
        # 한쪽이라도 5건이 안 되면 판단 불가다. page의 풀린 자모(NFD)는 조합형으로 맞춰 견준다.
        self.write("norms/배포 절차.md", NORM.format(title="배포 절차", sources="wiki/가.md", body="본문"))
        page = unicodedata.normalize("NFD", "배포 절차.md")
        for used, dropped in ((6, 2), (2, 6)):
            rows = ["page\tdropped\toutcome\tattempts"]
            rows += [f"{page}\t0\tpublished\t1"] * used + [f"{page}\t1\tfailed\t1"] * dropped
            self.assertEqual(
                lint.norm_effect(self.root, "\n".join(rows), "runs.tsv"),
                ([f"norms/배포 절차.md: 판단 불가 (들어간 실행 {used}건, 빠진 실행 {dropped}건. 각 5건 이상일 때만 비교합니다) (승인 2026-12-08)"], []),
            )

    def test_norm_effect_rounds_half_up(self):
        # 정수 퍼센트는 사사오입한다. 8건 중 1건은 12.5%라 13%, 8건 중 5건은 62.5%라 63%다.
        self.write("norms/배포 절차.md", NORM.format(title="배포 절차", sources="wiki/가.md", body="본문"))
        rows = ["page\tdropped\toutcome\tattempts"]
        rows += [f"배포 절차.md\t0\t{'published' if i < 1 else 'failed'}\t1" for i in range(8)]
        rows += [f"배포 절차.md\t1\t{'published' if i < 5 else 'failed'}\t1" for i in range(8)]
        self.assertEqual(
            lint.norm_effect(self.root, "\n".join(rows), "runs.tsv"),
            (["norms/배포 절차.md: 들어간 실행 8건 published 13% 평균 시도 1.0, 빠진 실행 8건 published 63% 평균 시도 1.0 (승인 2026-12-08)"], []),
        )

    def test_norm_effect_reads_bom_and_padded_header(self):
        # 표 도구가 저장한 TSV는 BOM이 붙거나 머리줄 칸에 공백이 남을 수 있다.
        self.write("norms/배포 절차.md", NORM.format(title="배포 절차", sources="wiki/가.md", body="본문"))
        body = "".join(f"배포 절차.md\t0\tpublished\t1\n" for _ in range(2))
        expected = (["norms/배포 절차.md: 판단 불가 (들어간 실행 2건, 빠진 실행 0건. 각 5건 이상일 때만 비교합니다) (승인 2026-12-08)"], [])
        for header in ("\ufeffpage\tdropped\toutcome\tattempts\n", "page \t dropped\toutcome\tattempts \n"):
            self.assertEqual(lint.norm_effect(self.root, header + body, "runs.tsv"), expected)
        listed = self.root / "runs.tsv"
        listed.write_text("page\tdropped\toutcome\tattempts\n" + body, encoding="utf-8-sig")
        self.assertEqual(lint.main(["--root", str(self.root), "--norm-effect", str(listed)]), 0)

    def test_norm_effect_rejects_unknown_outcome(self):
        # 팩토리의 실행 결과 값이 아닌 outcome은 실패로 세지 않고 읽지 못한 행으로 알린다. 좋은 행이 있어도 표를 내지 않는다.
        self.write("norms/배포 절차.md", NORM.format(title="배포 절차", sources="wiki/가.md", body="본문"))
        rows = ["page\tdropped\toutcome\tattempts"]
        rows += [f"배포 절차.md\t{d}\t{o}\t1" for d in "01" for o in ("published", "skipped", "waiting", "no_change", "escalated", "blocked", "failed", "interrupted")]
        self.assertEqual(lint.norm_effect(self.root, "\n".join(rows), "runs.tsv")[1], [])
        rows += ["배포 절차.md\t1\tPublished\t1", "배포 절차.md\t1\tpublish\t1"]
        self.assertEqual(
            lint.norm_effect(self.root, "\n".join(rows), "runs.tsv"),
            (
                [],
                [
                    "runs.tsv:18: outcome은 published, skipped, waiting, no_change, escalated, blocked, failed, interrupted 가운데 하나여야 합니다: 'Published'",
                    "runs.tsv:19: outcome은 published, skipped, waiting, no_change, escalated, blocked, failed, interrupted 가운데 하나여야 합니다: 'publish'",
                ],
            ),
        )

    def test_overdue_lists_pages_past_their_review_date(self):
        def page(path, template, title, review, extra=""):
            text = template.format(title=title, sources="raw/2026-12-08-a.md", body="본문")
            self.write(path, text.replace("updated:", f"review_after: {review}\n{extra}updated:", 1))

        page("wiki/가.md", PAGE, "가", "2026-12-10")
        page("norms/규칙.md", NORM, "규칙", "2027-03-01")
        page("wiki/나.md", PAGE, "나", "2026-01-01", "superseded_by: 가\n")
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[나]]\n- [[규칙]]\n")
        # review_after는 선택 키이고 다른 날짜 키처럼 검사한다.
        self.assertEqual(self.problems(), [])
        today = lint.datetime.date(2026, 12, 10)
        self.assertEqual(lint.overdue(self.root, lint.datetime.date(2026, 12, 9)), [])
        self.assertEqual(
            lint.overdue(self.root, today),
            ["wiki/가.md: 재확인 기한(2026-12-10)이 지났습니다. 원본과 바깥 사정이 바뀌었는지 다시 확인하고 review_after를 새 날짜로 고치세요"],
        )
        self.assertEqual(len(lint.overdue(self.root, lint.datetime.date(2027, 3, 1))), 2)
        page("wiki/가.md", PAGE, "가", "2026-02-30")
        self.assertProblem("wiki/가.md: review_after가 달력에 없는 날짜입니다")
        self.assertEqual(lint.overdue(self.root, today), [])
        # 명령줄은 오늘 날짜로 본다.
        page("wiki/가.md", PAGE, "가", "2000-01-01")
        self.assertEqual(lint.main(["--root", str(self.root), "--overdue"]), 1)
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="본문"))
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="raw/2026-12-08-a.md", body="본문"))
        self.assertEqual(lint.main(["--root", str(self.root), "--overdue"]), 0)

    def test_overdue_reads_only_yyyy_mm_dd(self):
        # 구조 검사가 거절하는 날짜 모양(20261201, 2026-W49-1)은 기한으로 세지 않는다. 파이썬 3.11부터 fromisoformat은 둘 다 읽는다.
        for review in ("20261201", "2026-W49-1"):
            self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="본문").replace("updated:", f"review_after: {review}\nupdated:", 1))
            self.assertProblem(f"wiki/가.md: review_after는 YYYY-MM-DD여야 합니다: '{review}'")
            self.assertEqual(lint.overdue(self.root, lint.datetime.date(2026, 12, 10)), [])

    def test_weak_norms_lists_norms_resting_only_on_weakly_read_sources(self):
        self.write("raw/2026-12-08-b.md", "다른 원본")
        lint.add_raw(self.root)
        self.write("wiki/나.md", PAGE.format(title="나", sources="raw/2026-12-08-b.md", body="본문"))
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md, raw/2026-12-08-b.md", body="본문"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[나]]\n- [[규칙]]\n")
        # 표가 없으면 아무것도 적지 않는다.
        self.assertEqual(lint.weak_norms(self.root), [])
        self.assertEqual(lint.main(["--root", str(self.root), "--weak-norms"]), 0)
        # 근거 사슬 끝(wiki/가.md의 근거와 규범이 직접 적은 원본)이 모두 약할 때만 적는다.
        self.write("raw-reading.txt", "# 원본마다 읽은 방식\nraw/2026-12-08-a.md -> 초록만\n")
        self.assertEqual(lint.weak_norms(self.root), [])
        self.write("raw-reading.txt", "raw/2026-12-08-a.md -> 초록만\nraw/2026-12-08-b.md -> 요약 경유\n")
        self.assertEqual(lint.weak_norms(self.root), [])
        self.write("raw-reading.txt", "raw/2026-12-08-a.md -> 초록만\n\nraw/2026-12-08-b.md -> 2차\n")
        self.assertEqual(
            lint.weak_norms(self.root),
            ["norms/규칙.md: 근거 원본이 모두 약한 방식으로 읽은 것입니다 (raw/2026-12-08-a.md 초록만, raw/2026-12-08-b.md 2차). 원문을 읽은 원본을 근거에 더하거나 규범을 다시 보세요"],
        )
        self.assertEqual(lint.main(["--root", str(self.root), "--weak-norms"]), 1)
        # 표는 원본 밖에 있어 구조 검사가 원본으로 세지 않는다.
        self.assertEqual(self.problems(), [])
        # 대체된 규범은 문맥에 들어가지 않으므로 보지 않는다.
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="[[새 규칙]]").replace("---\n[[", "superseded_by: 새 규칙\n---\n[[", 1))
        self.write("norms/새 규칙.md", NORM.format(title="새 규칙", sources="wiki/가.md", body="본문"))
        self.assertEqual([line.split(":")[0] for line in lint.weak_norms(self.root)], ["norms/새 규칙.md"])
        # 표의 잘못된 줄은 줄 번호와 함께 적는다.
        self.write("raw-reading.txt", "raw/2026-12-08-a.md -> 직독\n화살표 없는 줄\nraw/2026-12-08-b.md -> 대충\nraw/2026-12-08-c.md -> 직독\nraw/2026-12-08-a.md -> 초록만\n")
        self.assertEqual(
            lint.weak_norms(self.root),
            [
                "raw-reading.txt: 2번째 줄이 `raw/파일.md -> 읽은 방식` 모양이 아닙니다: '화살표 없는 줄'",
                "raw-reading.txt: 3번째 줄의 읽은 방식 '대충'은 직독, 요약 경유, 초록만, 검색 발췌, 2차 가운데 하나여야 합니다",
                "raw-reading.txt: 4번째 줄의 원본 raw/2026-12-08-c.md가 없습니다",
                "raw-reading.txt: 5번째 줄의 원본 raw/2026-12-08-a.md는 1번째 줄에 이미 있습니다. 한 줄만 남기세요",
            ],
        )

    def test_weak_norms_skips_norms_with_unread_wiki_sources(self):
        # 근거 관찰 페이지의 근거 원본을 알 수 없으면 그 규범이 약한지 모른다. 모르는 것을 약한 것으로 세지 않는다.
        self.write("raw/2026-12-08-b.md", "다른 원본")
        lint.add_raw(self.root)
        self.write("raw-reading.txt", "raw/2026-12-08-a.md -> 초록만\nraw/2026-12-08-b.md -> 2차\n")
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md, raw/2026-12-08-b.md", body="본문"))
        self.assertEqual(len(lint.weak_norms(self.root)), 1)
        for page in (
            "---\ntitle: 가\nupdated: 2026-12-08\n---\n본문\n",  # sources 없음
            PAGE.format(title="가", sources="", body="본문"),  # sources 비어 있음
            "본문만\n",  # 머리말 없음
        ):
            self.write("wiki/가.md", page)
            self.assertEqual(lint.weak_norms(self.root), [], page)
        (self.root / "wiki/가.md").unlink()
        self.assertEqual(lint.weak_norms(self.root), [])
        # 근거가 하나도 없는 규범도 약하다고 적지 않는다.
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="", body="본문"))
        self.assertEqual(lint.weak_norms(self.root), [])

    def test_conflicts_lists_open_conflicts_and_norms_resting_on_them(self):
        body = (
            "## 확인된 것\n\n- 확인한 것\n\n## 어긋나는 것\n\n- 첫 원본은 셋, 둘째 원본은 넷이라고 했다.\n  - 들여쓴 줄은 앞 항목의 일부\n"
            "- " + "가" * 81 + "\n```\n## 어긋나는 것\n- 코드 블록 안\n```\n\n## 규범 후보\n\n- 후보\n"
        )
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body=body))
        self.write("wiki/나.md", PAGE.format(title="나", sources="raw/2026-12-08-a.md", body="## 어긋나는 것\n\n- 대체된 페이지의 항목").replace("updated:", "superseded_by: 가\nupdated:", 1))
        pages, norms = lint.conflicts(self.root)
        self.assertEqual(
            pages,
            ["wiki/가.md: 어긋나는 것: 첫 원본은 셋, 둘째 원본은 넷이라고 했다.", "wiki/가.md: 어긋나는 것: " + "가" * 80 + "…"],
        )
        self.assertEqual(norms, [])
        # 어긋남은 관찰 페이지의 정상 상태라 목록만으로는 0으로 끝난다.
        self.assertEqual(lint.main(["--root", str(self.root), "--conflicts"]), 0)
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="본문"))
        self.write("norms/옛 규칙.md", NORM.format(title="옛 규칙", sources="wiki/가.md", body="본문").replace("updated:", "superseded_by: 규칙\nupdated:", 1))
        self.assertEqual(
            lint.conflicts(self.root)[1],
            ["norms/규칙.md: 근거 wiki/가.md에 어긋나는 것 2건이 열려 있습니다. 규범이 어느 쪽을 따르는지 사람이 확인하세요"],
        )
        self.assertEqual(lint.main(["--root", str(self.root), "--conflicts"]), 1)
        self.assertEqual(lint.section_items(body, "규범 후보"), ["후보"])

    def test_candidates_groups_similar_norm_candidates_across_pages(self):
        self.write("raw/2026-12-08-b.md", "다른 원본")
        lint.add_raw(self.root)

        def page(title, source, *items, extra=""):
            body = "## 규범 후보\n\n" + "".join(f"- {item}\n" for item in items)
            self.write(f"wiki/{title}.md", PAGE.format(title=title, sources=source, body=body).replace("updated:", f"{extra}updated:", 1))

        page("가", "raw/2026-12-08-a.md", "검증을 돌리지 못한 단계는 통과로 적지 않고 돌리지 못했다고 적는다.", "원본에 비밀값을 넣지 않는다.")
        page("나", "raw/2026-12-08-b.md", "돌리지 못한 검증은 통과로 적지 않는다.", "푸시와 PR 생성은 에이전트 바깥의 코드가 한다.")
        page("다", "raw/2026-12-08-a.md, raw/2026-12-08-b.md", "원본에 토큰과 비밀값을 넣지 않는다.")
        page("라", "raw/2026-12-08-b.md", "원본에 비밀값을 넣지 않는다.", extra="superseded_by: 가\n")
        ready, rest = lint.candidates(self.root)
        self.assertEqual(
            ready,
            ["wiki/가.md, wiki/나.md: 비슷한 규범 후보 2건이 서로 다른 원본에서 나왔습니다. 규범으로 올릴지 사람이 보세요: 검증을 돌리지 못한 단계는 통과로 적지 않고 돌리지 못했다고 적는다."],
        )
        # 근거 원본이 겹치는 두 페이지는 같은 원본을 나눠 요약한 것일 수 있어 두 번으로 세지 않는다. 대체된 페이지는 보지 않는다.
        self.assertEqual(rest, ["wiki/가.md, wiki/다.md: 비슷한 규범 후보 2건. 근거 원본이 겹쳐 서로 다른 원본으로 세지 않습니다: 원본에 비밀값을 넣지 않는다."])
        self.assertEqual(lint.main(["--root", str(self.root), "--candidates"]), 1)
        # 같은 페이지 안의 후보끼리는 묶지 않는다.
        page("나", "raw/2026-12-08-b.md", "푸시와 PR 생성은 에이전트 바깥의 코드가 한다.")
        page("가", "raw/2026-12-08-a.md", "검증을 돌리지 못한 단계는 통과로 적지 않고 돌리지 못했다고 적는다.", "돌리지 못한 검증은 통과로 적지 않는다.")
        self.assertEqual(lint.candidates(self.root), ([], []))
        self.assertEqual(lint.main(["--root", str(self.root), "--candidates"]), 0)

    def test_conflicts_keeps_items_of_exactly_80_characters(self):
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="## 어긋나는 것\n\n- " + "가" * 80))
        self.assertEqual(lint.conflicts(self.root)[0], ["wiki/가.md: 어긋나는 것: " + "가" * 80])

    def test_candidates_boundaries(self):
        self.write("raw/2026-12-08-b.md", "다른 원본")
        lint.add_raw(self.root)

        def page(title, source, item):
            self.write(f"wiki/{title}.md", PAGE.format(title=title, sources=source, body=f"## 규범 후보\n\n- {item}\n"))

        # 2글자 조각 겹침이 기준값(0.25)과 같으면 묶는다: 가나다라마바와 가나다사아자는 조각 8개 가운데 2개가 같다.
        page("가", "raw/2026-12-08-a.md", "가나다라마바")
        page("나", "raw/2026-12-08-b.md", "가나다사아자")
        self.assertEqual(len(lint.candidates(self.root)[0]), 1)
        # 대소문자만 다른 후보는 같은 후보다.
        page("가", "raw/2026-12-08-a.md", "DEPLOY GATE")
        page("나", "raw/2026-12-08-b.md", "deploy gate")
        self.assertEqual(len(lint.candidates(self.root)[0]), 1)
        # 세 페이지 묶음은 어느 두 페이지의 근거가 겹치지 않으면 서로 다른 원본에서 나온 것이다.
        page("나", "raw/2026-12-08-a.md", "DEPLOY GATE")
        page("다", "raw/2026-12-08-b.md", "DEPLOY GATE")
        self.assertEqual(
            lint.candidates(self.root),
            (["wiki/가.md, wiki/나.md, wiki/다.md: 비슷한 규범 후보 3건이 서로 다른 원본에서 나왔습니다. 규범으로 올릴지 사람이 보세요: DEPLOY GATE"], []),
        )

    def test_similar_pages_body_boundary(self):
        # 3글자 조각 겹침이 기준값(0.3)과 같으면 적는다: 두 본문의 조각 10개 가운데 3개가 같다.
        self.write("wiki/알파.md", PAGE.format(title="알파", sources="raw/2026-12-08-a.md", body="abcdefgh"))
        self.write("wiki/베타.md", PAGE.format(title="베타", sources="raw/2026-12-08-a.md", body="abcdexyzw"))
        self.assertEqual(
            lint.similar_pages(self.root),
            ["wiki/베타.md: wiki/알파.md와 본문이 비슷합니다 (3글자 조각 겹침 0.30). 한 주제면 합치거나 superseded_by로 대체 표시를 하세요"],
        )

    def test_compression_lists_pages_longer_than_their_sources(self):
        # 원본 raw/2026-12-08-a.md는 「원본」 6바이트다. 파일 전체의 바이트로 센다.
        self.write("raw/2026-12-08-b.md", "가" * 100)
        lint.add_raw(self.root)
        self.write("wiki/나.md", PAGE.format(title="나", sources="raw/2026-12-08-a.md, raw/2026-12-08-b.md", body="짧은 요약"))
        self.write("wiki/다.md", PAGE.format(title="다", sources="raw/2026-12-08-b.md", body="대체된 페이지").replace("updated:", "superseded_by: 나\nupdated:", 1))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[나]]\n- [[다]]\n")
        size = {name: len((self.root / f"wiki/{name}.md").read_bytes()) for name in ("가", "나")}
        over, total = lint.compression(self.root)
        self.assertEqual(over, [f"wiki/가.md: 페이지가 {size['가']}바이트로 근거 원본 합(6바이트)보다 큽니다 (비율 {size['가'] / 6:.2f}). 요약이 원본보다 길면 줄이세요"])
        # 전체 합에서는 두 페이지가 함께 쓴 원본을 한 번만 센다. 대체된 페이지는 보지 않는다.
        pages = size["가"] + size["나"]
        self.assertEqual(total, f"wiki/: 관찰 페이지 2개 합 {pages}바이트, 근거 원본 2개 합 306바이트 (비율 {pages / 306:.2f})")
        self.assertEqual(lint.main(["--root", str(self.root), "--compression"]), 1)
        # 구조 검사는 그대로 통과한다. 경고 전용이다.
        self.assertEqual(self.problems(), [])
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-b.md", body="요약"))
        self.assertEqual(lint.compression(self.root)[0], [])
        self.assertEqual(lint.main(["--root", str(self.root), "--compression"]), 0)

    def test_compression_skips_missing_and_empty_sources(self):
        # 없는 근거와 0바이트 근거는 비율의 분모가 되지 못해 셈에서 뺀다. 모두 그런 페이지는 건너뛴다.
        self.write("raw/2026-12-08-e.md", "")
        lint.add_raw(self.root)
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-e.md", body="본문"))
        self.assertEqual(lint.compression(self.root), ([], "wiki/: 관찰 페이지 0개 합 0바이트, 근거 원본 0개 합 0바이트 (비율 0.00)"))
        self.assertEqual(lint.main(["--root", str(self.root), "--compression"]), 0)
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md, raw/2026-12-08-e.md, raw/없음.md", body="본문"))
        size = len((self.root / "wiki/가.md").read_bytes())
        self.assertEqual(
            lint.compression(self.root),
            (
                [f"wiki/가.md: 페이지가 {size}바이트로 근거 원본 합(6바이트)보다 큽니다 (비율 {size / 6:.2f}). 요약이 원본보다 길면 줄이세요"],
                f"wiki/: 관찰 페이지 1개 합 {size}바이트, 근거 원본 1개 합 6바이트 (비율 {size / 6:.2f})",
            ),
        )
        # 페이지가 근거 원본 합과 같으면 넘지 않은 것이다.
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-c.md", body="본문"))
        size = len((self.root / "wiki/가.md").read_bytes())
        self.write("raw/2026-12-08-c.md", "x" * size)
        self.assertEqual(lint.compression(self.root)[0], [])
        self.write("raw/2026-12-08-c.md", "x" * (size - 1))
        self.assertEqual(len(lint.compression(self.root)[0]), 1)

    def test_orphans_lists_pages_without_inbound_links(self):
        # 목차만 가리키는 페이지는 고아다.
        self.assertEqual(lint.orphans(self.root), ["wiki/가.md: 목차 말고 이 페이지를 가리키는 페이지가 없습니다. 관련 페이지에서 [[가]]로 잇거나 superseded_by로 대체 표시를 하세요"])
        self.assertEqual(lint.main(["--root", str(self.root), "--orphans"]), 1)
        page = "---\ntitle: {title}\nsources: [raw/2026-12-08-a.md]\nupdated: 2026-12-08\n{extra}---\n{body}\n"
        self.write("wiki/가.md", page.format(title="가", extra="", body="자기 자신 [[가]]\n```\n[[나]]\n```"))
        self.write("wiki/나.md", page.format(title="나", extra="", body="[[다]]"))
        self.write("wiki/다.md", page.format(title="다", extra="", body="[[나]]"))
        self.write("wiki/옛.md", page.format(title="옛", extra="superseded_by: 다\n", body="[[가]]"))
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/나.md", body="본문"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[나]]\n- [[다]]\n- [[옛]]\n- [[규칙]]\n")
        self.assertEqual(self.problems(), [])
        # 자기 링크, 코드 블록 안의 링크, 대체된 페이지의 링크는 세지 않는다. 규범과 대체된 페이지는 목록에 나오지 않는다.
        self.assertEqual([line.split(":")[0] for line in lint.orphans(self.root)], ["wiki/가.md"])
        # 규범의 본문 링크는 센다.
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/나.md", body="[[가]]"))
        self.assertEqual(lint.orphans(self.root), [])
        self.assertEqual(lint.main(["--root", str(self.root), "--orphans"]), 0)
        # 대체된 규범의 링크는 세지 않는다.
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/나.md", body="[[가]]").replace("---\n[[가]]", "superseded_by: 다\n---\n[[가]]"))
        self.assertEqual([line.split(":")[0] for line in lint.orphans(self.root)], ["wiki/가.md"])

    def test_index_with_frontmatter_is_not_a_page(self):
        # 구조 검사는 목차를 경로로 빼고 머리말을 따지지 않는다. 점검들도 머리말과 상관없이 목차를 페이지로 세지 않는다.
        index = "---\ntitle: index\nsources: [raw/2026-12-08-a.md]\nupdated: 2026-12-08\n{extra}---\n# 목차\n- [[가]]\n"
        self.write("wiki/index.md", index.format(extra=""))
        self.write("raw/2026-12-09-새.md", "index를 다시 봤다")
        lint.add_raw(self.root)
        self.assertEqual(self.problems(), [])
        self.assertEqual([line.split(":")[0] for line in lint.orphans(self.root)], ["wiki/가.md"])
        self.assertEqual([line.split(":")[0] for line in lint.cold(self.root, lint.datetime.date(2026, 12, 18), 10)], ["wiki/가.md"])
        self.assertEqual(lint.newer_sources(self.root), [])
        self.assertTrue(lint.compression(self.root)[1].startswith("wiki/: 관찰 페이지 1개"))
        self.write("wiki/index.md", index.format(extra="superseded_by: 가\n"))
        self.assertEqual(self.problems(), [])
        self.assertEqual(lint.superseded(self.root), ([], []))

    def test_cold_lists_old_unused_pages(self):
        page = "---\ntitle: {title}\nsources: [raw/2026-12-08-a.md]\nupdated: {updated}\n---\n{body}\n"
        self.write("wiki/가.md", page.format(title="가", updated="2026-12-08", body="본문"))
        self.write("wiki/나.md", page.format(title="나", updated="2026-12-09", body="본문"))
        self.write("wiki/다.md", page.format(title="다", updated="2026-12-08", body="[[라]]"))
        self.write("wiki/라.md", page.format(title="라", updated="2026-12-08", body="본문"))
        self.write("wiki/마.md", page.format(title="마", updated="2026-12-08", body="본문"))
        self.write("wiki/옛.md", page.format(title="옛", updated="2026-12-08", body="본문").replace("---\n본문", "superseded_by: 가\n---\n본문"))
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/마.md", body="본문"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[나]]\n- [[다]]\n- [[라]]\n- [[마]]\n- [[옛]]\n- [[규칙]]\n")
        self.assertEqual(self.problems(), [])
        # 정확히 날수만큼 지난 페이지(가, 다)는 걸리고 하루 덜 지난 나는 걸리지 않는다.
        # 라는 다가 가리키고, 마는 규범이 근거로 삼고, 옛은 대체되어 빠진다.
        found = lint.cold(self.root, lint.datetime.date(2026, 12, 18), 10)
        self.assertEqual(found, [
            "wiki/가.md: 10일 이상 고치지 않았고(updated 2026-12-08) 목차 말고 가리키는 페이지도 근거로 삼은 규범도 없습니다. 아직 맞는지 보고 고치거나 superseded_by로 대체 표시를 하세요",
            "wiki/다.md: 10일 이상 고치지 않았고(updated 2026-12-08) 목차 말고 가리키는 페이지도 근거로 삼은 규범도 없습니다. 아직 맞는지 보고 고치거나 superseded_by로 대체 표시를 하세요",
        ])
        self.assertEqual(lint.cold(self.root, lint.datetime.date(2026, 12, 17), 10), [])
        # 대체된 규범의 근거는 세지 않는다.
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/마.md", body="본문").replace("---\n본문", "superseded_by: 다\n---\n본문"))
        self.assertIn("wiki/마.md", [line.split(":")[0] for line in lint.cold(self.root, lint.datetime.date(2026, 12, 18), 10)])
        # 명령줄: 기본 180일, 날수는 1 이상. 오늘에서 셈한 updated로 페이지 하나만 남긴다.
        for name in ("나", "다", "라", "마", "옛"):
            (self.root / "wiki" / f"{name}.md").unlink()
        (self.root / "norms" / "규칙.md").unlink()
        # main이 부르는 오늘도 같은 날로 고정한다. 테스트와 main이 따로 오늘을 구하면 그 사이 자정이 지날 때 하루 어긋난다.
        class Today(lint.datetime.date):
            @classmethod
            def today(cls):
                return cls(2026, 12, 18)

        today = Today.today()
        with mock.patch.object(lint.datetime, "date", Today):
            for days, code in ((180, 1), (179, 0)):
                updated = (today - lint.datetime.timedelta(days=days)).isoformat()
                self.write("wiki/가.md", page.format(title="가", updated=updated, body="본문"))
                self.assertEqual(lint.main(["--root", str(self.root), "--cold"]), code, days)
            self.assertEqual(lint.main(["--root", str(self.root), "--cold", "179"]), 1)
        for bad in ("0", "-1"):
            with mock.patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit) as raised:
                lint.main(["--root", str(self.root), "--cold", bad])
            self.assertEqual(raised.exception.code, 2)

    def test_newer_sources_lists_later_raw_mentioning_the_title(self):
        page = "---\ntitle: {title}\nsources: [{sources}]\nupdated: {updated}\n---\n본문\n"
        self.write("raw/2026-12-08-같은날.md", "DEPLOY NOTES와 운영 사례는 같은 날 들어왔다")
        self.write("raw/2026-12-09-새.md", "앞선 [[운영 사례]]와 DEPLOY NOTES를 다시 봤다")
        self.write("raw/2026-12-10-인용됨.md", "운영 사례를 고쳤다")
        self.write("raw/2026-12-10-무관.md", "다른 이야기")
        lint.add_raw(self.root)
        # 자모가 풀린 글로 저장된 원본도 조합형으로 견준다.
        self.write("raw/2026-12-11-풀린.md", unicodedata.normalize("NFD", "운영 사례 이야기"))
        self.write("wiki/운영 사례.md", page.format(title="운영 사례", sources="raw/2026-12-08-a.md, raw/2026-12-10-인용됨.md", updated="2026-12-10"))
        self.write("wiki/Deploy Notes.md", page.format(title="Deploy Notes", sources="raw/2026-12-08-a.md", updated="2026-12-08"))
        self.write("wiki/가.md", page.format(title="가", sources="raw/2026-12-08-a.md", updated="2026-12-08"))
        self.write("wiki/옛 사례.md", page.format(title="옛 사례", sources="raw/2026-12-08-a.md", updated="2026-12-08").replace("---\n본문", "superseded_by: 운영 사례\n---\n본문"))
        self.write("raw/2026-12-12-옛.md", "옛 사례 이야기, 가 이야기")
        (self.root / "raw" / "2026-12-13-그림.md").write_bytes(b"\xff\xfe")  # utf-8로 읽지 못하는 원본은 건너뛴다
        lint.add_raw(self.root)
        self.write("wiki/index.md", "# 목차\n- [[운영 사례]]\n- [[Deploy Notes]]\n- [[가]]\n- [[옛 사례]]\n")
        self.assertEqual(self.problems(), [])
        # 같은 날 원본, 이미 근거인 원본, 제목이 한 글자인 페이지, 대체된 페이지는 적지 않는다. 대소문자는 Go처럼 견준다.
        self.assertEqual(lint.newer_sources(self.root), [
            "wiki/Deploy Notes.md: 페이지보다 나중에 들어온 원본 raw/2026-12-09-새.md가 제목 「Deploy Notes」을 언급합니다 (updated 2026-12-08). 새 원본이 이 페이지의 내용을 바꾸는지 보고, 반영하면 sources와 updated를 고치세요",
            "wiki/운영 사례.md: 페이지보다 나중에 들어온 원본 raw/2026-12-11-풀린.md가 제목 「운영 사례」을 언급합니다 (updated 2026-12-10). 새 원본이 이 페이지의 내용을 바꾸는지 보고, 반영하면 sources와 updated를 고치세요",
        ])
        self.assertEqual(lint.main(["--root", str(self.root), "--newer-sources"]), 1)
        # 이미 근거인 원본은 페이지보다 나중이어도 적지 않는다. 구조 검사는 updated가 근거 날짜보다 이르다고 따로 알린다.
        self.write("wiki/운영 사례.md", page.format(title="운영 사례", sources="raw/2026-12-08-a.md, raw/2026-12-10-인용됨.md", updated="2026-12-09"))
        self.assertEqual([line.split(" (updated")[0] for line in lint.newer_sources(self.root) if line.startswith("wiki/운영 사례.md")], [
            "wiki/운영 사례.md: 페이지보다 나중에 들어온 원본 raw/2026-12-11-풀린.md가 제목 「운영 사례」을 언급합니다",
        ])
        # 날짜 모양이 아닌 updated는 건너뛴다.
        self.write("wiki/운영 사례.md", page.format(title="운영 사례", sources="raw/2026-12-08-a.md", updated="2026-12-1"))
        self.write("wiki/Deploy Notes.md", page.format(title="Deploy Notes", sources="raw/2026-12-08-a.md, raw/2026-12-09-새.md", updated="2026-12-09"))
        self.assertEqual(lint.newer_sources(self.root), [])
        self.assertEqual(lint.main(["--root", str(self.root), "--newer-sources"]), 0)

    def test_cold_and_newer_sources_skip_dates_off_the_calendar(self):
        # 달력에 없는 updated는 구조 검사가 알리고 점검들은 건너뛴다. fromisoformat으로 읽다 죽지 않는다.
        page = "---\ntitle: {title}\nsources: [raw/2026-12-08-a.md]\nupdated: {updated}\n---\n본문\n"
        self.write("wiki/운영 사례.md", page.format(title="운영 사례", updated="2026-02-30"))
        self.write("raw/2026-12-09-새.md", "운영 사례를 다시 봤다")
        lint.add_raw(self.root)
        self.assertEqual([line.split(":")[0] for line in lint.cold(self.root, lint.datetime.date(2026, 12, 18), 1)], ["wiki/가.md"])
        self.assertEqual(lint.newer_sources(self.root), [])

    def test_newer_sources_reads_only_raw_named_with_a_date(self):
        # 이름이 규칙과 다른 원본은 날짜를 읽을 수 없어 견주지 않는다. 구조 검사가 이름을 따로 알린다.
        self.write("wiki/운영 사례.md", PAGE.format(title="운영 사례", sources="raw/2026-12-08-a.md", body="본문"))
        self.write("raw/메모.md", "운영 사례 메모")
        self.write("raw/2026-13-01-없는-날.md", "운영 사례 메모")
        self.assertEqual(lint.newer_sources(self.root), [])

    def test_cold_accepts_one_day(self):
        self.assertEqual(lint.main(["--root", str(self.root), "--cold", "1"]), 1)

    def test_superseded_edge_cases(self):
        old = "---\ntitle: {title}\nsources: [raw/2026-12-08-a.md]\nupdated: 2026-12-08\nsuperseded_by: {by}\n---\n본문\n"
        # 자기 자신을 대신하는 페이지는 구조 검사가 알리고 여기서는 건너뛴다.
        self.write("wiki/스스로.md", old.format(title="스스로", by="스스로"))
        self.assertEqual(lint.superseded(self.root), ([], []))
        (self.root / "wiki" / "스스로.md").unlink()
        # 되짚는 링크가 빠진 줄은 대신하는 페이지의 경로순이다. 이력은 옛 페이지의 경로순이다.
        self.write("wiki/나중.md", PAGE.format(title="나중", sources="raw/2026-12-08-a.md", body="본문"))
        self.write("wiki/a옛.md", old.format(title="a옛", by="나중"))
        self.write("wiki/b옛.md", old.format(title="b옛", by="가"))
        history, missing = lint.superseded(self.root)
        self.assertEqual([line.split(":")[0] for line in history], ["wiki/a옛.md", "wiki/b옛.md"])
        self.assertEqual([line.split(":")[0] for line in missing], ["wiki/가.md", "wiki/나중.md"])
        # 제목이 겹치면 구조 검사처럼 wiki/의 페이지를 먼저 잡는다.
        self.write("norms/b옛.md", NORM.format(title="b옛", sources="wiki/가.md", body="본문"))
        self.assertProblem("norms/b옛.md: 제목이 wiki/b옛.md와 겹칩니다")
        self.assertEqual([line.split(":")[0] for line in lint.superseded(self.root)[0]], ["wiki/a옛.md", "wiki/b옛.md"])

    def test_superseded_lists_history_and_missing_back_links(self):
        self.assertEqual(lint.superseded(self.root), ([], []))
        self.assertEqual(lint.main(["--root", str(self.root), "--superseded"]), 0)
        old = "---\ntitle: {title}\nsources: [raw/2026-12-08-a.md]\nupdated: 2026-12-08\nsuperseded_by: {by}\n---\n본문\n"
        self.write("wiki/옛.md", old.format(title="옛", by="가"))
        self.write("wiki/낡은.md", old.format(title="낡은", by="가"))
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="경위는 [[낡은]]\n```\n[[옛]]\n```"))
        self.write("norms/옛 규칙.md", NORM.format(title="옛 규칙", sources="wiki/가.md", body="본문").replace("---\n본문", "superseded_by: 새 규칙\n---\n본문"))
        self.write("norms/새 규칙.md", NORM.format(title="새 규칙", sources="wiki/가.md", body="[[옛 규칙]]을 대신한다"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[옛]]\n- [[낡은]]\n- [[옛 규칙]]\n- [[새 규칙]]\n")
        self.assertEqual(self.problems(), [])
        history, missing = lint.superseded(self.root)
        self.assertEqual(history, [
            "norms/옛 규칙.md: norms/새 규칙.md가 대신합니다",
            "wiki/낡은.md: wiki/가.md가 대신합니다",
            "wiki/옛.md: wiki/가.md가 대신합니다",
        ])
        # 코드 블록 안의 링크는 가리키는 것으로 세지 않는다.
        self.assertEqual(missing, ["wiki/가.md: 대체한 페이지 [[옛]]을 본문에서 가리키지 않습니다. 무엇이 바뀌었는지 경위를 적으며 [[옛]]으로 이으세요"])
        self.assertEqual(lint.main(["--root", str(self.root), "--superseded"]), 1)
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="경위는 [[낡은]], [[옛]]"))
        self.assertEqual(lint.superseded(self.root)[1], [])
        self.assertEqual(lint.main(["--root", str(self.root), "--superseded"]), 0)
        # 대상이 없는 superseded_by는 구조 검사가 알리고 여기서는 건너뛴다.
        self.write("wiki/옛.md", old.format(title="옛", by="없는 페이지"))
        self.assertEqual([line.split(":")[0] for line in lint.superseded(self.root)[0]], ["norms/옛 규칙.md", "wiki/낡은.md"])

    def test_similar_pages_lists_near_duplicate_pages(self):
        body = "\n".join(f"- {n}번째 실행에서 검증 명령이 {n * 7}초 걸렸고 재작업은 {n % 3}번이었다." for n in range(1, 11))
        self.write("wiki/배포 기록.md", PAGE.format(title="배포 기록", sources="raw/2026-12-08-a.md", body=body))
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="원본을 요약한 다른 주제의 글"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[배포 기록]]\n")
        self.assertEqual(lint.similar_pages(self.root), [])
        self.assertEqual(lint.main(["--root", str(self.root), "--similar"]), 0)
        # 몇 줄만 바꿔 다시 쓴 페이지와 제목이 거의 같은 페이지
        copy = body.replace("1번째", "첫").replace("2번째", "둘째")
        self.write("wiki/배포 기록 정리.md", PAGE.format(title="배포 기록 정리", sources="raw/2026-12-08-a.md", body=copy))
        self.write("norms/배포 기록들.md", NORM.format(title="배포 기록들", sources="wiki/가.md", body="본문"))
        found = lint.similar_pages(self.root)
        self.assertEqual(len(found), 2, found)
        self.assertTrue(found[0].startswith("norms/배포 기록들.md: wiki/배포 기록.md와 제목이 비슷합니다 (비율 0.91). 같은 주제인지 확인하세요"), found)
        self.assertTrue(found[1].startswith("wiki/배포 기록 정리.md: wiki/배포 기록.md와 본문이 비슷합니다 (3글자 조각 겹침 0."), found)
        self.assertTrue(found[1].endswith("). 한 주제면 합치거나 superseded_by로 대체 표시를 하세요"), found)
        self.assertEqual(lint.main(["--root", str(self.root), "--similar"]), 1)
        # 대체된 페이지는 보지 않는다.
        self.write("wiki/배포 기록 정리.md", PAGE.format(title="배포 기록 정리", sources="raw/2026-12-08-a.md", body=copy).replace("updated:", "superseded_by: 배포 기록\nupdated:", 1))
        self.assertEqual([line.split(":")[0] for line in lint.similar_pages(self.root)], ["norms/배포 기록들.md"])

    def test_superseded_page(self):
        old = "---\ntitle: 옛\nsources: [raw/2026-12-08-a.md]\nupdated: 2026-12-08\nsuperseded_by: {by}\n---\n본문\n"
        self.write("wiki/옛.md", old.format(by="가"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[옛]]\n")
        self.assertEqual(self.problems(), [])
        # 대신하는 페이지가 옛 페이지를 가리키는 것은 괜찮고, 다른 유효한 페이지가 가리키면 문제다.
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="경위는 [[옛]]"))
        self.assertEqual(self.problems(), [])
        self.write("wiki/나.md", PAGE.format(title="나", sources="raw/2026-12-08-a.md", body="근거는 [[옛]]"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[옛]]\n- [[나]]\n")
        self.assertProblem("wiki/나.md: [[옛]]은 대체된 페이지입니다. [[가]]을 가리키세요")
        self.write("wiki/옛.md", old.format(by="없는 페이지"))
        self.assertProblem("superseded_by('없는 페이지')에 해당하는 다른 페이지가 없습니다")
        self.write("wiki/옛.md", old.format(by="옛"))
        self.assertProblem("superseded_by('옛')에 해당하는 다른 페이지가 없습니다")

    def test_norm_citing_superseded_page(self):
        old = "---\ntitle: 옛\nsources: [raw/2026-12-08-a.md]\nupdated: 2026-12-08\nsuperseded_by: {by}\n---\n본문\n"
        self.write("wiki/옛.md", old.format(by="가"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[옛]]\n- [[규칙]]\n")
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md", body="본문"))
        self.assertEqual(self.problems(), [])
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/가.md, wiki/옛.md", body="본문"))
        self.assertProblem("norms/규칙.md: 근거 wiki/옛.md는 대체된 페이지입니다. [[가]]을 근거로 삼으세요")
        # 대체된 규범과, 옛 페이지를 대신하는 규범은 옛 페이지를 근거로 둘 수 있다.
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/옛.md", body="본문").replace("---\n본문", "superseded_by: 가\n---\n본문"))
        self.assertEqual(self.problems(), [])
        self.write("wiki/옛.md", old.format(by="규칙"))
        self.write("norms/규칙.md", NORM.format(title="규칙", sources="wiki/옛.md", body="본문"))
        self.assertEqual(self.problems(), [])

    def test_retired_term_in_valid_page(self):
        self.write("retired-terms.txt", "# 설명\n옛이름 -> 새이름\nold/ -> new/\n")
        self.assertEqual(self.problems(), [])
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="옛이름의 브랜치는 `old/T-1`이다"))
        self.assertProblem("wiki/가.md: 퇴역한 용어 '옛이름'을 씁니다. 지금 용어는 '새이름'입니다")
        self.assertProblem("wiki/가.md: 퇴역한 용어 'old/'을 씁니다. 지금 용어는 'new/'입니다")
        # 영문자·숫자에 이어 붙은 것은 다른 낱말이다.
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="`threshold/T-1`과 옛이름2"))
        self.assertFalse(any("'old/'" in p for p in self.problems()))
        self.assertProblem("퇴역한 용어 '옛이름'을 씁니다")

    def test_old_terms_keeps_a_record_page(self):
        self.write("retired-terms.txt", "옛이름 -> 새이름\nold/ -> new/\n")
        record = "---\ntitle: 옛이름 기록\nsources: [raw/2026-12-08-a.md]\nupdated: 2026-12-08\nold_terms: [{terms}]\n---\n{body}\n"
        self.write("wiki/옛이름 기록.md", record.format(terms="옛이름", body="옛이름을 돌렸다"))
        # 유효한 페이지와 목차가 옛 기록 페이지를 제목으로 가리키는 것은 용어를 쓰는 것이 아니다.
        self.write("wiki/가.md", PAGE.format(title="가", sources="raw/2026-12-08-a.md", body="그 전의 일은 [[옛이름 기록]]"))
        self.write("wiki/index.md", "# 목차\n- [[가]]\n- [[옛이름 기록]] — 이름이 바뀌기 전의 기록\n")
        self.assertEqual(self.problems(), [])
        # 적은 용어만 걸리지 않는다.
        self.write("wiki/옛이름 기록.md", record.format(terms="옛이름", body="옛이름을 `old/T-1`에서 돌렸다"))
        self.assertProblem("wiki/옛이름 기록.md: 퇴역한 용어 'old/'을 씁니다")
        self.write("wiki/옛이름 기록.md", record.format(terms="옛이름, old/", body="옛이름을 돌렸다"))
        self.assertProblem("old_terms의 'old/'을 이 페이지가 쓰지 않습니다")
        self.write("wiki/옛이름 기록.md", record.format(terms="옛이름, 없는말", body="옛이름을 돌렸다"))
        self.assertProblem("old_terms의 '없는말'은 퇴역 용어 목록(retired-terms.txt)에 없습니다")

    def test_retired_term_in_index_and_unreadable_list(self):
        self.write("retired-terms.txt", "옛이름 -> 새이름\n화살표 없는 줄\n")
        self.write("wiki/index.md", "# 목차\n- [[가]] — 옛이름을 다룬다\n")
        self.assertProblem("wiki/index.md: 퇴역한 용어 '옛이름'을 씁니다")
        self.assertProblem("retired-terms.txt: 2번째 줄이 `옛 용어 -> 지금 용어` 모양이 아닙니다")

    def test_retired_term_in_readme_and_agents(self):
        self.write("retired-terms.txt", "옛이름 -> 새이름\nold/ -> new/\n")
        self.write("README.md", "# 위키\n새이름을 쓴다. 옛 기록은 [[옛이름 기록]]에 있다.\n")
        self.write("AGENTS.md", "# 규칙\n브랜치는 `new/T-1`로 만든다.\n")
        self.assertEqual(self.problems(), [])
        self.write("README.md", "# 위키\n```sh\n옛이름 scout\n```\n")
        self.write("AGENTS.md", "# 규칙\n브랜치는 `old/T-1`로 만든다.\n")
        self.assertProblem("README.md: 퇴역한 용어 '옛이름'을 씁니다. 지금 용어는 '새이름'입니다")
        self.assertProblem("AGENTS.md: 퇴역한 용어 'old/'을 씁니다. 지금 용어는 'new/'입니다")

    def test_retired_term_listed_twice(self):
        self.write("retired-terms.txt", "옛이름 -> 새이름\n# 설명\n옛이름 -> 다른이름\n")
        self.assertProblem("retired-terms.txt: 3번째 줄의 옛 용어 '옛이름'은 1번째 줄에 이미 있습니다. 한 줄만 남기세요")
        # 먼저 나온 줄이 남는다.
        self.assertEqual(lint.read_retired(self.root)[0], {"옛이름": "새이름"})
        self.write("retired-terms.txt", "옛이름 -> 새이름\n옛이름 -> 새이름\n")
        self.assertProblem("2번째 줄의 옛 용어 '옛이름'은 1번째 줄에 이미 있습니다")

    def test_duplicate_title_across_folders(self):
        self.write("norms/가.md", NORM.format(title="가", sources="raw/2026-12-08-a.md", body="본문"))
        self.assertProblem("제목이 wiki/가.md와 겹칩니다")

    def test_cli_rejects_options_that_cannot_run_together(self):
        # main은 점검 하나만 돌린다. 둘 이상을 주거나 --max-bytes를 --co-trigger 없이 주면 조용히 무시하지 않고 오류로 끝난다.
        for options in (
            ["--overdue", "--co-trigger"],
            ["--uncited", "--stale-norms"],
            ["--add-raw", "--collect-runs", "norms/runs"],
            ["--similar", "--norm-effect", "-"],
            ["--max-bytes", "100"],
            ["--overdue", "--max-bytes", "100"],
            ["--orphans", "--similar"],
            ["--cold", "--orphans"],
            ["--newer-sources", "--cold"],
            ["--superseded", "--newer-sources"],
        ):
            with mock.patch("sys.stderr", io.StringIO()) as err, self.assertRaises(SystemExit) as raised:
                lint.main(["--root", str(self.root), *options])
            self.assertEqual(raised.exception.code, 2, options)
            self.assertIn("error:", err.getvalue())
        self.assertEqual(lint.main(["--root", str(self.root), "--co-trigger", "--max-bytes", "100"]), 0)

    def test_cli_exit_code(self):
        self.assertEqual(lint.main(["--root", str(self.root)]), 0)
        self.write("wiki/index.md", "")
        self.assertEqual(lint.main(["--root", str(self.root)]), 1)


# 가짜 비밀값. 소스에 글자 그대로 두면 GitHub push protection과 비밀값 검사에 걸리므로 이어 붙여 만든다.
FAKE = {
    "GitHub 토큰": "gh" + "p_" + "a1B2" * 9,
    "GitHub 세분화 토큰": "github" + "_pat_" + "11ABCDEFG0" * 3,
    "sk- 키": "s" + "k-ant-api03-" + "x9" * 12,
    "Slack 토큰": "xo" + "xb-" + "1234567890-abcdef",
    "AWS 액세스 키": "AK" + "IA" + "Q3EGRIM7WZ5TXN4P",
    "개인 키": "-----BEGIN " + "OPENSSH PRIVATE" + " KEY-----",
    "비밀번호 대입": "pass" + "word=" + "hunter2hunter2",
    "주소 안 자격 증명": "postgres://app:" + "hunter2hunter2" + "@db.prod.example.net:5432/app",
}

PW = "hunter2" + "hunter2"


class SecretTest(unittest.TestCase):
    setUp = LintTest.setUp
    write = LintTest.write

    def main(self, *args):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            code = lint.main(["--root", str(self.root), *args])
        return code, out.getvalue()

    def assertNoValue(self, out):
        for value in FAKE.values():
            self.assertNotIn(value, out)

    def test_secret_hits_names_kind_and_line(self):
        for kind, value in FAKE.items():
            self.assertEqual(lint.secret_hits(f"첫 줄\n앞 {value} 뒤\n"), [(2, kind)], kind)

    def test_secret_hits_ignores_mentions_and_placeholders(self):
        # 조사 자료와 규칙 글이 패턴을 낱말로 적는 꼴.
        text = (
            "토큰 접두사 `ghp_`, `github_pat_`, `sk-`, `xox[bp]-`, `AKIA`\n"
            "-----BEGIN … PRIVATE KEY-----\n"
            "`password=` 같은 것, password=$GH_TOKEN, password=***, password=<값>, pwd: 짧음\n"
            "task-management-for-everyone-in-the-team, risk-assessment-and-review-items\n"
        )
        self.assertEqual(lint.secret_hits(text), [])

    def test_secret_hits_catches_prefixed_and_quoted_keys(self):
        # 실행 기록과 설정 조각에 흔한 꼴. 키 앞에 이름이 붙거나 키가 따옴표 안에 있다.
        cases = {
            "DB_" + "PASSWORD=" + PW: "비밀번호 대입",
            "POSTGRES_" + "PASSWORD: " + PW: "비밀번호 대입",
            "admin" + "Password=" + PW: "비밀번호 대입",
            "db_pass" + "word=" + PW: "비밀번호 대입",
            '{"pass' + 'word": "' + PW + '"}': "비밀번호 대입",
            "{'pass" + "word': '" + PW + "'}": "비밀번호 대입",
            "pass" + "word=`" + PW + "`": "비밀번호 대입",
            "-----BEGIN PGP " + "PRIVATE KEY BLOCK-----": "개인 키",
            "postgres://app:" + PW + "@db.prod.internal:5432/app": "주소 안 자격 증명",
        }
        for text, kind in cases.items():
            self.assertEqual(lint.secret_hits(text), [(1, kind)], text)

    def test_secret_hits_catches_variants(self):
        cases = {
            "gh" + "o_" + "a1B2" * 9: "GitHub 토큰",
            "gh" + "u_" + "a1B2" * 9: "GitHub 토큰",
            "gh" + "s_" + "a1B2" * 9: "GitHub 토큰",
            "gh" + "r_" + "a1B2" * 9: "GitHub 토큰",
            "xo" + "xp-" + "1234567890": "Slack 토큰",
            "xo" + "xa-" + "1234567890": "Slack 토큰",
            "AS" + "IA" + "Q3EGRIM7WZ5TXN4P": "AWS 액세스 키",
            "-----BEGIN " + "PRIVATE KEY-----": "개인 키",
            "-----BEGIN " + "RSA PRIVATE KEY-----": "개인 키",
            "pass" + "wd=" + PW: "비밀번호 대입",
            "pw" + "d: " + PW: "비밀번호 대입",
            "PASS" + "WORD=" + PW: "비밀번호 대입",
            "pass" + 'word: "' + PW + '"': "비밀번호 대입",
            "pass" + "word='" + PW + "'": "비밀번호 대입",
            "pass" + "word = " + PW: "비밀번호 대입",
            "https://deploy:" + PW + "@git.corp.internal/repo.git": "주소 안 자격 증명",
            "redis://:" + PW + "@cache.internal:6379/0": "주소 안 자격 증명",
        }
        for text, kind in cases.items():
            self.assertEqual(lint.secret_hits(text), [(1, kind)], text)

    def test_secret_hits_length_floor(self):
        # 하한은 낱말로 적은 접두사와 짧은 예시를 넘기는 장치다. 하한 바로 아래는 걸리지 않고 하한에서 걸린다.
        floors = {
            "GitHub 토큰": ("gh" + "p_", "a", 36),
            "GitHub 세분화 토큰": ("github" + "_pat_", "a", 22),
            "sk- 키": ("s" + "k-", "a", 20),
            "Slack 토큰": ("xo" + "xb-", "1", 10),
            "AWS 액세스 키": ("AK" + "IA", "Q", 16),
            "비밀번호 대입": ("pass" + "word=", "h", 8),
        }
        for kind, (prefix, ch, floor) in floors.items():
            self.assertEqual(lint.secret_hits(prefix + ch * (floor - 1)), [], kind)
            self.assertEqual(lint.secret_hits(prefix + ch * floor), [(1, kind)], kind)
        url = "https://deploy:{}@git.corp.internal/"
        self.assertEqual(lint.secret_hits(url.format("h" * 7)), [])
        self.assertEqual(lint.secret_hits(url.format("h" * 8)), [(1, "주소 안 자격 증명")])
        # AWS 액세스 키는 정확히 16자다. 더 길면 다른 글자열이다.
        self.assertEqual(lint.secret_hits("AK" + "IA" + "Q" * 17), [])

    def test_secret_hits_needs_word_boundary(self):
        # 낱말에 붙은 접두사는 토큰이 아니다.
        glued = [
            "x" + "gh" + "p_" + "a1B2" * 9,
            "x" + "github" + "_pat_" + "a" * 22,
            "task-" + "s" + "k-" + "a" * 20,
            "x" + "xo" + "xb-" + "1234567890",
            "X" + "AK" + "IA" + "Q3EGRIM7WZ5TXN4P",
        ]
        for text in glued:
            self.assertEqual(lint.secret_hits(text), [], text)

    def test_secret_hits_ignores_url_placeholders(self):
        # 비밀번호 자리가 비었거나 짧거나 자리표시이거나 호스트가 문서용 예시면 걸리지 않는다.
        text = (
            "postgres://user:@db.internal/app\n"
            "https://user:pass@db.internal/\n"
            "https://user:${DB_PW}@db.internal/ https://x:<토큰>@github.com/ https://x:***@h/\n"
            "https://user:" + PW + "@example.com/ https://user:" + PW + "@db.example/ https://u:" + PW + "@EXAMPLE.org\n"
            "postgres://postgres:" + PW + "@localhost:5432/ redis://u:" + PW + "@127.0.0.1:6379\n"
            "PASSWORD_FILE=/run/secrets/db https://github.com/dj258255/llm-wiki git@github.com:a/b.git\n"
        )
        self.assertEqual(lint.secret_hits(text), [])

    def test_add_raw_refuses_raw_with_secret(self):
        self.write("raw/2026-12-14-b.md", "# 메모\n\n토큰: " + FAKE["GitHub 토큰"] + "\n")
        self.write("raw/2026-12-14-c.md", "깨끗한 원본\n")
        code, out = self.main("--add-raw")
        self.assertEqual(code, 1)
        self.assertIn("등록: raw/2026-12-14-c.md", out)
        self.assertIn("raw/2026-12-14-b.md:3: 비밀값으로 보이는 글자(GitHub 토큰)", out)
        self.assertNoValue(out)
        self.assertEqual(sorted(lint.read_manifest(self.root)), ["raw/2026-12-08-a.md", "raw/2026-12-14-c.md"])
        # 등록 전이라 고칠 수 있다. 고치면 등록된다.
        self.write("raw/2026-12-14-b.md", "# 메모\n\n토큰: (지움)\n")
        code, out = self.main("--add-raw")
        self.assertEqual((code, out), (0, "등록: raw/2026-12-14-b.md\n"))

    def test_collect_runs_refuses_records_with_secret(self):
        runs = self.root / "norms" / "runs"
        runs.mkdir()
        (runs / "T-1.md").write_text("### 첫 실행\n", encoding="utf-8")
        self.assertEqual(lint.collect_runs(self.root, runs, "2026-12-09"), ["raw/2026-12-09-실행-T-1.md"])
        # 덧붙은 기록에 비밀값이 있다. 줄 번호는 기록 파일 안의 줄이다.
        (runs / "T-1.md").write_text("### 첫 실행\n### 둘째 실행\n\n" + FAKE["개인 키"] + "\n", encoding="utf-8")
        (runs / "T-2.md").write_text("### 첫 실행\n", encoding="utf-8")
        code, out = self.main("--collect-runs", str(runs))
        self.assertEqual(code, 1)
        self.assertIn("등록: raw/", out)
        self.assertIn(f"{runs / 'T-1.md'}:4: 비밀값으로 보이는 글자(개인 키)", out)
        self.assertNoValue(out)
        raws = sorted(p.name for p in (self.root / "raw").iterdir())
        self.assertEqual([n for n in raws if "T-1" in n], ["2026-12-09-실행-T-1.md"])
        self.assertTrue(any("T-2" in n for n in raws))
        self.assertEqual(lint.check(self.root), [])
        # 기록을 고치면 들여온다.
        (runs / "T-1.md").write_text("### 첫 실행\n### 둘째 실행\n\n(지움)\n", encoding="utf-8")
        code, out = self.main("--collect-runs", str(runs))
        self.assertEqual(code, 0)
        self.assertIn("실행-T-1", out)


if __name__ == "__main__":
    unittest.main()
