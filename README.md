# llm-wiki

- 에이전트가 쓰고 사람이 고르는 지식 위키임
- 세 층: 원본(`raw/`), 관찰(`wiki/`), 규범(`norms/`) 순서
- 규칙은 [AGENTS.md](AGENTS.md)에 있음
- 임베딩도 그래프 DB도 없음
  - 구성은 Markdown 파일, 구조 검사기 하나, 전문 검색 도구 하나

## 검사

```sh
python3 tools/lint.py                    # 구조 검사
python3 tools/lint.py --add-raw          # 새 원본 등록
python3 tools/lint.py --stale-norms      # 근거가 승인 뒤에 고쳐진 규범
python3 tools/lint.py --unused-norms used.txt  # 사용 기록에 없는 규범
python3 tools/lint.py --co-trigger          # 제목이 겹쳐 함께 들어가는 규범과 예산을 넘는 묶음
python3 tools/lint.py --norm-effect runs.tsv  # 규범이 들어간 실행과 빠진 실행의 결과 비교
python3 tools/lint.py --overdue             # 재확인 기한(review_after)이 지난 페이지
python3 tools/lint.py --weak-norms          # 근거 원본을 모두 약한 방식으로 읽은 규범
python3 tools/lint.py --conflicts           # 관찰 페이지의 어긋나는 것 목록과 그것을 근거로 둔 규범
python3 tools/lint.py --candidates          # 여러 페이지의 비슷한 규범 후보 묶음
python3 tools/lint.py --compression         # 근거 원본보다 큰 관찰 페이지와 위키 전체의 비율
python3 tools/lint.py --similar             # 본문이나 제목이 거의 같은 페이지 쌍
python3 tools/lint.py --orphans             # 목차 말고 들어오는 링크가 없는 관찰 페이지
python3 tools/lint.py --cold [일]            # 오래 고치지 않고 아무도 쓰지 않는 관찰 페이지 (기본 180일)
python3 tools/lint.py --newer-sources       # 관찰 페이지보다 나중에 들어와 그 제목을 언급하는 원본
python3 tools/lint.py --superseded          # 대체된 페이지와 대신하는 페이지, 옛 페이지를 가리키지 않는 대신하는 페이지
python3 tools/lint.py --uncited             # 어느 페이지도 근거로 삼지 않은 원본
python3 tools/lint.py --collect-runs <폴더>  # 팩토리 실행 기록을 원본으로 들여옴
python3 -m unittest discover -s tests    # 검사기 테스트
```

### 구조 검사가 보는 것

- 원본이 등록 뒤 바뀌거나 지워졌는지
- 페이지마다 실제로 있는 근거가 적혔는지
- 본문(코드 블록 밖)에 적은 `raw/YYYY-MM-DD-무엇.md`가 그 페이지의 `sources`에 있는지
- frontmatter 모양
- 페이지의 `updated`가 근거 원본 이름의 날짜(원본이 들어온 날)보다 이른지
- 제목과 파일 이름
- 끊어진 링크
- `wiki/`, `norms/`의 하위 폴더에 놓인 글
  - `norms/runs/`는 뺌
- 대체된 페이지(`superseded_by`)를 유효한 페이지가 링크로 가리키거나 유효한 규범이 근거(`sources`)로 삼는 것
- 퇴역한 용어를 유효한 페이지, 목차, 이 파일, AGENTS.md가 쓰는 것
- 목차 누락
- 페이지 길이
- 규범의 승인 표시
- 글의 내용이 맞는지는 보지 않음

### 본문 원본 경로 검사

- `https://…/raw/…`처럼 URL 안에 든 경로는 세지 않음
- 인라인 코드 안의 경로는 셈
  - 그래서 원본 이름 규칙의 예시(`raw/YYYY-MM-DD-무엇.md` 모양에 실제 날짜를 넣은 것)는 펜스 코드 블록에 적음

### 구조 검사 밖의 점검

#### `--orphans`

- 목차 말고는 어느 페이지도 `[[제목]]`으로 가리키지 않는 관찰 페이지를 적고 1로 끝남
- 자기 링크, 코드 블록 안의 링크, 대체된 페이지의 링크는 세지 않음
- 규범은 링크가 아니라 제목으로 문맥에 들어가므로 보지 않음
- 지금 있는 페이지도 걸려서 구조 검사에는 넣지 않음
- 관련 페이지에서 잇거나 대체 표시를 하는 것은 페이지를 쓰는 쪽이 함

