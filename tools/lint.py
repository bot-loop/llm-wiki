#!/usr/bin/env python3
"""위키 구조 검사. 글의 내용이 맞는지는 보지 않고, 기계로 확인되는 규칙만 본다.

사용: python3 tools/lint.py [--root 폴더] [--add-raw | --uncited | --stale-norms | --collect-runs 폴더 | --unused-norms 파일 [--since-days 일] | --co-trigger [--max-bytes 바이트] | --norm-effect 파일 | --overdue | --weak-norms | --conflicts | --candidates | --compression | --similar | --orphans | --cold [일] | --newer-sources | --superseded]
문제가 있으면 `경로: 사유`를 한 줄씩 적고 1로 끝난다.
"""
from __future__ import annotations

import argparse
import datetime
import difflib
import hashlib
import itertools
import re
import sys
import unicodedata
import urllib.parse
from pathlib import Path

PAGE_DIRS = ("wiki", "norms")
INDEX = "wiki/index.md"
MANIFEST = "raw/MANIFEST"
RETIRED = "retired-terms.txt"
# 사람이 원본마다 읽은 방식을 적는 표. 등록한 원본은 고칠 수 없고 raw/ 안의 파일은 원본으로 세므로 루트에 둔다.
READING = "raw-reading.txt"
READ_WAYS = ("직독", "요약 경유", "초록만", "검색 발췌", "2차")
WEAK_WAYS = {"초록만", "검색 발췌", "2차"}
# 페이지는 아니지만 에이전트와 사람이 규칙과 명령으로 읽는 글. 퇴역 용어만 본다.
RULE_DOCS = ("README.md", "AGENTS.md")
RUNS = "norms/runs/"
RAW_EXEMPT = {"MANIFEST", "README.md"}
MAX_LINES = {"wiki": 200, "norms": 80}
# 관찰 페이지 바이트 / 근거 원본 바이트 합. 요약이 원본보다 길면 추상화에 실패한 것으로 본다. 하한은 두지 않는다.
MAX_SUMMARY_RATIO = 1.0
# software-factory는 규범 파일을 머리말까지 통째로 이어 붙이고, 합이 memory.max_bytes를 넘게 하는 규범은 지시에서 뺀다
# (internal/localmd/memory.go의 Context). 4000바이트는 README가 권하는 max_bytes 8000에 규범 둘이 함께 들어가는 크기다.
MAX_NORM_BYTES = 4000
REQUIRED = {"wiki": {"title", "sources", "updated"}, "norms": {"title", "sources", "updated", "approved_by", "approved_on"}}
# superseded_by: 다른 페이지가 이 페이지를 대신하게 됐을 때 적는다. 값은 대신하는 페이지의 제목이다.
# old_terms: 옛 기록이라 그대로 두는 퇴역 용어를 적는다. 적은 용어만 이 페이지에서 걸리지 않는다.
# review_after: 빨리 낡는 사실(외부 도구 동작, API 한도)을 다시 확인할 날. 지나면 --overdue가 알린다.
OPTIONAL = {"superseded_by", "old_terms", "review_after"}
LIST_KEYS = {"sources", "old_terms"}
DATE_KEYS = {"updated", "approved_on", "review_after"}
SOURCE_PREFIX = {"wiki": ("raw/",), "norms": ("raw/", "wiki/")}
# software-factory는 규범의 제목이 일감 글에 그대로 나올 때 그 규범을 지시에 넣는다 (internal/localmd/memory.go의 Context).
# 일감에는 이 절 제목 가운데 하나가 꼭 있고 (internal/pipeline/prompts.go의 SpecProblem), 두 글자 미만인 제목은 건너뛴다.
TASK_HEADINGS = ("완료 조건", "acceptance criteria")
MIN_NORM_TITLE = 2
# Go strings.TrimSpace가 지우는 글자(unicode.IsSpace). 파이썬 strip()은 여기에 \x1c~\x1f를 더 지운다.
GO_SPACE = "\t\n\v\f\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
# --norm-effect가 받는 TSV의 열. ontology의 context 객체(page, dropped)와 run 객체(outcome, attempts)의 속성 이름이다.
EFFECT_COLUMNS = ("page", "dropped", "outcome", "attempts")
# software-factory의 실행 결과 값 (internal/core/core.go의 Outcome 상수). 다른 값은 오타일 수 있어 실패로 세지 않는다.
OUTCOMES = ("published", "skipped", "waiting", "no_change", "escalated", "blocked", "failed", "interrupted")
MIN_EFFECT_RUNS = 5

