#!/usr/bin/env python3
"""위키 전문 검색. 임베딩 없이 SQLite FTS5(BM25)만 쓴다. 색인은 부를 때마다 메모리에 새로 만든다.

사용: python3 tools/search.py [--root 폴더] [--mode 방식] [--raw] [--all] [--limit N] [--json] <질문>
      python3 tools/search.py --eval tests/search-queries.tsv
결과가 없으면 1로 끝난다.

방식(--mode):
  word    띄어쓰기로 자른 낱말 그대로. 「규범을」과 「규범」은 다른 낱말이다
  stem    낱말 그대로에, 한글 낱말은 끝의 한두 글자를 뗀 앞부분으로 시작하는 낱말도 찾는다(조사 떼기)
  bigram  한글 낱말을 두 글자씩 겹쳐 잘라 색인한다. 낱말 안의 두 글자 말도 찾는다
  trigram SQLite의 세 글자 색인. 세 글자보다 짧은 낱말은 찾지 못한다
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lint  # noqa: E402

MODES = ("word", "stem", "bigram", "trigram")
# tests/search-queries.tsv로 이 위키에서 재면 trigram만 뚜렷이 나쁘고 나머지 셋은 갈리지 않는다(README 「검색」).
# 글에 조사가 붙은 낱말과 낱말 안의 두 글자 말을 함께 찾는 bigram을 기본으로 둔다.
DEFAULT_MODE = "bigram"
TERM = re.compile(r"[0-9A-Za-z가-힣_]+")
HANGUL = re.compile(r"[가-힣]+")
HEADING = re.compile(r"^#{1,6}\s+(.*)$")
# 제목, 절 제목, 본문의 BM25 가중치.
WEIGHTS = (4.0, 2.0, 1.0)


def bigrams(word: str) -> list[str]:
    """낱말 안의 한글 덩어리를 두 글자씩 겹쳐 자른다. 「규범을」 → 「규범」, 「범을」."""
    return [run[i:i + 2] for run in HANGUL.findall(word) for i in range(len(run) - 1)]


def index_text(text: str, mode: str) -> str:
    """색인에 넣을 글. bigram만 낱말 뒤에 그 낱말의 두 글자 조각을 덧붙인다."""
    text = lint.go_lower(lint.nfc(text))
    if mode != "bigram":
        return text
    return " ".join(part for word in TERM.findall(text) for part in (word, *bigrams(word)))


def match_query(question: str, mode: str) -> str:
    """질문의 낱말을 OR로 이은 FTS5 질의. 찾을 낱말이 없으면 빈 글."""
    parts: list[str] = []
    for word in TERM.findall(lint.go_lower(lint.nfc(question))):
        if mode == "trigram":
            if len(word) >= 3:
                parts.append(f'"{word}"')
            continue
        parts.append(f'"{word}"')
        if mode == "stem" and HANGUL.fullmatch(word):
            # 글 쪽에 조사가 붙은 것은 낱말로 시작하는 말로, 질문 쪽에 붙은 것은 끝의 한두 글자를 뗀 앞부분으로 찾는다.
            # 조사는 한두 글자가 많다. 앞부분은 두 글자 이상만 남긴다.
            parts += [f'"{word[:len(word) - cut]}"*' for cut in (0, 1, 2) if len(word) - cut >= 2]
        if mode == "bigram":
            parts += [f'"{pair}"' for pair in bigrams(word)]
    return " OR ".join(dict.fromkeys(parts))


def sections(body: str) -> list[tuple[str, str]]:
    """본문을 제목 줄에서 나눈 (절 제목, 글). 코드 블록 안의 # 줄에서는 나누지 않는다."""
    lines = body.split("\n")
    outside = iter(lint.prose_lines(body))
    nxt = next(outside, None)
    found: list[tuple[str, list[str]]] = [("", [])]
    for line in lines:
        is_prose = nxt is not None and line == nxt
        if is_prose:
            nxt = next(outside, None)
        m = HEADING.match(line) if is_prose else None
        if m:
            found.append((m.group(1).strip(), []))
        else:
            found[-1][1].append(line)
    return [(head, "\n".join(text).strip()) for head, text in found if head or "\n".join(text).strip()]


def documents(root: Path, raw: bool, everything: bool) -> list[tuple[str, str, str, str]]:
    """(경로, 제목, 절 제목, 글). 대체된 페이지는 everything일 때만 넣는다."""
    docs: list[tuple[str, str, str, str]] = []
    for d in lint.PAGE_DIRS:
        for path in lint.page_files(root, d):
            rel = lint.nfc(path.relative_to(root).as_posix())
            try:
                meta, body = lint.read_page(path)
            except (lint.FrontmatterError, UnicodeDecodeError):
                continue  # 구조 검사가 알린다
            if "superseded_by" in meta and not everything:
                continue
            docs += [(rel, lint.nfc(path.stem), head, text) for head, text in sections(body)]
    if raw:
        for name in lint.raw_files(root):
            rel = name if name.startswith("raw/") else f"raw/{name}"
            text = lint.nfc((root / rel).read_bytes().decode("utf-8", errors="replace"))
            docs += [(rel, Path(rel).stem, head, body) for head, body in sections(text)]
    return docs