#### `--cold [일]`

- 고아 페이지 가운데 `updated`가 날수(기본 180) 이상 지났고 유효한 규범의 근거(`sources`)도 아닌 페이지를 망각 후보로 적고 1로 끝남
- 위키 안에는 페이지를 읽은 기록이 없어 링크와 규범 근거로 쓰임을 가늠함
- 지우지 않음
  - 아직 맞는지 보고 고치거나 `superseded_by`로 대체 표시를 하는 것은 사람이 정함
- 180일은 문서 위키에 맞는 값을 잰 자료가 없어 넉넉히 잡은 값임

#### `--newer-sources`

- 원본은 등록 뒤 바뀌지 않으므로 관찰 페이지가 낡는 것은 같은 주제의 새 원본이 들어올 때임
- 적는 대상: 관찰 페이지의 `updated`보다 이름 날짜가 뒤인 원본 가운데 그 페이지가 근거로 삼지 않았고 글에 페이지 제목이 그대로 나오는 것
- 적고 1로 끝남
- 제목은 software-factory가 규범을 고를 때처럼 소문자로 견줌
- 한 글자 제목과 대체된 페이지는 보지 않음
- 새 원본이 내용을 바꾸는지는 사람이 봄
  - 반영하면 페이지의 `sources`와 `updated`를 고침
- `factory scout`가 이 점검을 돌려 걸리는 페이지가 있으면 `draft` 일감을 만듦

#### `--superseded`

- 대체된 페이지(`wiki/`, `norms/`)마다 대신하는 페이지를 한 줄씩 적어 규범과 관찰이 무엇으로 바뀌었는지 보임
- 대신하는 페이지의 본문(코드 블록 밖)이 옛 페이지를 `[[제목]]`으로 가리키지 않으면 그 줄도 적고 1로 끝남
- 대체된 쪽의 `superseded_by`는 구조 검사가 보고 이 점검은 반대 방향을 봄
- AGENTS.md가 그 링크를 허용만 하므로 구조 검사에는 넣지 않음

### 규범 크기 상한

- 규범 하나는 파일 전체(머리말 포함)가 4000바이트 이하여야 함
  - 넘으면 구조 검사가 걸림
- 이유
  - software-factory는 규범 파일을 머리말까지 통째로 이어 붙임
  - 합이 `memory.max_bytes`를 넘게 하는 규범은 지시에서 뺌
- 팩토리의 `memory.max_bytes`가 8000 이상이면 규범 둘이 함께 들어감
- 한글은 한 글자가 3바이트라 4000바이트는 1,300자 안팎임
  - 80줄 상한 안에서도 넘을 수 있음
- 대체된 규범과 `wiki/` 페이지는 크기를 보지 않음
- 상한은 `tools/lint.py`의 `MAX_NORM_BYTES`임

### frontmatter 모양

- software-factory가 YAML로 읽어도 같은 키와 같은 글이 나오는 모양만 받음
  - software-factory는 머리말을 YAML로 읽지 못한 페이지를 대체된 페이지로 보지 않음
  - 그래서 그런 머리말에 `superseded_by`를 적은 낡은 규범은 구현 지시에 계속 들어감
- 받는 모양
  - 첫 줄과 닫는 줄은 `---`뿐이고 닫는 줄 뒤에 줄바꿈이 있음
    - 줄바꿈은 LF
  - 줄은 앞 공백 없이 `키: 값`
    - 탭은 쓰지 않음
  - 값에 따옴표를 쓰지 않음
    - 값이 YAML 기호(`@`, `#`, `[`, `{`, `*`, `&`, `!`, `|`, `>`, `%`, 따옴표, 백틱, 쉼표)나 `- `, `? `로 시작하면 걸림
    - `approved_by: @아이디`는 `@`를 빼고 적음
  - 값 안에 `: `(콜론과 공백)이나 ` #`(공백과 `#`)이 있거나 값이 콜론으로 끝나면 걸림
    - `a:b`처럼 공백 없이 붙은 콜론은 됨
  - 값이 `null`이나 `~`이면 걸림
  - 목록은 `[a, b]` 한 줄
    - 빈 항목(`[a,, b]`)과 항목 안의 괄호, `?`, 항목 앞의 콜론이 걸림
