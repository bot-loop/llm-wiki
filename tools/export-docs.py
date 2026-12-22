#!/usr/bin/env python3
"""wiki/와 norms/의 페이지를 온톨로지의 Doc 객체 JSON으로 내보낸다. raw/는 읽지 않는다.

사용: python3 tools/export-docs.py [--root 폴더] [--repo 소유자/이름] [--branch 브랜치]
표준 출력은 {"objects": [Doc], "links": [doc_owned_by]}이다.
머리말의 `canonical: true`가 정본 표시이고 `owner: 팀-슬러그`가 담당 팀이다.
읽지 못한 페이지나 겹친 정본 표시가 하나라도 있으면 아무것도 내보내지 않고 1로 끝난다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lint  # noqa: E402

CANONICAL = {"true": True, "false": False}
TEAM_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]*")


def export(root: Path, repo: str, branch: str) -> tuple[dict, list[str]]:
    """Doc 객체와 doc_owned_by 링크, 그리고 내보낼 수 없는 까닭(`경로: 사유`)."""
    objects: list[dict] = []
    links: list[dict] = []
    problems: list[str] = []
    canonical_titles: dict[str, str] = {}  # 정본의 제목 -> 경로
    for folder in lint.PAGE_DIRS:
        for path in lint.page_files(root, folder):
            rel = lint.nfc(path.relative_to(root).as_posix())
            try:
                meta, _ = lint.read_page(path)
            except (lint.FrontmatterError, UnicodeDecodeError) as e:
                problems.append(f"{rel}: {e}")
                continue
            title = meta.get("title")
            if not title:
                problems.append(f"{rel}: frontmatter에 title이 없습니다")
                continue
            mark = meta.get("canonical", "false")
            if mark not in CANONICAL:
                problems.append(f"{rel}: canonical은 true나 false여야 합니다: {mark!r}")
                continue
            owner = meta.get("owner")
            if owner is not None and not TEAM_SLUG.fullmatch(owner):
                problems.append(f"{rel}: owner는 팀 슬러그(영문 소문자, 숫자, -, _)여야 합니다: {owner!r}")
                continue
            if CANONICAL[mark]:
                first = canonical_titles.setdefault(title, rel)
                if first != rel:
                    problems.append(f"{rel}: 제목 {title!r}의 정본 표시가 {first}와 겹칩니다. 한쪽만 canonical: true로 두세요")
                    continue
            doc_id = f"doc:github/{repo}/{rel}"
            objects.append({
                "id": doc_id,
                "type": "Doc",
                "source_system": "llm-wiki",
                "kind": "wiki",
                "title": title,
                "url": f"https://github.com/{repo}/blob/{urllib.parse.quote(branch)}/{urllib.parse.quote(rel)}",
                "source_hash": lint.sha256(path),
                "canonical": CANONICAL[mark],
            })
            if owner is not None:
                links.append({"type": "doc_owned_by", "from": doc_id, "to": f"team:{owner}"})
    return {"objects": objects, "links": links}, problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="위키 페이지를 Doc 객체로 내보내기")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--repo", default="bot-loop/llm-wiki", help="객체 ID와 url에 넣는 GitHub 저장소")
    parser.add_argument("--branch", default="main", help="url에 넣는 브랜치")
    args = parser.parse_args(argv)
    # 폴더를 잘못 준 것이 「문서 0건」으로 보이면 받는 쪽이 전부 지워진 것으로 읽을 수 있다.
    if not any((args.root / folder).is_dir() for folder in lint.PAGE_DIRS):
        print(f"{args.root}: {', '.join(lint.PAGE_DIRS)} 폴더가 없습니다", file=sys.stderr)
        return 1
    data, problems = export(args.root, args.repo, args.branch)
    if problems:
        for line in problems:
            print(line, file=sys.stderr)
        return 1
    json.dump(data, sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
