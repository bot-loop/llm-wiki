import io
import json
import sys
import tempfile
import unicodedata
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import search  # noqa: E402

PAGE = "---\ntitle: {title}\nsources: [raw/2026-12-08-a.md]\nupdated: 2026-12-08\n---\n{body}\n"
ROOT = Path(__file__).resolve().parent.parent


class SearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for d in ("raw", "wiki", "norms"):
            (self.root / d).mkdir()
        self.page("wiki/승인 절차.md", "승인 절차", "## 확인된 것\n\n- 규범을 사람이 승인한다.\n")
        self.page("wiki/웹훅 한도.md", "웹훅 한도", "## 확인된 것\n\n- Discord 메시지는 2000자까지다.\n\n```\n## 코드 블록 안의 제목이 아닌 줄\n```\n")
        self.page("wiki/검색색인 조사.md", "검색색인 조사", "## 확인된 것\n\n- 전문검색색인은 보류했다.\n")

    def page(self, rel, title, body, extra=""):
        text = PAGE.format(title=title, body=body)
        if extra:
            text = text.replace("updated:", extra + "\nupdated:", 1)
        (self.root / rel).write_text(text, encoding="utf-8")

    def titles(self, question, mode, **kw):
        docs = search.documents(self.root, kw.get("raw", False), kw.get("everything", False))
        return [hit["title"] for hit in search.search(docs, question, mode, 5)]

    def test_particle_on_document_side(self):
        # 글에는 「규범을」, 질문은 「규범」.
        self.assertEqual(self.titles("규범", "word"), [])
        self.assertEqual(self.titles("규범", "trigram"), [])
        self.assertEqual(self.titles("규범", "stem"), ["승인 절차"])
        self.assertEqual(self.titles("규범", "bigram"), ["승인 절차"])

    def test_particle_on_question_side(self):
        # 글에는 「절차」, 질문은 「절차는」.
        self.assertEqual(self.titles("절차는", "word"), [])
        self.assertEqual(self.titles("절차는", "stem"), ["승인 절차"])
        self.assertEqual(self.titles("절차는", "bigram"), ["승인 절차"])

    def test_two_letters_inside_compound(self):
        # 붙여 쓴 「전문검색색인은」 안의 「색인」은 bigram만 찾는다.
        self.assertEqual(self.titles("색인", "stem"), [])
        self.assertEqual(self.titles("색인", "bigram"), ["검색색인 조사"])

    def test_latin_is_case_insensitive(self):
        for mode in search.MODES:
            self.assertEqual(self.titles("discord", mode), ["웹훅 한도"], mode)

    def test_heading_inside_code_block_is_not_a_section(self):
        docs = search.documents(self.root, False, False)
        heads = [head for rel, _, head, _ in docs if rel == "wiki/웹훅 한도.md"]
        self.assertEqual(heads, ["확인된 것"])

    def test_superseded_page_is_skipped_unless_all(self):
        self.page("wiki/옛 절차.md", "옛 절차", "- 규범을 예전에는 이렇게 승인했다.\n", extra="superseded_by: 승인 절차")
        self.assertNotIn("옛 절차", self.titles("규범", "bigram"))
        self.assertIn("옛 절차", self.titles("규범", "bigram", everything=True))

    def test_decomposed_file_name_matches_composed_question(self):
        name = unicodedata.normalize("NFD", "풀린 이름")
        (self.root / "wiki" / f"{name}.md").write_text(PAGE.format(title="풀린 이름", body="- 본문\n"), encoding="utf-8")
        self.assertEqual(self.titles("풀린", "bigram"), ["풀린 이름"])

    def test_raw_is_searched_only_when_asked(self):
        (self.root / "raw" / "2026-12-08-a.md").write_text("# 원본\n\n쿼터 초과 기록\n", encoding="utf-8")
        self.assertEqual(self.titles("쿼터", "bigram"), [])
        self.assertEqual(self.titles("쿼터", "bigram", raw=True), ["2026-12-08-a"])

    def test_query_text_cannot_break_out_of_match_syntax(self):
        for mode in search.MODES:
            self.assertEqual(self.titles('" OR title:* NEAR( *', mode), [], mode)

    def test_cli_exit_codes_and_json(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = search.main(["--root", str(self.root), "--json", "규범"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())[0]["path"], "wiki/승인 절차.md")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(search.main(["--root", str(self.root), "없는말"]), 1)

    def test_default_mode_finds_every_recorded_question_in_top3(self):
        # 이 위키의 질문 묶음. 페이지를 고쳐 답이 3위 밖으로 밀리면 여기서 걸린다.
        pairs = search.read_queries(ROOT / "tests" / "search-queries.tsv")
        docs = search.documents(ROOT, False, False)
        top1, top3, missed = search.evaluate(docs, pairs, search.DEFAULT_MODE)
        self.assertEqual(missed, [])
        self.assertGreaterEqual(top1, len(pairs) * 2 // 3)

    def test_eval_fails_below_floor_of_chosen_mode_only(self):
        queries = str(ROOT / "tests" / "search-queries.tsv")
        total = len(search.read_queries(Path(queries)))

        def run(*extra):
            out = io.StringIO()
            with redirect_stdout(out):
                code = search.main(["--eval", queries, *extra])
            return code, out.getvalue()

        self.assertEqual(run()[0], 0)
        self.assertEqual(run("--min-top3", str(total))[0], 0)
        code, text = run("--min-top1", str(total + 1))
        self.assertEqual(code, 1)
        self.assertIn(f"기준 {total + 1}개보다 적습니다", text)
        # trigram은 두 글자 낱말을 못 찾아 전부 맞히지 못한다. 기준은 고른 방식에만 건다.
        self.assertEqual(run("--mode", "trigram", "--min-top3", str(total))[0], 1)


if __name__ == "__main__":
    unittest.main()