- 제목이 파일 이름이므로 이 규칙은 페이지 이름에도 그대로 적용됨

### 규범 제목

- software-factory는 규범의 제목(파일 이름)이 일감의 제목이나 본문에 그대로 나올 때만 그 규범을 구현 지시에 넣음
- 그래서 규범의 제목은 그 규범이 필요한 일감의 글에 나올 낱말로 지음
- 검사기가 제목만으로 잡는 두 가지
  - 제목이 「완료 조건」이나 그 일부(「조건」)인 경우
    - 일감마다 있는 절 제목에 걸려 모든 일감에 들어감
  - 제목이 한 글자인 경우
    - 어느 일감에도 들어가지 않음
- 대체된 규범과 `wiki/`의 페이지는 문맥에 들어가지 않으므로 보지 않음

### 한글 파일 이름

- macOS의 Finder나 일부 편집기로 만든 한글 파일은 이름의 자모가 풀려(NFD) 저장됨
  - 화면에는 같은 글자로 보임
  - 글 안에 친 제목(조합형, NFC)과는 다른 글자열임
- 검사기는 제목, 링크, 근거를 조합형으로 맞춰 견줌
- 자모가 풀린 파일 이름은 그 파일에서 한 줄로 알림
- 그런 이름의 원본은 등록하지 않음
- 아래 명령이 이름을 조합형으로 바꿈

```sh
python3 -c "import os,glob,unicodedata as u; [os.rename(p, u.normalize('NFC', p)) for d in ('wiki', 'norms', 'raw') for p in glob.glob(d + '/*.md')]"
```

### 퇴역한 용어

- 사람이 [retired-terms.txt](retired-terms.txt)에 `옛 용어 -> 지금 용어`로 적음
- 같은 옛 용어를 두 줄에 적으면 뒤 줄이 걸림
- 옛 이름으로 적힌 기록 페이지는 frontmatter의 `old_terms`에 그 용어를 적어 두면 걸리지 않음
- 목차와 이 파일, AGENTS.md에는 그런 예외가 없음
  - 늘 지금 용어로 씀
- 링크의 대상 이름(`[[devloop 격리 실행]]`)과 원본(`raw/`)은 보지 않음

### 읽은 방식 표

- 원본을 어떻게 읽었는지는 사람이 저장소 루트의 `raw-reading.txt`에 `raw/파일.md -> 읽은 방식`으로 적음
- 방식은 `직독`, `요약 경유`, `초록만`, `검색 발췌`, `2차` 가운데 하나
- `#` 줄은 설명
- 등록한 원본은 고칠 수 없어 원본 밖의 표로 둠
- 한 원본 안에 방식이 섞이면 그 원본을 대표하는 방식을 고름
- `python3 tools/lint.py --weak-norms`
  - 적는 대상: 근거 사슬 끝의 원본(규범이 적은 원본과 근거 관찰 페이지의 원본)이 모두 `초록만`, `검색 발췌`, `2차`인 규범과 표의 잘못된 줄
  - 적고 1로 끝남
  - 방식이 적히지 않은 원본이나 근거 원본을 읽지 못한 관찰 페이지가 하나라도 있으면 그 규범은 적지 않음
- 지금 조사 원본 대부분이 요약 도구를 거쳤으므로 `요약 경유`는 약한 방식에 넣지 않음
- 표는 보호 경로라서 에이전트가 고치면 멈춤
- 파일이 없으면 빈 표로 봄. 그때 `--weak-norms`는 아무 규범도 적지 않고 0으로 끝남

### 원본 등록

- `--add-raw`는 이름이 `raw/YYYY-MM-DD-무엇.md`이고 그 날짜가 달력에 있는 파일만 등록함
- 등록하지 않고 알린 뒤 1로 끝나는 파일
  - 이름이 다른 파일
  - `2026-13-99`처럼 없는 날짜를 적은 파일