def search(docs: list[tuple[str, str, str, str]], question: str, mode: str, limit: int) -> list[dict]:
    """페이지마다 가장 잘 맞는 절 하나를 점수순으로. 점수는 클수록 잘 맞는다."""
    query = match_query(question, mode)
    if not query:
        return []
    tokenize = "trigram" if mode == "trigram" else "unicode61"
    db = sqlite3.connect(":memory:")
    try:
        db.execute(f"CREATE VIRTUAL TABLE s USING fts5(title, heading, body, tokenize='{tokenize}')")
        db.executemany("INSERT INTO s(rowid, title, heading, body) VALUES (?, ?, ?, ?)",
                       [(i, index_text(t, mode), index_text(h, mode), index_text(b, mode)) for i, (_, t, h, b) in enumerate(docs)])
        rows = db.execute("SELECT rowid, bm25(s, ?, ?, ?) FROM s WHERE s MATCH ? ORDER BY 2, rowid", (*WEIGHTS, query)).fetchall()
    finally:
        db.close()
    best: dict[str, dict] = {}
    for rowid, score in rows:
        rel, title, head, text = docs[rowid]
        if rel not in best:
            best[rel] = {"path": rel, "title": title, "heading": head, "score": round(-score, 3), "snippet": snippet(text, question)}
    return list(best.values())[:limit]


def snippet(text: str, question: str) -> str:
    """질문의 낱말이 가장 많이 든 줄 하나. 없으면 첫 줄."""
    words = [w for w in TERM.findall(lint.go_lower(question)) if len(w) >= 2]
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if not lines:
        return ""
    hit = max(lines, key=lambda line: sum(w in lint.go_lower(line) or w[:2] in lint.go_lower(line) for w in words))
    return hit if len(hit) <= 160 else hit[:160] + "…"


def read_queries(path: Path) -> list[tuple[str, str]]:
    pairs = []
    for n, line in enumerate(lint.nfc(path.read_text(encoding="utf-8")).split("\n"), 1):
        if not line.strip() or line.startswith("#"):
            continue
        question, sep, title = line.partition("\t")
        if not sep or not question.strip() or not title.strip():
            raise ValueError(f"{path}:{n}: `질문<탭>페이지 제목` 모양이 아닙니다")
        pairs.append((question.strip(), title.strip()))
    return pairs


def evaluate(docs: list[tuple[str, str, str, str]], pairs: list[tuple[str, str]], mode: str) -> tuple[int, int, list[str]]:
    """(1위에 답이 온 수, 3위 안에 온 수, 3위 안에 못 온 질문)."""
    top1 = top3 = 0
    missed = []
    for question, title in pairs:
        titles = [hit["title"] for hit in search(docs, question, mode, 3)]
        top1 += titles[:1] == [title]
        if title in titles:
            top3 += 1
        else:
            missed.append(question)
    return top1, top3, missed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="위키 전문 검색")
    ap.add_argument("question", nargs="*")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--mode", choices=MODES, default=DEFAULT_MODE)
    ap.add_argument("--raw", action="store_true", help="원본(raw/)도 찾는다")
    ap.add_argument("--all", action="store_true", help="대체된 페이지도 찾는다")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--eval", metavar="파일", help="`질문<탭>페이지 제목` 파일로 방식마다 맞힌 수를 센다")
    ap.add_argument("--min-top1", type=int, metavar="수", help="--eval에서 --mode 방식의 1위 수가 이보다 적으면 1로 끝난다")
    ap.add_argument("--min-top3", type=int, metavar="수", help="--eval에서 --mode 방식의 3위 안 수가 이보다 적으면 1로 끝난다")
    args = ap.parse_args(argv)
    root = Path(args.root)
    docs = documents(root, args.raw, args.all)
    if args.eval:
        try:
            pairs = read_queries(Path(args.eval))
        except (OSError, ValueError) as e:
            print(e, file=sys.stderr)
            return 2
        print("방식\t1위\t3위 안\t질문 수")
        below = []
        for mode in MODES:
            top1, top3, missed = evaluate(docs, pairs, mode)
            print(f"{mode}\t{top1}\t{top3}\t{len(pairs)}")
            for question in missed:
                print(f"  못 찾음: {question}")
            if mode == args.mode:
                for name, got, floor in (("1위", top1, args.min_top1), ("3위 안", top3, args.min_top3)):
                    if floor is not None and got < floor:
                        below.append(f"{mode}의 {name} {got}개가 기준 {floor}개보다 적습니다")
        for line in below:
            print(line)
        return 1 if below else 0
    question = " ".join(args.question)
    if not question.strip():
        ap.error("질문이 없습니다")
    hits = search(docs, question, args.mode, max(args.limit, 1))
    if args.json:
        print(json.dumps(hits, ensure_ascii=False))
    else:
        for hit in hits:
            where = f"{hit['path']} § {hit['heading']}" if hit["heading"] else hit["path"]
            print(f"{hit['score']}\t{where}\n\t{hit['snippet']}")
    return 0 if hits else 1


if __name__ == "__main__":
    sys.exit(main())