LINK = re.compile(r"\[\[([^\]|#]+)")
# 본문이 적은 원본 경로. 이름 규칙(RAW_NAME)의 날짜가 붙은 것만 본다. 인라인 코드 안도 센다.
RAW_CITE = re.compile(r"(?<![A-Za-z0-9_])raw/\d{4}-\d{2}-\d{2}-[^\s`'\"()\[\],]*?\.md")
# 원본 경로 앞이 `://`가 든 URL이면 다른 저장소의 원본이라 인용으로 세지 않는다.
URL_BEFORE = re.compile(r"://\S*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RAW_NAME = re.compile(r"^raw/(\d{4}-\d{2}-\d{2})-[^/]+\.md$")
FENCE = re.compile(r"^(`{3,}|~{3,})")
# software-factory는 실행 기록 하나를 `### 때 결과` 줄로 시작한다 (internal/localmd/memory.go의 Record).
RECORD = re.compile(r"^(?=### )", re.M)
RUN_RAW = "-실행-"
# AGENTS.md: 원본끼리 어긋나면 둘 다 적고 어긋난다고 밝힌다. 관찰 페이지는 이 절에 적는다.
CONFLICTS = "어긋나는 것"
SHORT_ITEM = 80
# AGENTS.md: 한 번 나온 규범 제안은 이 절에 두고, 서로 다른 원본에서 두 번 나온 것만 규범으로 올린다.
CANDIDATES = "규범 후보"
# 2글자 조각 Jaccard. 2026-12-10 위키에서 뜻이 같은 후보 쌍이 0.28, 그다음 쌍이 0.171이었다.
CANDIDATE_SIMILARITY = 0.25
# 본문 3글자 조각 Jaccard와 제목의 difflib 비율. 2026-12-10 위키에서 가장 비슷한 쌍이 본문 0.104, 제목 0.69였다.
SIMILAR_BODY = 0.3
SIMILAR_TITLE = 0.8
WORD = "A-Za-z0-9_"
DECOMPOSED = "파일 이름의 자모가 풀려 있습니다(NFD). 화면에는 같아 보여도 git과 다른 도구는 다른 이름으로 봅니다. README의 명령으로 조합형(NFC)으로 바꾸세요."
META_LINE = re.compile(r"^([a-z_]+):(?: (.*))?$")
# YAML에서 따옴표 없는 값의 첫 글자가 되면 오류가 나거나 다른 뜻이 되는 글자.
YAML_START = "@%`*&!|>'\"[]{},#"
YAML_NULL = {"~", "null", "Null", "NULL"}
# 원본은 등록한 뒤 고칠 수 없어 등록하기 전에 비밀값으로 보이는 글자를 찾는다. 값은 출력하지 않고 종류만 적는다.
# 접두사 뒤 길이와 글자 종류를 요구해 패턴을 낱말로 적은 글(`ghp_`, `password=`)은 걸리지 않는다.
SECRET_PATTERNS = (
    ("GitHub 토큰", re.compile(r"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{36,}")),
    ("GitHub 세분화 토큰", re.compile(r"(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{22,}")),
    ("sk- 키", re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}")),
    ("Slack 토큰", re.compile(r"(?<![A-Za-z0-9_])xox[abposr]-[A-Za-z0-9-]{10,}")),
    ("AWS 액세스 키", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Z0-9])")),
    ("개인 키", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----")),
    # 값이 영숫자로 시작해야 걸린다. $VAR, ***, <값> 꼴은 비밀값을 적은 것이 아니다.
    # 키 앞에 이름이 붙은 DB_PASSWORD, adminPassword와 따옴표 안의 키 "password": 도 걸린다.
    ("비밀번호 대입", re.compile(r"(?i)(?:password|passwd|pwd)['\"]?\s*[=:]\s*['\"`]?[A-Za-z0-9][^\s'\"`]{7,}")),
    # 비밀번호 자리는 비밀번호 대입과 같은 값 규칙이다. 문서용 예시 도메인과 로컬 주소는 넘긴다.
    ("주소 안 자격 증명", re.compile(
        r"(?i)[a-z][a-z0-9+.-]*://[^\s/:@]*:[A-Za-z0-9][^\s/@'\"`]{7,}"
        r"@(?!(?:example\.(?:com|net|org)|(?:[a-z0-9-]+\.)+example|localhost|127\.0\.0\.1)(?![a-z0-9.-]))"
    )),
)


def nfc(text: str) -> str:
    """한글을 조합형으로 맞춘다. macOS는 파일 이름의 자모를 풀어(NFD) 두기도 해서 같은 글자가 다른 글자열이 된다."""
    return unicodedata.normalize("NFC", text)


def go_lower(text: str) -> str:
    """software-factory가 제목을 견줄 때 쓰는 Go strings.ToLower와 같은 소문자.

    Go는 글자마다 한 글자로 바꾼다. 파이썬 lower()는 İ(U+0130)를 두 글자로, 낱말 끝 Σ를 ς로 바꾼다.
    Go 1.27과 파이썬 3.14를 모든 코드 포인트에서 견주면 이 방식과 다른 글자는 Unicode 17에서 새로 생긴 28자뿐이다.
    """
    return "".join("i" if c == "İ" else c.lower() for c in text)


class FrontmatterError(ValueError):
    pass


def yaml_differs(value: str, in_list: bool) -> str | None:
    """따옴표 없이 적은 값을 YAML이 다른 뜻으로 읽는 까닭. 같은 글로 읽으면 None이다."""
    if value and value[0] in YAML_START:
        return f"첫 글자가 YAML 기호({value[0]})입니다"
    if value in ("-", "?") or value[:2] in ("- ", "? "):
        return "`- `나 `? `로 시작하면 YAML이 목록이나 키로 읽습니다"
    if ": " in value or value.endswith(":"):
        return "콜론 뒤에 공백이 오거나 콜론으로 끝나면 YAML이 키로 읽습니다"
    if " #" in value:
        return "공백 뒤의 #부터는 YAML이 주석으로 읽습니다"
    if value in YAML_NULL:
        return "YAML이 빈 값으로 읽습니다"
    if in_list and (value.startswith(":") or any(c in value for c in "[]{}?")):
        return "목록 항목 안의 괄호와 ?, 항목 앞의 콜론은 YAML이 목록의 구조로 읽습니다"
    return None


def parse_page(text: str) -> tuple[dict, str]:
    """맨 위 `---` 사이의 `키: 값`을 읽는다. 값은 한 줄 글이거나 `[a, b]` 목록이다.

    software-factory는 같은 머리말을 YAML로 읽고, 읽지 못하면 대체된 페이지를 문맥에서 빼지 못한다
    (internal/localmd/memory.go의 superseded). 그래서 YAML로 읽어도 같은 키와 같은 글이 나오는 모양만 받는다.
    """
    lines = text.split("\n")
    if lines[0] == "---\r":
        raise FrontmatterError("줄바꿈이 CRLF입니다. LF로 바꾸세요")
    if lines[0] != "---":
        raise FrontmatterError("맨 위에 frontmatter(---)가 없습니다. 첫 줄은 `---`뿐이어야 합니다")
    try:
        # 닫는 줄 뒤에 줄바꿈이 있어야 software-factory가 머리말의 끝을 찾는다.
        end = next(i for i in range(1, len(lines) - 1) if lines[i] == "---")
    except StopIteration:
        raise FrontmatterError("frontmatter를 닫는 ---가 없습니다. `---`뿐인 줄로 닫고 줄을 바꾸세요") from None
    meta: dict = {}
    for line in lines[1:end]:
        if not line:
            continue
        if not line.isprintable():
            raise FrontmatterError(f"frontmatter 줄에 탭이나 보이지 않는 글자가 있습니다: {line!r}")
        m = META_LINE.match(line)
        if not m:
            raise FrontmatterError(f"frontmatter 줄을 읽지 못했습니다. 줄 앞 공백 없이 `키: 값`으로 적으세요: {line!r}")
        key, value = m.group(1), (m.group(2) or "").strip()
        if key in meta:
            raise FrontmatterError(f"frontmatter에 {key}가 두 번 나옵니다")
        is_list = key in LIST_KEYS
        if is_list:
            if not (value.startswith("[") and value.endswith("]")):
                raise FrontmatterError(f"{key}는 [a, b] 모양의 목록이어야 합니다")
            inner = value[1:-1].strip()
            items = meta[key] = [item.strip() for item in inner.split(",")] if inner else []
            if "" in items:
                raise FrontmatterError(f"{key}의 목록에 빈 항목이 있습니다. 쉼표를 지우세요")
        else:
            items = [value]
            meta[key] = value
        for item in items:
            reason = yaml_differs(item, is_list)
            if reason:
                raise FrontmatterError(f"frontmatter의 {key}에 적은 {item!r}: {reason}. 따옴표는 쓰지 않으니 글자를 바꾸세요")
    return meta, "\n".join(lines[end + 1:])


def read_page(path: Path) -> tuple[dict, str]:
    # read_text는 CRLF를 LF로 바꿔 읽어서 software-factory가 보는 글자와 달라진다.
    return parse_page(nfc(path.read_bytes().decode("utf-8")))


def page_files(root: Path, d: str) -> list[Path]:
    """d/ 바로 아래의 페이지 파일. 목차는 머리말이 있어도 페이지가 아니다(check와 같은 기준)."""
    return [path for path in sorted((root / d).glob("*.md")) if nfc(path.relative_to(root).as_posix()) != INDEX]


def prose_lines(body: str) -> list[str]:
    """코드 블록 밖의 줄. 펜스 줄은 빼고, 줄 앞뒤 공백은 보지 않는다.

    CommonMark처럼 펜스는 여는 줄과 같은 글자(` 또는 ~)로 여는 길이 이상이고 그 글자뿐인 줄에서만 닫힌다.
    백틱 펜스의 여는 줄 뒤에 백틱이 더 있으면 펜스가 아니라 인라인 코드다.
    """
    found: list[str] = []
    fence = ""
    for line in body.split("\n"):
        stripped = line.strip()
        if fence:
            if len(stripped) >= len(fence) and stripped == fence[0] * len(stripped):
                fence = ""
            continue
        m = FENCE.match(stripped)
        if m and not (m.group(1)[0] == "`" and "`" in stripped[len(m.group(1)):]):
            fence = m.group(1)
        else:
            found.append(line)
    return found


def links(body: str) -> list[str]:
    """코드 블록 밖의 [[이름]] 링크."""
    return [name.strip() for line in prose_lines(body) for name in LINK.findall(line)]


def raw_mentions(body: str) -> list[str]:
    """코드 블록 밖에서 본문이 적은 원본 경로. 처음 나온 순서이고 겹친 것은 한 번만 적는다.

    링크에 퍼센트 인코딩으로 적은 이름(GitHub가 한글 이름을 이렇게 적는다)은 풀고 조합형으로 맞춰 sources와 같은 글자로 만든다.
    """
    found: list[str] = []
    for line in prose_lines(body):
        for m in RAW_CITE.finditer(line):
            if URL_BEFORE.search(line, 0, m.start()):
                continue
            name = nfc(urllib.parse.unquote(m.group()))
            if name not in found:
                found.append(name)
    return found


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_manifest(root: Path) -> dict[str, str]:
    path = root / MANIFEST
    entries: dict[str, str] = {}
    if not path.exists():
        return entries
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, _, name = line.partition("  ")
            entries[name] = digest
    return entries


def read_retired(root: Path) -> tuple[dict[str, str], list[str]]:
    """퇴역 용어 목록(옛 용어 -> 지금 용어)과 읽지 못한 줄. `#`로 시작하는 줄은 설명이다.

    같은 옛 용어가 다시 나오면 먼저 나온 줄을 남기고 뒤 줄을 문제로 알린다.
    """
    terms: dict[str, str] = {}
    first: dict[str, int] = {}  # 옛 용어 -> 처음 나온 줄 번호
    problems: list[str] = []
    path = root / RETIRED
    if not path.exists():
        return terms, problems
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        old, _, new = (part.strip() for part in line.partition("->"))
        if old in first:
            problems.append(f"{RETIRED}: {n}번째 줄의 옛 용어 {old!r}은 {first[old]}번째 줄에 이미 있습니다. 한 줄만 남기세요")
        elif old and new:
            terms[old] = new
            first[old] = n
        else:
            problems.append(f"{RETIRED}: {n}번째 줄이 `옛 용어 -> 지금 용어` 모양이 아닙니다: {line!r}")
    return terms, problems


def uses(text: str, term: str) -> bool:
    """글이 용어를 쓰는지. 영문자·숫자에 이어 붙은 것은 다른 낱말로 본다(`loop/`는 `devloop/`에서 걸리지 않는다)."""
    before = f"(?<![{WORD}])" if re.match(f"[{WORD}]", term) else ""
    after = f"(?![{WORD}])" if re.search(f"[{WORD}]$", term) else ""
    return re.search(before + re.escape(term) + after, text) is not None


def retired_in(rel: str, text: str, retired: dict[str, str]) -> list[str]:
    """frontmatter가 없어 old_terms를 적을 수 없는 글(목차, README, AGENTS.md)에 남은 퇴역 용어."""
    text = LINK.sub("", text)
    return [f"{rel}: 퇴역한 용어 {term!r}을 씁니다. 지금 용어는 {now!r}입니다" for term, now in retired.items() if uses(text, term)]


def raw_files(root: Path) -> list[str]:
    """raw/ 아래의 파일. 점으로 시작하는 파일(Finder의 .DS_Store 등)은 원본으로 세지 않는다."""
    raw = root / "raw"
    if not raw.is_dir():
        return []
    return sorted(
        p.relative_to(root).as_posix()
        for p in raw.rglob("*")
        if p.is_file() and not p.name.startswith(".") and not (p.parent == raw and p.name in RAW_EXEMPT)
    )


def on_calendar(text: str) -> bool:
    """YYYY-MM-DD 모양의 글이 달력에 있는 날짜인지. 2026-13-99는 모양만 맞다."""
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def registrable(name: str) -> bool:
    m = RAW_NAME.match(name)
    return m is not None and on_calendar(m.group(1)) and name == nfc(name)


def unregistered(root: Path) -> tuple[list[str], list[str]]:
    """목록에 없는 원본을 등록할 수 있는 것과 이름이 규칙과 달라 등록하지 않는 것으로 나눈다.

    등록한 원본은 이름도 바꿀 수 없으므로 이름은 등록하기 전에만 고칠 수 있다.
    """
    known = read_manifest(root)
    new = [name for name in raw_files(root) if name not in known]
    return [name for name in new if registrable(name)], [name for name in new if not registrable(name)]


def misnamed(name: str) -> str:
    if name != nfc(name):
        return f"{nfc(name)}: {DECOMPOSED} 등록한 원본은 이름을 바꿀 수 없어 등록하지 않습니다"
    m = RAW_NAME.match(name)
    if m:
        return f"{name}: 이름의 날짜({m.group(1)})가 달력에 없어 등록하지 않습니다. 이름을 고치세요"
    return f"{name}: 이름이 raw/YYYY-MM-DD-무엇.md 모양이 아니라 등록하지 않습니다. 이름을 고치거나 raw/ 밖으로 옮기세요"


def secret_hits(text: str) -> list[tuple[int, str]]:
    """비밀값으로 보이는 글자가 든 줄의 번호(1부터)와 패턴 종류."""
    return [(n, kind) for n, line in enumerate(text.split("\n"), 1) for kind, pattern in SECRET_PATTERNS if pattern.search(line)]


def read_raw(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8", errors="replace")


def leak_lines(where: str, hits: list[tuple[int, str]], first_line: int = 1) -> list[str]:
    return [f"{where}:{first_line + n - 1}: 비밀값으로 보이는 글자({kind})가 있어 등록하지 않습니다. 고친 뒤 다시 실행하세요" for n, kind in hits]


def raw_leaks(root: Path) -> list[str]:
    """이름은 맞지만 비밀값으로 보이는 글자가 있어 등록하지 않은 원본의 줄."""
    new, _ = unregistered(root)
    return [line for name in new for line in leak_lines(name, secret_hits(read_raw(root, name)))]


def add_raw(root: Path) -> list[str]:
    """목록에 없고 이름이 규칙에 맞고 비밀값으로 보이는 글자가 없는 원본만 덧붙인다. 이미 있는 줄은 고치지 않는다."""
    new = [name for name in unregistered(root)[0] if not secret_hits(read_raw(root, name))]
    if new:
        with (root / MANIFEST).open("a", encoding="utf-8") as f:
            for name in new:
                f.write(f"{sha256(root / name)}  {name}\n")
    return new


def new_records(root: Path, src: Path) -> list[tuple[int, str]]:
    """기록 파일에서 아직 원본으로 들여오지 않은 기록과 그 기록이 시작하는 줄 번호(1부터)."""
    # 같은 기록 파일에서 들여온 원본. 같은 날 다시 들여온 것은 이름 끝에 -2, -3이 붙는다.
    earlier = re.compile(rf"raw/\d{{4}}-\d{{2}}-\d{{2}}{RUN_RAW}{re.escape(nfc(src.stem))}(-\d+)?\.md")
    seen = {
        record.strip()
        for name in read_manifest(root)
        if earlier.fullmatch(name) and (root / name).is_file()  # 지워진 원본은 check가 알린다
        for record in RECORD.split((root / name).read_text(encoding="utf-8"))
    }
    new, line = [], 1
    for record in RECORD.split(src.read_text(encoding="utf-8")):
        if record.strip() and record.strip() not in seen:
            new.append((line, record))
        line += record.count("\n")
    return new


# software-factory가 실행 기록에 남기는 리뷰 지적 메모. 머리 줄 아래 지적마다 두 칸 들여 `- [지문] 지적`으로 적는다
# (software-factory의 pipeline.keyedIssues). 바꾸면 그쪽도 고친다.
REVIEW_NOTE = re.compile(r"^시도 [0-9]+ 리뷰 지적:$")
KEYED_ISSUE = re.compile(r"^  - \[([a-z0-9]+(?:-[a-z0-9]+)*)\] (.*)$")
# 지적 글에서 고친 곳으로 보이는 경로. 후보의 적용 범위로 적는다.
ISSUE_PATH = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.[A-Za-z]{1,5})(?::\d+)?")


RUN_HEAD_DATE = re.compile(r"^### (\d{4}-\d{2}-\d{2})\b")


def finding_runs(root: Path) -> tuple[dict[str, dict[tuple[str, str], tuple[str, str]]], dict[str, list[str]]]:
    """실행 기록 원본의 리뷰 지적 지문. 지문 -> (기록 파일, 실행 머리 줄) -> (원본 이름, 실행 날짜)와 지문 -> 지적 글.

    실행 하나는 기록 파일과 머리 줄로 가린다. 같은 실행에서 여러 번 나온 지문은 한 번으로 센다.
    """
    run_raw = re.compile(rf"raw/\d{{4}}-\d{{2}}-\d{{2}}{RUN_RAW}(.+?)(-\d+)?\.md")
    runs: dict[str, dict[tuple[str, str], tuple[str, str]]] = {}
    issues: dict[str, list[str]] = {}
    for name in raw_files(root):
        m = run_raw.fullmatch(name)
        if not m or not (root / name).is_file():
            continue
        for record in RECORD.split((root / name).read_text(encoding="utf-8")):
            head = record.split("\n", 1)[0].strip()
            date = RUN_HEAD_DATE.match(head)
            in_review = False
            for line in record.splitlines():
                if REVIEW_NOTE.match(line):
                    in_review = True
                    continue
                if not line.startswith("  "):
                    in_review = False
                    continue
                k = KEYED_ISSUE.match(line) if in_review else None
                if k:
                    runs.setdefault(k.group(1), {}).setdefault((m.group(1), head), (name, date.group(1) if date else ""))
                    issues.setdefault(k.group(1), []).append(k.group(2))
    return runs, issues


def retire_candidates(root: Path, used: set[str] | None, today: datetime.date, days: int) -> list[str]:
    """지우거나 고칠지 사람이 다시 볼 규범. 이유가 하나라도 있는 규범을 이유와 함께 적는다.

    - 근거가 모두 약한 방식으로 읽은 원본이다(weak_norms)
    - used를 주면, 승인한 지 days일이 지났는데 쓰인 적이 없다(unused_norms)
    - 규범 본문에 적은 리뷰 지적 지문이 승인한 날 뒤의 실행에서 다시 나왔다. 규범이 막으려던 지적이 계속 나오는 것이다
    효과를 확정하는 것은 이 점검이 아니라 factory replay로 규범을 뺀 쪽과 견준 결과다. 지우는 것은 사람이다.
    """
    reasons: dict[str, list[str]] = {}

    def add(line: str) -> None:
        rel, _, why = line.partition(": ")
        reasons.setdefault(rel, []).append(why)

    for line in weak_norms(root):
        add(line)
    if used is not None:
        for line in unused_norms(root, used, today, days):
            add(line)
    runs, _ = finding_runs(root)
    for path in sorted((root / "norms").glob("*.md")):
        try:
            meta, body = read_page(path)
            approved = meta.get("approved_on", "")
            datetime.date.fromisoformat(approved)
        except (FrontmatterError, ValueError):
            continue  # 머리말과 승인 날짜 문제는 check가 알린다
        if "superseded_by" in meta:
            continue
        rel = nfc(path.relative_to(root).as_posix())
        for key in sorted(runs):
            if not re.search(rf"(?<![a-z0-9-]){re.escape(key)}(?![a-z0-9-])", body):
                continue
            after = [d for _, d in runs[key].values() if d > approved]
            if after:
                add(f"{rel}: 승인({approved}) 뒤에도 본문의 지문 {key}의 리뷰 지적이 실행 {len(after)}개에서 다시 나왔습니다")
    found: list[str] = []
    for rel in sorted(reasons):
        found.append(f"{rel}: 폐기 후보")
        found += [f"  - {why}" for why in reasons[rel]]
    if found:
        found.append("효과는 factory replay로 이 규범을 뺀 쪽과 견줘 확정합니다. 지우거나 고치는 것은 사람이 합니다")
    return found


def repeated_findings(root: Path, least: int = 2) -> list[str]:
    """실행 기록 원본에서 같은 리뷰 지적 지문이 다른 실행 least개 이상에 나왔는데 어느 페이지도 그 지문을 적지 않은 것.

    규범 승격 기준(다른 실행에서 두 번)을 기계로 센다. 후보만 적고 페이지는 쓰지 않는다.
    페이지 본문이나 머리말에 지문을 그대로 적으면 다룬 것으로 보고 다시 적지 않는다.
    """
    runs, issues = finding_runs(root)
    written = "\n".join(
        path.read_text(encoding="utf-8") for d in PAGE_DIRS for path in page_files(root, d)
    )
    found = []
    for key in sorted(runs):
        if len(runs[key]) < least or key in written:
            continue
        sources = sorted({name for name, _ in runs[key].values()})
        paths = sorted({p for text in issues[key] for p in ISSUE_PATH.findall(text)})
        found.append(f"지문 {key}: 다른 실행 {len(runs[key])}개에서 나온 리뷰 지적인데 다룬 페이지가 없습니다")
        found.append(f"  원본: {', '.join(sources)}")
        if paths:
            found.append(f"  경로: {', '.join(paths)}")
        found.append(f"  예: {issues[key][0][:300]}")
    return found


def run_leaks(root: Path, runs: Path) -> list[str]:
    """아직 들여오지 않은 기록 가운데 비밀값으로 보이는 글자가 있는 줄. 줄 번호는 기록 파일 안의 줄이다."""
    return [
        line
        for src in sorted(runs.glob("*.md"))
        for first, record in new_records(root, src)
        for line in leak_lines(src.as_posix(), secret_hits(record), first)
    ]


def collect_runs(root: Path, runs: Path, today: str) -> list[str]:
    """software-factory가 남긴 실행 기록 중 아직 원본에 없는 기록을 원본으로 들여와 등록한다.

    기록 파일은 실행할 때마다 뒤에 덧붙으므로, 앞서 들여온 기록을 뺀 나머지가 그날 날짜의 새 원본이 된다.
    새 기록에 비밀값으로 보이는 글자가 있는 기록 파일은 raw/에 쓰지 않는다. 작업 트리에 남으면 함께 커밋될 수 있다.
    """
    for src in sorted(runs.glob("*.md")):
        stem = nfc(src.stem)
        new = [record for _, record in new_records(root, src)]
        if not new or any(secret_hits(record) for record in new):
            continue
        dst = root / "raw" / f"{today}{RUN_RAW}{stem}.md"
        n = 2
        while dst.exists():
            dst = root / "raw" / f"{today}{RUN_RAW}{stem}-{n}.md"
            n += 1
        dst.write_text("".join(new), encoding="utf-8")
    return add_raw(root)


def uncited(root: Path) -> list[str]:
    """어느 페이지의 sources에도 없는 원본. 아직 요약되지 않은 것이다."""
    cited: set[str] = set()
    for d in PAGE_DIRS:
        for path in page_files(root, d):
            try:
                meta, _ = read_page(path)
            except FrontmatterError:
                continue  # 머리말 문제는 check가 알린다
            cited.update(meta.get("sources", []))
    return [name for name in raw_files(root) if name not in cited]


def stale_norms(root: Path) -> list[str]:
    """근거로 삼은 관찰 페이지가 승인한 날 뒤에 고쳐진 규범. 규범이 아직 맞는지 사람이 다시 읽어야 한다.

    구조 검사에 넣지 않는다. 넣으면 에이전트가 관찰 페이지를 고칠 때마다 자기가 풀 수 없는 문제로 검증이 실패한다.
    """
    changed: dict[str, str] = {}  # 관찰 페이지의 경로 -> updated
    for path in page_files(root, "wiki"):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        changed[nfc(path.relative_to(root).as_posix())] = meta.get("updated", "")
    found: list[str] = []
    for path in sorted((root / "norms").glob("*.md")):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue
        approved = meta.get("approved_on", "")
        if "superseded_by" in meta or not DATE.match(approved):
            continue  # 대체된 규범은 software-factory가 문맥에 넣지 않는다
        rel = nfc(path.relative_to(root).as_posix())
        for src in meta.get("sources", []):
            if DATE.match(changed.get(src, "")) and changed[src] > approved:
                found.append(f"{rel}: 근거 {src}가 승인한 날({approved}) 뒤인 {changed[src]}에 고쳐졌습니다. 규범을 다시 읽고 approved_on을 고치세요")
    return found


def unused_norms(root: Path, used: set[str], today: datetime.date, days: int) -> list[str]:
    """승인한 지 days일이 지났는데 used(실행마다 문맥에 넣은 규범 파일 이름)에 없는 규범.

    software-factory는 제목이 일감 글에 나올 때만 규범을 지시에 넣으므로, 제목이 맞지 않으면 승인한 규범이 한 번도 쓰이지 않는다.
    used를 만드는 쪽이 기간을 자르고, days는 새로 승인한 규범을 봐주는 기간이다.
    """
    names = {nfc(name.strip()) for name in used}
    found: list[str] = []
    for path in sorted((root / "norms").glob("*.md")):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        if "superseded_by" in meta or nfc(path.name) in names:
            continue  # 대체된 규범은 software-factory가 문맥에 넣지 않는다
        try:
            approved = datetime.date.fromisoformat(meta.get("approved_on", ""))
        except ValueError:
            continue  # 승인 날짜 문제는 check가 알린다
        if (today - approved).days >= days:
            rel = nfc(path.relative_to(root).as_posix())
            found.append(f"{rel}: 지난 {days}일의 사용 기록에 없습니다 (승인 {approved}). 제목을 일감 글에 나올 낱말로 바꾸거나 superseded_by로 대체 표시를 하세요")
    return found


def overdue(root: Path, today: datetime.date) -> list[str]:
    """review_after가 오늘이거나 그 전인 유효한 페이지. 근거가 그대로여도 바깥 사정이 바뀌어 낡는 페이지를 다시 보게 한다.

    구조 검사에 넣지 않는다. 넣으면 날짜가 지나는 것만으로 모든 에이전트의 검증이 실패한다.
    """
    found: list[str] = []
    for d in PAGE_DIRS:
        for path in page_files(root, d):
            try:
                meta, _ = read_page(path)
            except FrontmatterError:
                continue  # 머리말 문제는 check가 알린다
            if "superseded_by" in meta:
                continue  # 대체된 페이지는 문맥과 목차의 유효한 페이지가 아니다
            due = meta.get("review_after", "")
            if not (DATE.match(due) and on_calendar(due)):
                continue  # 키가 없거나, 날짜 문제는 check가 알린다. fromisoformat은 20261201 같은 모양도 읽는다
            due = datetime.date.fromisoformat(due)
            if due <= today:
                rel = nfc(path.relative_to(root).as_posix())
                found.append(f"{rel}: 재확인 기한({due})이 지났습니다. 원본과 바깥 사정이 바뀌었는지 다시 확인하고 review_after를 새 날짜로 고치세요")
    return found


def read_reading(root: Path) -> tuple[dict[str, str], list[str]]:
    """원본마다 읽은 방식(raw/파일.md -> 방식)과 읽지 못한 줄. `#`로 시작하는 줄은 설명이다."""
    ways: dict[str, str] = {}
    first: dict[str, int] = {}  # 원본 -> 처음 나온 줄 번호
    problems: list[str] = []
    path = root / READING
    if not path.exists():
        return ways, problems
    present = {nfc(name) for name in raw_files(root)}
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        name, arrow, way = (part.strip() for part in line.partition("->"))
        name = nfc(name)
        if not (arrow and name and way):
            problems.append(f"{READING}: {n}번째 줄이 `raw/파일.md -> 읽은 방식` 모양이 아닙니다: {line!r}")
        elif way not in READ_WAYS:
            problems.append(f"{READING}: {n}번째 줄의 읽은 방식 {way!r}은 {', '.join(READ_WAYS)} 가운데 하나여야 합니다")
        elif name not in present:
            problems.append(f"{READING}: {n}번째 줄의 원본 {name}가 없습니다")
        elif name in first:
            problems.append(f"{READING}: {n}번째 줄의 원본 {name}는 {first[name]}번째 줄에 이미 있습니다. 한 줄만 남기세요")
        else:
            ways[name] = way
            first[name] = n
    return ways, problems


def weak_norms(root: Path) -> list[str]:
    """근거 사슬 끝의 원본(규범이 적은 원본과 근거 관찰 페이지의 원본)이 모두 약한 방식으로 읽은 것인 규범.

    규범은 팩토리의 지시에 들어가므로 초록만 읽은 숫자가 규범의 유일한 근거가 되면 사람이 다시 봐야 한다.
    읽은 방식이 적히지 않은 원본이나, 근거 원본을 읽지 못한 관찰 페이지(머리말이 깨졌거나 sources가 없거나 파일이 없음)가
    하나라도 있으면 적지 않는다. 모르는 것을 약한 것으로 세지 않는다.
    """
    ways, problems = read_reading(root)
    page_sources: dict[str, list[str]] = {}  # 관찰 페이지의 경로 -> 근거 원본
    for path in page_files(root, "wiki"):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        if meta.get("sources"):
            page_sources[nfc(path.relative_to(root).as_posix())] = meta["sources"]
    for path in sorted((root / "norms").glob("*.md")):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue
        if "superseded_by" in meta:
            continue  # 대체된 규범은 software-factory가 문맥에 넣지 않는다
        if any(src.startswith("wiki/") and src not in page_sources for src in meta.get("sources", [])):
            continue  # 근거 원본을 읽지 못한 관찰 페이지가 있으면 약한지 모른다
        ends: set[str] = set()
        for src in meta.get("sources", []):
            ends.update(page_sources.get(src, []) if src.startswith("wiki/") else [src])
        if ends and all(ways.get(name) in WEAK_WAYS for name in ends):
            rel = nfc(path.relative_to(root).as_posix())
            listed = ", ".join(f"{name} {ways[name]}" for name in sorted(ends))
            problems.append(f"{rel}: 근거 원본이 모두 약한 방식으로 읽은 것입니다 ({listed}). 원문을 읽은 원본을 근거에 더하거나 규범을 다시 보세요")
    return problems


def section_items(body: str, heading: str) -> list[str]:
    """`## heading` 절에서 줄 맨 앞이 `- `인 항목의 글. 들여쓴 줄은 앞 항목의 일부라 세지 않고, 코드 블록 안은 보지 않는다."""
    items: list[str] = []
    inside = False
    for line in prose_lines(body):
        if line.startswith("## "):
            inside = line[3:].strip() == heading
        elif inside and line.startswith("- "):
            items.append(line[2:].strip())
    return items


def short(text: str) -> str:
    """한 줄 출력에 넣으려고 SHORT_ITEM글자에서 자른다."""
    return text if len(text) <= SHORT_ITEM else text[:SHORT_ITEM] + "…"


def conflicts(root: Path) -> tuple[list[str], list[str]]:
    """유효한 관찰 페이지의 `## 어긋나는 것` 항목과, 그런 페이지를 근거로 둔 유효한 규범.

    어긋남을 고르거나 풀지 않는다. 관찰 페이지에 둘 다 적힌 것은 정상이고, 그것을 근거로 둔 규범만 사람이 볼 일이다.
    """
    pages: list[str] = []
    counts: dict[str, int] = {}  # 관찰 페이지의 경로 -> 어긋나는 것 항목 수
    for path in page_files(root, "wiki"):
        try:
            meta, body = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        if "superseded_by" in meta:
            continue
        rel = nfc(path.relative_to(root).as_posix())
        items = section_items(body, CONFLICTS)
        pages += [f"{rel}: {CONFLICTS}: {short(item)}" for item in items]
        if items:
            counts[rel] = len(items)
    norms: list[str] = []
    for path in sorted((root / "norms").glob("*.md")):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue
        if "superseded_by" in meta:
            continue  # 대체된 규범은 software-factory가 문맥에 넣지 않는다
        rel = nfc(path.relative_to(root).as_posix())
        for src in meta.get("sources", []):
            if src in counts:
                norms.append(f"{rel}: 근거 {src}에 {CONFLICTS} {counts[src]}건이 열려 있습니다. 규범이 어느 쪽을 따르는지 사람이 확인하세요")
    return pages, norms


def grams(text: str, n: int) -> set[str]:
    """공백을 뺀 n글자 조각. 한국어는 조사가 낱말에 붙어 낱말 집합으로는 같은 말도 겹치지 않는다."""
    text = re.sub(r"\s+", "", nfc(text).lower())
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a or b else 0.0


def candidates(root: Path) -> tuple[list[str], list[str]]:
    """여러 관찰 페이지의 `## 규범 후보`에서 비슷한 항목끼리 묶는다.

    근거 원본이 겹치지 않는 두 페이지에서 나온 묶음은 승격 기준(서로 다른 원본에서 두 번)을 채운 듯한 것으로 앞 목록에,
    근거가 겹치는 페이지끼리의 묶음은 같은 원본을 나눠 요약한 것일 수 있어 뒤 목록에 둔다. 올릴지는 사람이 정한다.
    """
    items: list[tuple[str, str, set[str]]] = []  # (페이지 경로, 항목, 2글자 조각)
    sources: dict[str, set[str]] = {}  # 페이지 경로 -> 근거 원본
    for path in page_files(root, "wiki"):
        try:
            meta, body = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        if "superseded_by" in meta:
            continue
        rel = nfc(path.relative_to(root).as_posix())
        sources[rel] = set(meta.get("sources", []))
        items += [(rel, item, grams(item, 2)) for item in section_items(body, CANDIDATES)]
    group = list(range(len(items)))  # 항목 번호 -> 묶음의 대표 번호

    def head(i: int) -> int:
        while group[i] != i:
            i = group[i]
        return i

    for i, j in itertools.combinations(range(len(items)), 2):
        if items[i][0] != items[j][0] and jaccard(items[i][2], items[j][2]) >= CANDIDATE_SIMILARITY:
            group[head(j)] = head(i)
    members: dict[int, list[int]] = {}
    for i in range(len(items)):
        members.setdefault(head(i), []).append(i)
    ready: list[str] = []
    rest: list[str] = []
    for found in members.values():
        pages = sorted({items[i][0] for i in found})
        if len(pages) < 2:
            continue
        where, first = ", ".join(pages), short(items[found[0]][1])
        if any(not sources[a] & sources[b] for a, b in itertools.combinations(pages, 2)):
            ready.append(f"{where}: 비슷한 규범 후보 {len(found)}건이 서로 다른 원본에서 나왔습니다. 규범으로 올릴지 사람이 보세요: {first}")
        else:
            rest.append(f"{where}: 비슷한 규범 후보 {len(found)}건. 근거 원본이 겹쳐 서로 다른 원본으로 세지 않습니다: {first}")
    return ready, rest


def compression(root: Path) -> tuple[list[str], str]:
    """근거 원본보다 큰 유효한 관찰 페이지와, 위키 전체의 페이지 합 대 근거 원본 합 한 줄.

    바이트는 파일 전체(머리말 포함)다. 페이지는 자기 근거의 합으로 나누고, 전체 합에서는 원본을 한 번씩만 센다.
    """
    over: list[str] = []
    pages = page_bytes = 0
    used: set[str] = set()
    for path in page_files(root, "wiki"):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        # 없는 근거는 check가 알린다. 0바이트 원본은 비율의 분모가 되지 못해 없는 근거처럼 뺀다.
        present = [src for src in meta.get("sources", []) if (root / src).is_file() and (root / src).stat().st_size]
        if "superseded_by" in meta or not present:
            continue
        size = len(path.read_bytes())
        raw = sum(len((root / src).read_bytes()) for src in present)
        pages, page_bytes = pages + 1, page_bytes + size
        used.update(present)
        if size / raw > MAX_SUMMARY_RATIO:
            rel = nfc(path.relative_to(root).as_posix())
            over.append(f"{rel}: 페이지가 {size}바이트로 근거 원본 합({raw}바이트)보다 큽니다 (비율 {size / raw:.2f}). 요약이 원본보다 길면 줄이세요")
    raw_bytes = sum(len((root / src).read_bytes()) for src in used)
    ratio = page_bytes / raw_bytes if raw_bytes else 0.0
    return over, f"wiki/: 관찰 페이지 {pages}개 합 {page_bytes}바이트, 근거 원본 {len(used)}개 합 {raw_bytes}바이트 (비율 {ratio:.2f})"


def similar_pages(root: Path) -> list[str]:
    """본문이나 제목이 거의 같은 유효한 페이지 쌍. 같은 주제를 날짜만 달리해 다시 쓴 페이지를 사람이 합칠지 보게 한다."""
    pages: list[tuple[str, str, set[str]]] = []  # (경로, 제목, 본문의 3글자 조각)
    for d in PAGE_DIRS:
        for path in page_files(root, d):
            try:
                meta, body = read_page(path)
            except FrontmatterError:
                continue  # 머리말 문제는 check가 알린다
            if "superseded_by" not in meta:
                pages.append((nfc(path.relative_to(root).as_posix()), nfc(path.stem), grams(body, 3)))
    found: list[str] = []
    for (a, a_title, a_body), (b, b_title, b_body) in itertools.combinations(sorted(pages), 2):
        body = jaccard(a_body, b_body)
        if body >= SIMILAR_BODY:
            found.append(f"{a}: {b}와 본문이 비슷합니다 (3글자 조각 겹침 {body:.2f}). 한 주제면 합치거나 superseded_by로 대체 표시를 하세요")
        title = difflib.SequenceMatcher(None, a_title, b_title).ratio()
        if title >= SIMILAR_TITLE:
            found.append(f"{a}: {b}와 제목이 비슷합니다 (비율 {title:.2f}). 같은 주제인지 확인하세요")
    return found


def linked_titles(root: Path) -> set[str]:
    """유효한 페이지(wiki/, norms/에서 대체되지 않은 것)의 본문 링크가 가리키는 제목. 목차와 자기 링크는 뺀다.

    대체된 페이지는 문맥에도 목차의 유효한 페이지에도 없어 그 링크를 따라 닿는 사람이 없다고 본다.
    """
    found: set[str] = set()
    for d in PAGE_DIRS:
        for path in page_files(root, d):
            try:
                meta, body = read_page(path)
            except FrontmatterError:
                continue  # 머리말 문제는 check가 알린다
            if "superseded_by" not in meta:
                found.update(name for name in links(body) if name != nfc(path.stem))
    return found


def orphans(root: Path) -> list[str]:
    """목차 말고는 어느 유효한 페이지도 가리키지 않는 유효한 관찰 페이지.

    규범은 링크가 아니라 제목으로 문맥에 들어가므로 보지 않는다. 구조 검사에 넣지 않는다. 넣으면 지금 있는 페이지가 걸려
    모든 에이전트의 검증이 실패한다.
    """
    linked = linked_titles(root)
    found: list[str] = []
    for path in page_files(root, "wiki"):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue
        title = nfc(path.stem)
        if "superseded_by" not in meta and title not in linked:
            rel = nfc(path.relative_to(root).as_posix())
            found.append(f"{rel}: 목차 말고 이 페이지를 가리키는 페이지가 없습니다. 관련 페이지에서 [[{title}]]로 잇거나 superseded_by로 대체 표시를 하세요")
    return found


def cold(root: Path, today: datetime.date, days: int) -> list[str]:
    """updated가 days일 이상 지났고, 목차 말고 가리키는 페이지도 근거로 삼은 유효한 규범도 없는 유효한 관찰 페이지.

    위키 안에는 페이지를 읽은 기록이 없어 링크와 규범 근거로 쓰임을 가늠한다. 지우지 않고 사람이 고칠지 대체할지 정하게 적기만 한다.
    """
    linked = linked_titles(root)
    cited: set[str] = set()  # 유효한 규범이 근거로 삼은 관찰 페이지의 경로
    for path in sorted((root / "norms").glob("*.md")):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        if "superseded_by" not in meta:
            cited.update(meta.get("sources", []))
    found: list[str] = []
    for path in page_files(root, "wiki"):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        rel = nfc(path.relative_to(root).as_posix())
        updated = meta.get("updated", "")
        if "superseded_by" in meta or nfc(path.stem) in linked or rel in cited:
            continue
        if not (DATE.match(updated) and on_calendar(updated)):
            continue  # 날짜 문제는 check가 알린다
        if (today - datetime.date.fromisoformat(updated)).days >= days:
            found.append(f"{rel}: {days}일 이상 고치지 않았고(updated {updated}) 목차 말고 가리키는 페이지도 근거로 삼은 규범도 없습니다. 아직 맞는지 보고 고치거나 superseded_by로 대체 표시를 하세요")
    return found


def newer_sources(root: Path) -> list[str]:
    """유효한 관찰 페이지보다 나중 날짜의 원본 가운데 그 페이지가 근거로 삼지 않았고 글에 페이지 제목이 나오는 것.

    원본은 등록 뒤 바뀌지 않으므로 같은 주제의 새 원본이 들어온 것이 페이지가 낡았을 수 있다는 신호다.
    제목은 software-factory가 규범을 고를 때처럼 Go 소문자로 견준다. 새 원본이 내용을 바꾸는지는 사람이 본다.
    """
    texts: dict[str, str] = {}  # 이름에 날짜가 있는 원본 -> 조합형 소문자 글
    for name in raw_files(root):
        if registrable(nfc(name)):
            try:
                texts[nfc(name)] = go_lower(nfc((root / name).read_bytes().decode("utf-8")))
            except UnicodeDecodeError:
                continue  # 글로 읽지 못하는 원본은 제목이 나오는지 볼 수 없다
    found: list[str] = []
    for path in page_files(root, "wiki"):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        title, updated = nfc(path.stem), meta.get("updated", "")
        if "superseded_by" in meta or len(title) < MIN_NORM_TITLE or not (DATE.match(updated) and on_calendar(updated)):
            continue  # 날짜 문제는 check가 알린다. 한 글자 제목은 아무 글에나 나온다
        rel = nfc(path.relative_to(root).as_posix())
        for name, text in texts.items():
            if name[4:14] > updated and name not in meta.get("sources", []) and go_lower(title) in text:
                found.append(f"{rel}: 페이지보다 나중에 들어온 원본 {name}가 제목 「{title}」을 언급합니다 (updated {updated}). 새 원본이 이 페이지의 내용을 바꾸는지 보고, 반영하면 sources와 updated를 고치세요")
    return found


def superseded(root: Path) -> tuple[list[str], list[str]]:
    """대체된 페이지마다 대신하는 페이지 한 줄(이력)과, 대체한 옛 페이지를 본문에서 가리키지 않는 대신하는 페이지.

    받아들인 기록은 고치지 않고 대체하며 두 기록이 서로 가리켜야 무엇이 언제 바뀌었는지 남는다.
    대체된 쪽의 superseded_by는 구조 검사가 보고, 이 점검은 반대 방향을 본다. 대상이 없는 superseded_by는 check가 알린다.
    """
    pages: dict[str, tuple[str, dict, str]] = {}  # 제목 -> (경로, 머리말, 본문)
    for d in PAGE_DIRS:
        for path in page_files(root, d):
            try:
                meta, body = read_page(path)
            except FrontmatterError:
                continue  # 머리말 문제는 check가 알린다
            pages.setdefault(nfc(path.stem), (nfc(path.relative_to(root).as_posix()), meta, body))
    history: list[str] = []
    missing: list[str] = []
    for title, (rel, meta, _) in sorted(pages.items(), key=lambda item: item[1][0]):
        by = meta.get("superseded_by")
        if by is None or by == title or by not in pages:
            continue
        by_rel, _, by_body = pages[by]
        history.append(f"{rel}: {by_rel}가 대신합니다")
        if title not in links(by_body):
            missing.append(f"{by_rel}: 대체한 페이지 [[{title}]]을 본문에서 가리키지 않습니다. 무엇이 바뀌었는지 경위를 적으며 [[{title}]]으로 이으세요")
    return history, sorted(missing)


def positive_days(text: str) -> int:
    days = int(text)
    if days < 1:
        raise argparse.ArgumentTypeError(f"날수는 1 이상이어야 합니다: {text}")
    return days


def co_trigger(root: Path, max_bytes: int) -> list[str]:
    """제목이 다른 규범의 제목 안에 들어 있어 늘 함께 지시에 들어가는 규범과, 그 묶음이 문맥 예산을 넘는 경우.

    software-factory는 제목(소문자)이 일감 글에 나오는 규범을 이름순으로 `## 파일 이름` 머리와 함께 이어 붙이고,
    합이 max_bytes를 넘게 하는 규범은 지시에서 뺀다 (internal/localmd/memory.go의 Context).
    B의 제목에 A의 제목이 들어 있으면 B가 들어가는 일감에는 A도 반드시 들어간다. 일감마다 붙는 실행 기록의 몫은 세지 않는다.
    """
    sizes: dict[str, int] = {}  # 대체되지 않은 규범의 제목 -> 문맥에서 차지하는 바이트
    for path in sorted((root / "norms").glob("*.md")):
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        title = nfc(path.stem)
        if "superseded_by" in meta or len(title) < MIN_NORM_TITLE:
            continue  # software-factory가 문맥에 넣지 않는 규범
        text = path.read_bytes().decode("utf-8").strip(GO_SPACE)
        sizes[title] = len(f"## {path.name}\n\n{text}\n\n".encode("utf-8"))
    found: list[str] = []
    for title in sorted(sizes):
        inside = [other for other in sorted(sizes) if other != title and go_lower(other) in go_lower(title)]
        for other in inside:
            found.append(f"norms/{title}.md: 제목에 규범 「{other}」의 제목이 들어 있어 이 규범이 들어가는 일감에는 norms/{other}.md도 함께 들어갑니다")
        total = sizes[title] + sum(sizes[other] for other in inside)
        if inside and 0 < max_bytes < total:  # 팩토리는 MaxBytes가 0 이하이면 상한을 걸지 않는다
            together = ", ".join(f"norms/{other}.md" for other in inside)
            found.append(f"norms/{title}.md: 이 규범이 들어가는 일감에 함께 들어가는 규범({together})과 합이 {total}바이트입니다 (예산 {max_bytes}바이트). software-factory가 이름순으로 담다가 넘는 규범을 지시에서 뺍니다")
    return found


def norm_effect(root: Path, text: str, name: str) -> tuple[list[str], list[str]]:
    """규범마다 들어간 실행(dropped=0)과 발동했지만 예산 때문에 빠진 실행(dropped=1)의 결과를 나란히 적는다.

    text는 실행마다 문맥에 오른 페이지 한 줄씩의 TSV이고 첫 줄이 머리줄이다. name은 문제 줄에 붙일 입력 이름이다.
    표만 내고 해석하지 않는다. 한쪽이라도 MIN_EFFECT_RUNS건이 안 되면 판단 불가로 적는다.
    읽지 못한 행이 있으면 표 없이 그 행들을 돌려준다.
    """
    lines = text.removeprefix("\ufeff").splitlines()  # 표 도구가 붙이는 BOM
    header = [cell.strip() for cell in lines[0].split("\t")] if lines else []
    missing = [column for column in EFFECT_COLUMNS if column not in header]
    if missing:
        return [], [f"{name}:1: 머리줄에 {', '.join(missing)} 열이 없습니다"]
    at = {column: header.index(column) for column in EFFECT_COLUMNS}
    runs: dict[str, dict[str, list[tuple[bool, int]]]] = {}  # 규범 파일 이름 -> dropped -> (published인지, 시도 수)
    problems: list[str] = []
    for n, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        cells = line.split("\t")
        if len(cells) < len(header):
            problems.append(f"{name}:{n}: 열이 {len(cells)}개입니다. 머리줄은 {len(header)}개입니다")
            continue
        page, dropped, outcome, attempts = (cells[at[column]].strip() for column in EFFECT_COLUMNS)
        if dropped not in ("0", "1"):
            problems.append(f"{name}:{n}: dropped는 0이나 1이어야 합니다: {dropped!r}")
        elif not (attempts.isascii() and attempts.isdigit() and int(attempts) >= 1):
            problems.append(f"{name}:{n}: attempts는 1 이상의 정수여야 합니다: {attempts!r}")
        elif outcome not in OUTCOMES:
            problems.append(f"{name}:{n}: outcome은 {', '.join(OUTCOMES)} 가운데 하나여야 합니다: {outcome!r}")
        else:
            runs.setdefault(nfc(page), {"0": [], "1": []})[dropped].append((outcome == "published", int(attempts)))
    if problems:
        return [], problems

    def summary(results: list[tuple[bool, int]]) -> str:
        # 사사오입. round()는 12.5를 12로 내리는 은행가 반올림이다. 정수로 셈해 부동소수 오차를 피한다.
        published = (200 * sum(ok for ok, _ in results) + len(results)) // (2 * len(results))
        return f"{len(results)}건 published {published}% 평균 시도 {sum(n for _, n in results) / len(results):.1f}"

    report: list[str] = []
    for path in sorted((root / "norms").glob("*.md")):
        found = runs.get(nfc(path.name))
        if found is None:
            continue
        try:
            meta, _ = read_page(path)
        except FrontmatterError:
            continue  # 머리말 문제는 check가 알린다
        rel = nfc(path.relative_to(root).as_posix())
        used, dropped = found["0"], found["1"]
        approved = f"(승인 {meta.get('approved_on', '')})"
        if len(used) < MIN_EFFECT_RUNS or len(dropped) < MIN_EFFECT_RUNS:
            report.append(f"{rel}: 판단 불가 (들어간 실행 {len(used)}건, 빠진 실행 {len(dropped)}건. 각 {MIN_EFFECT_RUNS}건 이상일 때만 비교합니다) {approved}")
        else:
            report.append(f"{rel}: 들어간 실행 {summary(used)}, 빠진 실행 {summary(dropped)} {approved}")
    return report, problems


def check(root: Path) -> list[str]:
    problems: list[str] = []
    pages: dict[str, str] = {}   # 제목 -> 경로
    bodies: dict[str, str] = {}  # 경로 -> 본문
    cited: dict[str, list[str]] = {}  # 경로 -> 근거로 적은 경로
    replaced: dict[str, str] = {}  # 대체된 페이지의 제목 -> 대신하는 페이지의 제목

    retired, unread = read_retired(root)
    problems += unread

    manifest = read_manifest(root)
    on_disk = set(raw_files(root))
    # 근거와 링크는 조합형으로 견준다. 자모가 풀린 이름은 그 파일에서 한 번만 알린다.
    present = {nfc(name) for name in on_disk}
    new, bad = unregistered(root)
    for name in new:
        problems.append(f"{name}: 원본 목록({MANIFEST})에 없습니다. `tools/lint.py --add-raw`로 등록하세요")
    problems += [misnamed(name) for name in bad]
    for name, digest in sorted(manifest.items()):
        if name not in on_disk:
            problems.append(f"{name}: 원본 목록에 있는데 파일이 없습니다. 원본은 지우지 않습니다")
        elif sha256(root / name) != digest:
            problems.append(f"{name}: 등록한 뒤에 내용이 바뀌었습니다. 원본은 고치지 않습니다")

    for kind in PAGE_DIRS:
        folder = root / kind
        if not folder.is_dir():
            continue
        # 바로 아래 파일만 페이지다. norms/runs/에는 software-factory의 실행 기록이 쌓인다.
        for path in sorted(folder.rglob("*.md")):
            rel = path.relative_to(root).as_posix()
            if path.parent != folder and not rel.startswith(RUNS):
                problems.append(f"{rel}: 하위 폴더의 글은 검사도 받지 않고 목차에서도 닿지 않습니다. {kind}/ 바로 아래에 두세요")
        for path in sorted(folder.glob("*.md")):
            rel = nfc(path.relative_to(root).as_posix())
            if rel == INDEX:
                continue
            present.add(rel)
            stem = nfc(path.stem)
            if stem != path.stem:
                problems.append(f"{rel}: {DECOMPOSED}")
            try:
                meta, body = read_page(path)
            except FrontmatterError as e:
                problems.append(f"{rel}: {e}")
                continue
            bodies[rel] = body
            for key in sorted(REQUIRED[kind] - meta.keys()):
                problems.append(f"{rel}: frontmatter에 {key}가 없습니다")
            for key in sorted(meta.keys() - REQUIRED[kind] - OPTIONAL):
                problems.append(f"{rel}: frontmatter의 {key}는 모르는 항목입니다")
            for key in sorted(DATE_KEYS & meta.keys()):
                if not DATE.match(meta[key]):
                    problems.append(f"{rel}: {key}는 YYYY-MM-DD여야 합니다: {meta[key]!r}")
                elif not on_calendar(meta[key]):
                    problems.append(f"{rel}: {key}가 달력에 없는 날짜입니다: {meta[key]!r}")
            if "approved_by" in meta and not meta["approved_by"]:
                problems.append(f"{rel}: approved_by가 비어 있습니다")
            title = meta.get("title", "")
            if title != stem:
                problems.append(f"{rel}: title({title!r})이 파일 이름({stem!r})과 다릅니다")
            elif title in pages:
                problems.append(f"{rel}: 제목이 {pages[title]}와 겹칩니다")
            else:
                pages[title] = rel
                if "superseded_by" in meta:
                    replaced[title] = meta["superseded_by"]
                elif kind == "norms" and len(title) < MIN_NORM_TITLE:
                    problems.append(f"{rel}: 제목이 {MIN_NORM_TITLE}글자보다 짧아 software-factory가 어느 일감의 지시에도 넣지 않습니다. 일감 글에 나올 낱말로 바꾸세요")
                elif kind == "norms" and any(title.lower() in heading for heading in TASK_HEADINGS):
                    problems.append(f"{rel}: 제목 {title!r}은 일감마다 있는 절 제목에 들어 있어 software-factory가 모든 일감의 지시에 넣습니다. 이 규범이 필요한 일감에만 나올 낱말로 바꾸세요")
            sources = cited[rel] = meta.get("sources", [])
            if "sources" in meta and not sources:
                problems.append(f"{rel}: sources가 비어 있습니다. 근거 없는 페이지는 두지 않습니다")
            for src in sources:
                if not src.startswith(SOURCE_PREFIX[kind]):
                    problems.append(f"{rel}: 근거 {src}는 {' 또는 '.join(SOURCE_PREFIX[kind])} 아래여야 합니다")
                elif src not in present and not (root / src).is_file():
                    problems.append(f"{rel}: 근거 {src}가 없습니다")
                # 원본 이름의 날짜는 원본이 들어온 날이라 그 원본을 요약한 페이지는 그 전에 고쳐졌을 수 없다.
                # 날짜 문제는 위에서 알렸으므로 updated가 달력의 날짜일 때만 견준다.
                came = RAW_NAME.match(src)
                updated = meta.get("updated", "")
                if came and DATE.match(updated) and on_calendar(updated) and updated < came.group(1):
                    problems.append(f"{rel}: updated({updated})가 근거 {src}의 날짜({came.group(1)})보다 이릅니다. 근거를 더한 날로 updated를 고치세요")
            # 본문이 적은 원본이 sources에 없으면 --uncited, --weak-norms, --compression이 그 근거를 세지 못한다.
            for src in raw_mentions(body):
                if src not in sources:
                    problems.append(f"{rel}: 본문이 적은 원본 {src}가 sources에 없습니다. sources에 더하거나 본문에서 빼세요. 이름 규칙 예시라면 펜스 코드 블록(```)에 두세요")
            # 링크의 대상 이름은 옛 기록 페이지의 제목일 수 있으므로 빼고 본다.
            text = LINK.sub("", f"{title}\n{body}")
            declared = meta.get("old_terms", [])
            for term in declared:
                if term not in retired:
                    problems.append(f"{rel}: old_terms의 {term!r}은 퇴역 용어 목록({RETIRED})에 없습니다")
                elif not uses(text, term):
                    problems.append(f"{rel}: old_terms의 {term!r}을 이 페이지가 쓰지 않습니다. old_terms에서 지우세요")
            for term, now in retired.items():
                if term not in declared and uses(text, term):
                    problems.append(f"{rel}: 퇴역한 용어 {term!r}을 씁니다. 지금 용어는 {now!r}입니다. 옛 기록이라 그대로 두는 페이지면 frontmatter의 old_terms에 적으세요")
            lines = body.strip().count("\n") + 1
            if lines > MAX_LINES[kind]:
                problems.append(f"{rel}: 본문이 {lines}줄입니다 (상한 {MAX_LINES[kind]}줄). 나누거나 줄이세요")
            if kind == "norms" and "superseded_by" not in meta:
                size = len(path.read_bytes())
                if size > MAX_NORM_BYTES:
                    problems.append(f"{rel}: 파일이 {size}바이트입니다 (상한 {MAX_NORM_BYTES}바이트). software-factory의 문맥 상한(max_bytes)을 넘겨 지시에서 빠질 수 있습니다. 나누거나 줄이세요")

    for title, by in sorted(replaced.items()):
        if by == title or by not in pages:
            problems.append(f"{pages[title]}: superseded_by({by!r})에 해당하는 다른 페이지가 없습니다")
        elif by in replaced:
            problems.append(f"{pages[title]}: superseded_by가 가리키는 [[{by}]]도 대체된 페이지입니다. 지금 유효한 페이지를 적으세요")

    by_path = {rel: title for title, rel in pages.items()}

    def stale(name: str | None, rel: str) -> bool:
        """rel의 페이지가 name을 링크나 근거로 가리키면 낡은 내용이 계속 읽히는지.

        대체된 페이지를 유효한 페이지가 가리킬 때다. 대신하는 페이지가 옛 페이지를 가리키는 것(경위 설명)은 둔다.
        """
        me = by_path.get(rel)
        return name in replaced and me not in replaced and replaced[name] != me

    for rel, body in bodies.items():
        for name in links(body):
            if name not in pages:
                problems.append(f"{rel}: [[{name}]]에 해당하는 페이지가 없습니다")
            elif stale(name, rel):
                problems.append(f"{rel}: [[{name}]]은 대체된 페이지입니다. [[{replaced[name]}]]을 가리키세요")
    # 규범은 wiki/ 페이지를 근거로 적을 수 있다. 원본(raw/)은 페이지가 아니라 by_path에 없다.
    for rel, sources in cited.items():
        for src in sources:
            name = by_path.get(src)
            if stale(name, rel):
                problems.append(f"{rel}: 근거 {src}는 대체된 페이지입니다. [[{replaced[name]}]]을 근거로 삼으세요")

    for rel in RULE_DOCS:
        if (root / rel).is_file():
            problems += retired_in(rel, (root / rel).read_text(encoding="utf-8"), retired)

    index = root / INDEX
    if not index.is_file():
        problems.append(f"{INDEX}: 없습니다")
    else:
        index_text = nfc(index.read_text(encoding="utf-8"))
        problems += retired_in(INDEX, index_text, retired)
        listed = links(index_text)
        for name in listed:
            if name not in pages:
                problems.append(f"{INDEX}: [[{name}]]에 해당하는 페이지가 없습니다")
        for title in sorted(pages.keys() - set(listed)):
            problems.append(f"{INDEX}: {pages[title]}가 목차에 없습니다")
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="위키 구조 검사")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    # main은 점검 하나만 돌린다. 둘 이상을 주면 앞의 것만 돌고 나머지는 조용히 빠지므로 argparse가 오류로 끝낸다.
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--add-raw", action="store_true", help="목록에 없는 원본을 등록한다")
    task.add_argument("--uncited", action="store_true", help="어느 페이지도 근거로 삼지 않은 원본이 있으면 적고 1로 끝난다")
    task.add_argument("--stale-norms", action="store_true", help="근거 관찰 페이지가 승인 뒤에 고쳐진 규범이 있으면 적고 1로 끝난다")
    task.add_argument("--collect-runs", type=Path, metavar="폴더", help="software-factory의 실행 기록 폴더에서 새 기록을 원본으로 들여온다")
    task.add_argument("--repeated-findings", action="store_true", help="실행 기록 원본에서 다른 실행 둘 이상에 나온 리뷰 지적 지문 중 어느 페이지도 다루지 않은 것이 있으면 적고 1로 끝난다")
    task.add_argument("--retire-candidates", nargs="?", const="", metavar="파일", help="약한 근거, 승인 뒤에도 다시 나온 리뷰 지적 지문, (쓰인 규범 파일 이름 목록을 주면) 쓰이지 않음을 묶어 폐기 후보 규범을 적고, 있으면 1로 끝난다")
    task.add_argument("--unused-norms", metavar="파일", help="한 줄에 하나씩 적은 쓰인 규범 파일 이름(-는 표준 입력)에 없는 규범이 있으면 적고 1로 끝난다")
    parser.add_argument("--since-days", type=int, default=90, metavar="일", help="--unused-norms와 --retire-candidates에서 승인한 지 이 날수가 안 된 규범은 적지 않는다 (기본 90)")
    task.add_argument("--conflicts", action="store_true", help="관찰 페이지의 「어긋나는 것」 항목을 적고, 그런 페이지를 근거로 둔 규범이 있으면 1로 끝난다")
    task.add_argument("--candidates", action="store_true", help="관찰 페이지들의 비슷한 규범 후보를 묶어 적고, 서로 다른 원본에서 나온 묶음이 있으면 1로 끝난다")
    task.add_argument("--compression", action="store_true", help="근거 원본보다 큰 관찰 페이지가 있으면 적고 1로 끝난다. 끝에 위키 전체의 비율을 적는다")
    task.add_argument("--similar", action="store_true", help="본문이나 제목이 거의 같은 페이지 쌍이 있으면 적고 1로 끝난다")
    task.add_argument("--orphans", action="store_true", help="목차 말고 들어오는 링크가 없는 관찰 페이지가 있으면 적고 1로 끝난다")
    task.add_argument("--cold", nargs="?", const=180, type=positive_days, metavar="일", help="updated가 이 날수(기본 180) 이상 지났고 목차 말고 가리키는 페이지도 근거로 삼은 규범도 없는 관찰 페이지가 있으면 적고 1로 끝난다")
    task.add_argument("--newer-sources", action="store_true", help="관찰 페이지보다 나중에 들어와 그 제목을 언급하는 원본이 있으면 적고 1로 끝난다")
    task.add_argument("--superseded", action="store_true", help="대체된 페이지와 대신하는 페이지를 적고, 대체한 페이지를 본문에서 가리키지 않는 대신하는 페이지가 있으면 1로 끝난다")
    task.add_argument("--weak-norms", action="store_true", help=f"근거 원본이 모두 약한 방식으로 읽은 것({READING}에 적은 초록만, 검색 발췌, 2차)인 규범이 있으면 적고 1로 끝난다")
    task.add_argument("--overdue", action="store_true", help="재확인 기한(review_after)이 지난 페이지가 있으면 적고 1로 끝난다")
    task.add_argument("--norm-effect", metavar="파일", help="실행마다 문맥에 오른 페이지의 TSV(-는 표준 입력)로 규범이 들어간 실행과 빠진 실행의 결과를 나란히 적는다. 읽지 못한 행이 있으면 1")
    task.add_argument("--co-trigger", action="store_true", help="제목이 겹쳐 함께 지시에 들어가는 규범과 그 합이 --max-bytes를 넘는 묶음이 있으면 적고 1로 끝난다")
    parser.add_argument("--max-bytes", type=int, metavar="바이트", help="--co-trigger의 문맥 예산. software-factory의 memory.max_bytes (기본 8000)")
    args = parser.parse_args(argv)
    if args.max_bytes is not None and not args.co_trigger:
        parser.error("--max-bytes는 --co-trigger와 함께 줍니다")
    if args.unused_norms is not None:
        text = sys.stdin.read() if args.unused_norms == "-" else Path(args.unused_norms).read_text(encoding="utf-8")
        found = unused_norms(args.root, set(text.splitlines()), datetime.date.today(), args.since_days)
        for line in found:
            print(line)
        return 1 if found else 0
    if args.retire_candidates is not None:
        used = None
        if args.retire_candidates:
            text = sys.stdin.read() if args.retire_candidates == "-" else Path(args.retire_candidates).read_text(encoding="utf-8")
            used = set(text.splitlines())
        found = retire_candidates(args.root, used, datetime.date.today(), args.since_days)
        for line in found:
            print(line)
        return 1 if found else 0
    if args.repeated_findings:
        found = repeated_findings(args.root)
        for line in found:
            print(line)
        return 1 if any(line.startswith("지문 ") for line in found) else 0
    if args.conflicts:
        pages, norms = conflicts(args.root)
        for line in pages + norms:
            print(line)
        return 1 if norms else 0
    if args.candidates:
        ready, rest = candidates(args.root)
        for line in ready + rest:
            print(line)
        return 1 if ready else 0
    if args.compression:
        over, total = compression(args.root)
        for line in over + [total]:
            print(line)
        return 1 if over else 0
    if args.similar:
        found = similar_pages(args.root)
        for line in found:
            print(line)
        return 1 if found else 0
    if args.orphans:
        found = orphans(args.root)
        for line in found:
            print(line)
        return 1 if found else 0
    if args.cold is not None:
        found = cold(args.root, datetime.date.today(), args.cold)
        for line in found:
            print(line)
        return 1 if found else 0
    if args.newer_sources:
        found = newer_sources(args.root)
        for line in found:
            print(line)
        return 1 if found else 0
    if args.superseded:
        history, missing = superseded(args.root)
        for line in history + missing:
            print(line)
        return 1 if missing else 0
    if args.weak_norms:
        found = weak_norms(args.root)
        for line in found:
            print(line)
        return 1 if found else 0
    if args.overdue:
        found = overdue(args.root, datetime.date.today())
        for line in found:
            print(line)
        return 1 if found else 0
    if args.norm_effect is not None:
        text = sys.stdin.read() if args.norm_effect == "-" else Path(args.norm_effect).read_text(encoding="utf-8")
        report, problems = norm_effect(args.root, text, args.norm_effect)
        for line in problems or report:
            print(line)
        return 1 if problems else 0
    if args.co_trigger:
        found = co_trigger(args.root, 8000 if args.max_bytes is None else args.max_bytes)
        for line in found:
            print(line)
        return 1 if found else 0
    if args.add_raw or args.collect_runs:
        new = add_raw(args.root)
        if args.collect_runs:
            new += collect_runs(args.root, args.collect_runs, datetime.date.today().isoformat())
        for name in new:
            print(f"등록: {name}")
        _, bad = unregistered(args.root)
        for name in bad:
            print(misnamed(name))
        leaks = raw_leaks(args.root) + (run_leaks(args.root, args.collect_runs) if args.collect_runs else [])
        for line in leaks:
            print(line)
        return 1 if bad or leaks else 0
    if args.uncited:
        missing = uncited(args.root)
        for name in missing:
            print(f"{name}: 이 원본을 근거로 삼은 페이지가 없습니다")
        return 1 if missing else 0
    problems = stale_norms(args.root) if args.stale_norms else check(args.root)
    for line in problems:
        print(line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