- 등록한 원본은 이름도 바꿀 수 없음
- frontmatter의 `updated`와 `approved_on`도 달력에 있는 날짜여야 함
- 점으로 시작하는 파일(`.DS_Store`)은 원본으로 세지 않음
  - `.DS_Store`는 `.gitignore`에 있어 git에도 들어가지 않음

### CI

- GitHub Actions(`.github/workflows/ci.yml`)가 구조 검사와 검사기 테스트를 실행함
  - 돌리는 때: main에 push할 때, PR마다

## Doc 객체 내보내기

```sh
python3 tools/export-docs.py > docs.json
```

- `wiki/`, `norms/`의 페이지를 온톨로지 `Doc` 객체와 `doc_owned_by` 링크로 내보냄. `raw/`는 뺌
- 머리말의 `canonical: true`가 정본, `owner: 팀-슬러그`가 담당 팀
  - 지금 구조 검사기는 두 항목을 모르는 항목으로 거부함. 검사기가 받기 전까지 이 저장소의 페이지는 모두 `canonical`이 false이고 담당 팀 링크가 없음
- 같은 제목의 정본이 둘이거나 읽지 못한 페이지가 있으면 아무것도 내보내지 않고 1로 끝남

## 검색

```sh
python3 tools/search.py 규범이 함께 들어가 예산을 넘는 경우   # 관찰과 규범에서 찾는다
python3 tools/search.py --raw 사용량 한도                    # 원본도 찾는다
python3 tools/search.py --all --json 격리                    # 대체된 페이지도, JSON으로
python3 tools/search.py --mode stem 규범                     # 방식을 바꿔서
python3 tools/search.py --eval tests/search-queries.tsv      # 방식마다 맞힌 수
python3 tools/search.py --eval tests/search-queries.tsv --min-top1 22 --min-top3 30   # 기본 방식이 기준 아래면 1로 끝난다
```

### 동작

- SQLite FTS5의 BM25로 찾음
- 파이썬 표준 라이브러리만 쓰고 색인 파일은 없음
  - 부를 때마다 페이지를 읽어 메모리에 색인을 만듦
- 페이지는 제목 줄(`#`~`######`)에서 절로 나눠 넣음
- 결과는 페이지마다 가장 잘 맞는 절 하나를 점수순으로 냄
- 제목, 절 제목, 본문의 가중치는 4, 2, 1
- 결과가 없으면 1로 끝남
- 대체된 페이지(`superseded_by`)와 원본은 `--all`, `--raw`를 줄 때만 찾음

### 방식 비교

- 한글은 조사가 낱말에 붙어서 띄어쓰기로만 자르면 「규범을」과 「규범」이 다른 낱말이 됨
- 방식 넷을 넣고 이 위키에서 쟀음

| 방식 | 무엇을 하나 | 1위 | 3위 안 |
|---|---|---|---|
| `word` | 띄어쓰기로 자른 낱말 그대로 | 24 | 29 |
| `stem` | 낱말로 시작하는 말과, 끝의 한두 글자를 뗀 앞부분으로 시작하는 말도 찾음 | 25 | 30 |
| `bigram` (기본) | 한글 낱말을 두 글자씩 겹쳐 잘라 함께 색인함 | 23 | 30 |
| `trigram` | SQLite의 세 글자 색인 | 17 | 24 |

### 측정 결과

- 질문 30개(`tests/search-queries.tsv`)
  - 방식을 재기 전에 적음
  - 한 사람이 페이지를 보고 지은 것
  - 실제로 던진 질문이 아님
  - 2026-12-18에 「위키 검사 후보 3차 조사」 페이지가 더해진 뒤(관찰 20쪽, 규범 1쪽) 다시 쟀음
  - 그 페이지가 더해지기 전(관찰 19쪽)에는 `word` 3위 안 30, `trigram` 18과 25였음
  - 2026-12-17(관찰 18쪽)에는 `bigram`의 1위가 24였음. 관찰 페이지가 하나 늘며 1위 하나가 3위 안으로 내려감
- `trigram`은 세 글자보다 짧은 낱말을 찾지 못해 뚜렷이 나쁨
  - 나머지 셋은 이 크기에서 갈리지 않음
