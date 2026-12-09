# llm-wiki

에이전트가 쓰고 사람이 고르는 지식 위키다. 원본(`raw/`) → 관찰(`wiki/`) → 규범(`norms/`) 세 층이고, 규칙은 [AGENTS.md](AGENTS.md)에 있다.

임베딩도 그래프 DB도 없다. Markdown 파일과 구조 검사기 하나다.

## 검사

```sh
python3 tools/lint.py                    # 구조 검사
python3 tools/lint.py --add-raw          # 새 원본 등록
python3 -m unittest discover -s tests    # 검사기 테스트
```

검사기가 보는 것: 원본이 등록 뒤 바뀌거나 지워졌는지, 페이지마다 실제로 있는 근거가 적혔는지, frontmatter 모양, 제목과 파일 이름, 끊어진 링크, 목차 누락, 페이지 길이, 규범의 승인 표시. 글의 내용이 맞는지는 보지 않는다.

## software-factory와 잇기

- 문맥으로 쓰기: software-factory의 `factory.yaml`에 `memory: {dir: <이 저장소>/norms, max_bytes: 8000}`. 일감 글에 규범 페이지의 제목이 나오면 그 페이지가 구현 지시에 자료로 들어간다. 관찰이 아니라 규범만 넣는 이유는, 사람이 고른 짧은 글일 때만 도움이 된다는 조사 결과 때문이다.
- software-factory가 남기는 실행 기록은 `norms/runs/`에 쌓이고 git에는 넣지 않는다. 이 기록을 원본으로 받아 관찰 페이지를 고치는 일은 아직 손으로 한다.
- 이 저장소도 software-factory의 대상이 될 수 있다(`.factory.yaml`). 그때 `norms/`, `tools/`, `tests/`, `raw/MANIFEST`, `AGENTS.md`는 보호 경로라서 에이전트가 바꾸면 멈춘다. 규범으로 올리는 일과 검사 기준을 바꾸는 일은 사람이 한다.