- `bigram`을 기본으로 둔 것은 테스트로 확인한 차이 때문임
  - 글에 조사가 붙은 낱말(「규범을」을 「규범」으로)과 붙여 쓴 낱말 안의 두 글자 말(「전문검색색인」을 「색인」으로)을 함께 찾는 방식은 `bigram`뿐임
  - `word`는 둘 다 못 찾고 `stem`은 뒤의 것을 못 찾음
- 형태소 분석기는 쓰지 않음
  - 표준 라이브러리 밖의 의존성이 생김
  - 한글 토크나이저를 견준 믿을 만한 공개 자료는 찾지 못함
  - 찾은 글들은 자기 글과 질문으로 직접 재라고 함
- 낱말이 달라 못 찾는 질문(「디스코드」와 `Discord`)은 이 방식으로 풀리지 않음
  - 그런 질문이 쌓이면 질문 묶음에 더해 다시 재고, 그때 임베딩을 견줌

### 질문 묶음

- 질문 묶음은 테스트이기도 함
- 기본 방식에서 답이 3위 밖으로 밀리면 `tests/test_search.py`가 실패함
- 실제로 던진 질문을 `질문<탭>페이지 제목`으로 더함
- `--min-top1`, `--min-top3`을 주면 `--mode` 방식의 수가 그보다 적을 때 1로 끝남
  - `.factory.yaml`의 점검 「검색 품질」이 이것을 씀. `factory scout`가 실패를 일감으로 만듦
  - 그 일감은 `wiki/`만 고칠 수 있음. 도구와 질문 묶음은 보호 경로라 사람이 고침

## software-factory와 잇기

### 문맥으로 쓰기

- software-factory의 `factory.yaml`에 `memory: {dir: <이 저장소>/norms, max_bytes: 8000}`
- 일감 글에 규범 페이지의 제목이 나오면 그 페이지가 구현 지시에 자료로 들어감
- 규범만 넣는 이유
  - 사람이 고른 짧은 글일 때만 도움이 된다는 조사 결과 때문

### 실행 기록을 위키로 되돌리기

- software-factory가 남기는 실행 기록은 `norms/runs/`에 쌓이고 git에는 넣지 않음
- 순서
  1. `sh tools/collect-runs.sh norms/runs`가 새 기록을 `raw/`에 들여와 등록하고 검토 요청(PR)을 올림. 병합은 사람이 함
     - 운영 복제본(팩토리가 규범을 읽는 곳)의 브랜치는 바꾸지 않음. `origin/main`에서 임시 작업 트리를 만들어 거기서 들이고 올림
     - `runs/`로 시작하는 들이기 PR이 열려 있으면 아무것도 하지 않음. 병합 전에 다시 들이면 같은 기록이 두 번 원본이 되기 때문
     - 주기 작업으로 실행함. 예: `0 6 * * * sh ~/factory-projects/wiki/tools/collect-runs.sh ~/factory-projects/wiki/norms/runs >> ~/factory-projects/collect-runs.log 2>&1`
     - 손으로 할 때는 `python3 tools/lint.py --collect-runs norms/runs`로 들인 뒤 커밋함
     - 기록 파일은 실행마다 뒤에 덧붙음
     - 앞서 들여온 기록(`### `로 시작하는 단위)은 빼고 덧붙은 기록만 새 원본이 됨
     - 등록하기 전에 토큰 접두사, 개인 키 머리, `password=` 꼴 같은 비밀값으로 보이는 글자를 찾으면 그 기록 파일은 들여오지 않고 파일과 줄 번호, 패턴 종류만 적고 1로 끝남(`--add-raw`도 같음)
     - 오탐이면 기록을 고쳐 다시 실행함
     - 패턴은 모양만 보므로 그 밖의 비밀값은 여전히 사람이 봄
  2. `factory scout`가 점검 `python3 tools/lint.py --uncited`를 실행함
     - 어느 페이지도 근거로 삼지 않은 원본이 있으면 `draft` 일감이 생김
  3. 사람이 그 일감을 `ready`로 올리면 에이전트가 관찰 페이지를 쓰고 검토 요청을 올림
     - 병합은 사람이 함

### 되풀이된 리뷰 지적 (`--repeated-findings`)

- software-factory의 리뷰어는 고칠 점마다 근본 원인 지문(영어 소문자·하이픈, 줄 번호와 심각도 없음)을 붙이고, 실행 기록의 `시도 N 리뷰 지적:` 메모에 `- [지문] 지적`으로 남김
- 이 점검은 실행 기록 원본에서 같은 지문이 서로 다른 실행 둘 이상에 나왔는데 어느 페이지도 그 지문을 적지 않은 것을 찾음
  - 규범으로 올리는 기준(서로 다른 실행에서 두 번)을 사람이 세지 않게 함
  - 한 실행 안에서 여러 번 나온 지문은 한 번으로 셈. 사람의 수정 요청 메모는 보지 않음
  - 출력: 지문, 근거 원본, 지적에 나온 경로(적용 범위 후보), 지적 하나의 예
- `factory scout`가 찾으면 `draft` 일감을 만듦. 에이전트는 관찰 페이지에 지문을 그대로 적고 `## 규범 후보`에 적용 범위와 이유를 둠
  - 지문을 적은 페이지가 생기면 그 지문은 다시 나오지 않음
  - `norms/`로 올리는 것은 사람이 함

### 낡은 규범 점검 (`--stale-norms`)

- 규범이 근거로 삼은 관찰 페이지가 승인한 날(`approved_on`) 뒤에 고쳐지면(`updated`) 규범이 낡았을 수 있음
- `factory scout`가 점검 `python3 tools/lint.py --stale-norms`를 돌려 그런 규범이 있으면 `draft` 일감을 만듦
- 이 일감은 사람이 풂
  - 규범을 다시 읽어 고침
  - 또는 그대로 두고 `approved_on`을 근거의 `updated` 이후 날짜로 올림
- `norms/`는 보호 경로라서 `ready`로 올려도 에이전트는 풀지 못하고 멈춤
- 구조 검사에는 넣지 않음
  - 넣으면 에이전트가 관찰 페이지를 고칠 때마다 검증이 실패함

### 폐기 후보 규범 (`--retire-candidates`)

- 규범마다 아래 이유를 모아 하나라도 있으면 「폐기 후보」로 적음
  - 근거가 모두 약한 방식으로 읽은 원본임(`--weak-norms`와 같음)
  - 본문에 적은 리뷰 지적 지문이 승인한 날 뒤의 실행 기록에서 다시 나옴. 규범이 막으려던 지적이 계속 나온다는 뜻
  - 쓰인 규범 파일 이름 목록을 주면(`--retire-candidates 파일`, `-`는 표준 입력) 승인한 지 `--since-days`일이 지나도 안 쓰임(`--unused-norms`와 같음)
- 효과를 확정하는 것은 이 점검이 아님. `factory replay`로 규범을 뺀 쪽과 견줘 정함
- `factory scout`가 `draft` 일감을 만듦. `norms/`는 보호 경로라 사람이 지우거나 고침

### 재확인 기한 점검 (`--overdue`)

- 근거가 그대로여도 바깥 사정(Claude Code 버전, 외부 API 문서)이 바뀌어 낡는 페이지는 머리말의 선택 키 `review_after: YYYY-MM-DD`로 다시 확인할 날을 적음
- `factory scout`가 점검 `python3 tools/lint.py --overdue`를 돌려 그날이 오늘이거나 지난 유효 페이지가 있으면 `draft` 일감을 만듦
- 관찰 페이지는 에이전트가 원본과 바깥 사정을 다시 확인하고 날짜를 고칠 수 있음
- 규범은 보호 경로라 사람이 풂
- 기본 기한은 없고 기한을 저절로 늘리지 않음
- 구조 검사에 넣지 않은 이유는 `--stale-norms`와 같음

### 어긋남 점검 (`--conflicts`)

- 관찰 페이지의 `## 어긋나는 것`은 둘 다 적어 두는 것이 정상임
- 그 페이지를 근거로 둔 규범은 어느 쪽을 따르는지 사람이 봐야 함
- `factory scout`가 점검 `python3 tools/lint.py --conflicts`를 돌려 그런 유효 규범이 있으면 `draft` 일감을 만듦
- 어긋남 목록만으로는 실패하지 않음

### 쓰이지 않은 규범 점검 (`--unused-norms`)

- 승인했는데 어느 일감의 지시에도 들어가지 않은 규범을 `python3 tools/lint.py --unused-norms <파일>`로 찾음
- 파일은 한 줄에 규범 파일 이름 하나(`배포 절차.md`)
  - `-`를 주면 표준 입력에서 읽음
- 적는 대상: 목록에 없고 대체되지 않았으며 승인한 지 `--since-days`일(기본 90)이 지난 규범
- 한 줄씩 적고 1로 끝남
- 찾기만 하고 고치지 않음
  - 제목을 일감 글에 나올 낱말로 바꾸거나 대체 표시를 하는 것은 사람이 함
- 이름 목록은 software-factory의 저널(`<프로젝트>/.factory/journal.db`)에 있음
  - 그래서 위키의 작업 폴더, CI, `factory scout`에서는 보이지 않음
  - 사람이 프로젝트들이 있는 호스트에서 ontology로 목록을 만들어 실행함
- 기간은 목록을 만드는 쪽이 자르고 `--since-days`는 같은 값으로 줌
- 목록(`used.txt`)을 만드는 명령은 ontology README의 「llm-wiki 규범 점검의 입력」 절에 있음
  - 저널 스키마를 따라 바뀌는 명령이라 이곳에 옮겨 적지 않음
- 만든 파일을 위키 작업 폴더로 옮겨 실행함

```sh
python3 tools/lint.py --unused-norms used.txt --since-days 90
```

### 함께 들어가는 규범 점검 (`--co-trigger`)

- 제목이 다른 규범의 제목 안에 들어 있는 규범(「배포」와 「배포 절차」)은 긴 제목이 나오는 일감에 늘 함께 들어감
- `python3 tools/lint.py --co-trigger`
  - 그런 쌍을 적음
  - 함께 들어가는 묶음의 합이 예산을 넘으면 그 묶음도 적고 1로 끝남
- 예산은 `--max-bytes`(기본 8000)로 프로젝트의 `memory.max_bytes`와 같은 값을 줌
  - 팩토리처럼 0 이하는 무제한이라 예산을 넘는 묶음은 적지 않음
- 크기는 팩토리가 붙이는 `## 파일 이름` 머리까지 셈
  - 일감마다 뒤에 붙는 실행 기록의 몫은 세지 않음
- 서로 무관한 두 제목이 한 일감에 함께 나오는 경우는 일감 글에 달려 있어 보지 않음
- 찾기만 함
  - 제목을 바꾸거나 합치거나 대체 표시를 하는 것은 사람이 함

### 규범 효과 비교 (`--norm-effect`)

- 규범이 실행을 낫게 했는지는 `python3 tools/lint.py --norm-effect <파일>`로 봄
- 입력 파일은 실행마다 문맥에 오른 페이지 한 줄씩의 TSV
  - 첫 줄 머리줄에 아래 열이 있어야 함
  - 열 순서와 다른 열은 상관없음
  - `-`를 주면 표준 입력에서 읽음

| 열 | 뜻 |
|---|---|
| `page` | 규범 파일 이름 |
| `dropped` | 0은 들어감, 1은 발동했지만 예산 때문에 빠짐 |
| `outcome` | 팩토리의 실행 결과 |
| `attempts` | 시도 수 |

- `outcome`의 값은 `published`, `skipped`, `waiting`, `no_change`, `escalated`, `blocked`, `failed`, `interrupted` 가운데 하나
  - 다른 값은 읽지 못한 행
- 규범마다 한 줄로 적는 것
  - 들어간 실행과 빠진 실행의 건수
  - `published` 비율(정수 퍼센트, 사사오입)
  - 평균 시도
  - 승인 날짜
- 한쪽이라도 5건이 안 되면 「판단 불가」라고만 적음
- 빠진 실행은 같은 규범이 발동한 일감이라 대조군에 가장 가깝지만 무작위로 나뉜 것은 아님
- 결론은 내지 않고 0으로 끝남
  - 읽지 못한 행이 있으면 그 행만 적고 1로 끝남
- 열 이름은 ontology의 `context`(`page`, `dropped`)와 `run`(`outcome`, `attempts`) 속성 이름과 같음
- 저널에서 TSV(`effect.tsv`)를 뽑는 명령도 ontology README의 같은 절에 있음

```sh
python3 tools/lint.py --norm-effect effect.tsv
```

- 돌려 본 결과
  - 두 입력은 2026-12-14에 그 절의 명령으로 ontology `testdata/factory-journal.sql`의 표 정의에 행을 넣은 프로젝트 둘의 저널에서 만들어 이 검사기로 돌려 봄
  - `--unused-norms`는 기록에 없는 규범 하나를 적고 1로 끝남
  - `--norm-effect`는 「판단 불가」 한 줄을 적고 0으로 끝남
  - 실제로 팩토리를 돌린 저널로는 돌려 보지 못함
  - 이 위키의 `norms/`가 비어 있어 아직 운영 기록에 규범이 오른 적이 없음

### 규범 하나를 빼고 재생으로 재기

- `--norm-effect`는 이미 돈 실행을 견주는 관찰임
  - 규범이 빠진 실행과 들어간 실행은 일감이 달라서 규범 때문인지 일감 때문인지 가르지 못함
- software-factory의 `factory replay`는 같은 일감을 두 설정으로 다시 실행함
  - 규범 하나만 다른 두 폴더를 `memory.dir`로 주면 그 규범의 효과만 남음
  - `replay`는 `memory.dir` 바로 아래의 `.md`만 복사해 씀. 원래 폴더의 실행 기록은 건드리지 않음

순서
1. 규범 폴더를 둘로 복사하고 한쪽에서 잴 규범 하나를 지움
2. 팩토리 설정을 둘로 복사해 `memory.dir`만 각 폴더로 바꿈
3. 그 규범이 발동할 일감으로 사례를 고름
   - 후보는 ontology의 `q replay-cases`(병합된 실행)에서 찾음
   - 그 규범이 들어간 실행은 `list context page=<규범 파일> dropped=0`으로 찾음. `q used-pages`는 페이지별 실행 수만 셈
4. 두 설정으로 `replay run`을 돌리고 `replay compare`로 견줌

```sh
cp -R norms /tmp/norms-with && cp -R norms /tmp/norms-without
rm "/tmp/norms-without/잴 규범.md"
factory -c with/factory.yaml replay run -label with -cases ../cases -n 5
factory -c without/factory.yaml replay run -label without -cases ../cases -n 5
factory replay compare -a with -b without results.csv
```

- 읽는 법
  - 3으로 끝나면 규범을 뺀 쪽이 유의하게 나쁨. 그 규범이 효과가 있다는 뜻임
  - 0으로 끝나고 「차이를 말할 수 없습니다」면 이 횟수로는 가르지 못함. 효과가 없다는 뜻은 아님
- 횟수
  - 사례 하나에 3번씩이면 3/3 대 0/3도 p = 0.1이라 유의하지 않음
  - 4/4 대 0/4가 p = 0.029임. 사례와 반복을 합쳐 한쪽 8번 이상을 권함
- 사용량은 사례 수 × 반복 수 × 2만큼 듦
- 효과가 보이지 않는 규범을 내릴지는 사람이 정함. 이 절차는 근거만 냄

### 이 저장소를 대상으로 쓸 때

- 이 저장소도 software-factory의 대상이 될 수 있음(`.factory.yaml`)
- 그때 `norms/`, `tools/`, `tests/`, `raw/MANIFEST`, `retired-terms.txt`, `AGENTS.md`, `CLAUDE.md`는 보호 경로라서 에이전트가 바꾸면 멈춤
- 규범으로 올리는 일과 검사 기준을 바꾸는 일은 사람이 함
- 에이전트에게 맡길 일감은 이슈 양식 「에이전트 일감」(`.github/ISSUE_TEMPLATE/agent-task.md`)으로 씀

## 확인한 것 (2026-12-09)

- 이 저장소의 사본을 대상으로 위 순서를 한 번 실행함
- 실행 기록 하나를 들여오니 점검이 실패해 draft 일감이 생김
- `ready`로 올리자 Claude Code가 그 원본에 적힌 것만으로 관찰 페이지와 목차 한 줄을 써서 올림
- 그 브랜치에서 `lint.py`와 `lint.py --uncited`가 모두 0으로 끝남
