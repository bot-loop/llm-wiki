---
title: 스택 PR 병합 조사
sources: [raw/2026-12-10-조사-스택-PR-병합.md]
updated: 2026-12-10
---
2026-12-10에 13~18단으로 쌓은 PR을 `gh`로 아래부터 병합할 때 GitHub와 `gh`가 하는 일을 조사했다. 조사 당시 로컬 도구는 git 2.54.0, gh 2.102.0이다. 원격 저장소에는 아무것도 하지 않았고 웹 문서와 로컬 임시 저장소 모의 실험 한 건으로 확인했다. 원본이 권한 병합 스크립트는 실제 GitHub 저장소에서 돌려 보지 않았고, git 부분(`-s ours`와 트리 검사)만 로컬에서 확인했다.

## 확인된 것

### 원본의 결론

- 원본은 아래부터 하나씩 squash로 병합하고, 병합 전에 바로 위 PR의 base를 먼저 main으로 바꾸기를 권했다.
- 병합 뒤 위 브랜치에 `git merge -s ours origin/main` 커밋 하나를 얹어 일반 push한다. 강제 push가 없고 그 push가 CI를 다시 돌린다.
- `gh pr merge --delete-branch`는 쓰지 않고 브랜치는 스택이 다 끝난 뒤 한꺼번에 지운다.
- squash 커밋 본문에 `Closes #N`을 넣어 이슈 닫힘을 이중으로 건다.
- 단계마다 사람이 확인해야 넘어가고 검사 하나라도 어긋나면 멈춘다. 멈춘 자리에서 다시 실행하면 이어진다.
- 원본에 이 절차를 구현한 bash 스크립트가 있다.

### base 브랜치가 병합되거나 지워질 때

- 문서상 동작: 병합된 PR의 head 브랜치를 지우면 그 브랜치를 base로 둔 열린 PR의 base가 병합된 PR의 base로 바뀐다. 2020-05 이전에는 그런 PR이 닫혔다.
- 조건은 병합된 뒤의 삭제다. 병합되지 않은 브랜치를 지운 경우는 문서에 없다. 웹 UI는 그 브랜치를 참조하는 열린 PR이 있으면 삭제 버튼을 숨긴다.
- 「Automatically delete head branches」 설정 문서에는 retarget 언급이 없다.
- `gh pr merge --delete-branch`가 위 PR을 retarget하지 않고 닫는다는 보고가 2022년부터 있다. 2026-08-21의 cli/cli 이슈 #14223(조사일에 열려 있음)에서는 `--squash --delete-branch`와 `--merge --delete-branch` 모두에서 위 PR이 닫혔다. 닫힌 PR은 base를 바꿀 수 없고 다시 열기도 실패해 새 PR을 만들어야 했다.
- 브랜치를 지우지 않으면 위 PR의 base는 아래 브랜치 그대로다. 그대로 병합하면 변경이 main에 들어가지 않고 아래 브랜치로 들어간다. `gh pr edit <번호> --base main`으로 직접 바꿔야 한다.
- 원본은 자동 retarget에 기대지 않고 병합 전에 위 PR의 base를 직접 바꾸며 브랜치를 끝까지 남기는 절차를 골랐다.

### 아래부터 squash로 병합할 때

- squash는 원래 커밋들을 main의 새 커밋 하나로 바꾼다. 위 브랜치에 남은 아래 PR의 원래 커밋을 git은 그 squash 커밋과 같은 것으로 보지 않는다.
- 증상은 둘이다. 위 PR을 main으로 retarget하면 「Commits」에 아래 PR 커밋이 다시 보인다. 위 PR이 아래 PR이 고친 줄을 다시 고쳤으면 충돌이 난다. 원본은 로컬 모의 실험에서 충돌을 재현했다.
- merge commit 방식은 아래 PR 커밋이 main의 조상이 되어 중복도 충돌도 없다. 대신 main 이력이 직선이 아니고 작업 커밋이 전부 남는다.
- GitHub의 rebase 병합은 항상 새 SHA를 만들어 squash와 같은 문제가 난다.
- squash를 유지하며 내리는 방법 넷: `git rebase --onto`(강제 push 필요, GitHub 네이티브 스택과 `gh stack rebase`가 쓰는 방식), `git rebase --update-refs`(강제 push 필요, 공식 문서 인용은 확인하지 못함), 위 브랜치에 main을 그냥 `git merge`(모의 실험에서 충돌), 위 브랜치에 `git merge -s ours origin/main`(강제 push와 충돌 없음, 조건 있음).

### `merge -s ours`가 맞는 조건

- `-s ours`는 상대 쪽 내용을 버리고 내 트리를 그대로 둔 병합 커밋을 만든다. 그래서 main에 있는 것이 전부 위 브랜치에 이미 들어 있을 때만 맞다.
- 원본의 스크립트는 두 조건을 매번 검사한다. `origin/main`의 트리가 방금 병합한 PR의 원래 head 트리와 같아야 하고(main에 다른 변경이 끼지 않음), 그 원래 head가 위 브랜치의 조상이어야 한다.
- 하나라도 어긋나면 멈추고 사람이 일반 `git merge origin/main`으로 충돌을 푼다. 이것도 강제 push가 없다.
- 로컬 임시 저장소의 3단 스택(같은 줄을 연달아 고침)에서 동기화 없이 squash하거나 일반 `merge main`을 하면 충돌이 났다. `-s ours` 뒤에는 트리가 그대로이고 `git diff main..브랜치`에 그 PR의 변경만 남았으며, 3단 모두 squash가 깨끗했고 병합 뒤 main 트리가 브랜치 트리와 같았다.

### 맨 위부터 내려가 PR 하나로 main에 넣는 방식

- 장점: 각 PR이 자기 base와 자기 변경이라 충돌이 없고 브랜치를 고칠 일이 없다. main CI도 한 번이다.
- 단점: base가 기본 브랜치가 아니면 `Closes` 키워드가 무시되어 맨 아래 PR 본문에 전부 옮겨 적어야 한다. 중간 병합을 squash로 하면 PR별 커밋 제목이 사라진다. 문제가 생기면 13~18개 변경을 통째로 되돌려야 한다. 위 PR들은 main이 아닌 브랜치에 병합된 기록으로 남는다.
- 원본은 PR마다 squash 커밋 하나와 이슈 자동 닫힘이라는 전제와 맞지 않아 이 방식을 버렸다.

### `Closes #N`이 이슈를 닫는 조건

- 문서에 따르면 키워드는 PR이 기본 브랜치를 대상으로 할 때만 해석된다. 다른 브랜치가 base면 무시되고 링크도 생기지 않으며 병합해도 이슈에 영향이 없다.
- 커밋 메시지의 키워드도 그 커밋이 기본 브랜치에 들어가면 이슈를 닫는다. 이때 PR은 이슈의 연결 PR로 표시되지 않는다.
- retarget한 뒤 병합하면 닫히는지는 문서에 없다. 스택 위쪽 PR의 `closingIssuesReferences`가 비어 있다는 보고(gh-stack #665)와 스택이 내려앉아도 이슈가 열린 채 남았다는 개인 저장소 보고가 있다.
- 원본은 retarget 뒤 `closingIssuesReferences`를 확인하고, squash 커밋 본문에 `Closes #N`을 넣고, 병합 뒤 이슈가 열려 있으면 멈추는 절차를 넣었다.

### `gh` 옵션과 merge queue

- `gh pr merge`의 `--subject`, `--body`는 병합 커밋 제목과 본문이다. squash 기본 메시지는 저장소 설정과 커밋 수에 따라 달라 원본은 직접 지정하는 편이 안전하다고 적었다.
- `--match-head-commit <SHA>`는 head가 그 SHA일 때만 병합해 검사한 커밋과 병합되는 커밋이 같음을 보장한다.
- `--delete-branch`는 위의 retarget 문제 때문에 스택에서 금지했다. `--auto`는 필수 검사가 없는 저장소에서는 기다릴 요건이 없어 쓸모가 적다. `--admin`은 요건을 못 채운 PR을 관리자 권한으로 병합한다.
- merge queue가 걸린 브랜치에서는 병합 방식 플래그 없이 큐에 들어가고, `--delete-branch`와 함께 쓰면 병합 전에 종료한다(gh 수정, 2024-12).
- `gh pr edit <번호> --base main`은 닫힌 PR에는 쓰지 못한다(#14223 보고). base를 바꾸면 일부 커밋이 타임라인에서 빠지거나 리뷰 댓글이 outdated가 될 수 있다.
- `gh pr checks --watch --fail-fast`는 끝날 때까지 기다린다. 종료 코드 8은 대기 중이다.
- merge queue는 브랜치 보호나 ruleset에서 「Require merge queue」를 켜고 CI에 `merge_group` 트리거가 있어야 한다. 손으로 만든 PR 사슬을 묶어 주지 않는다. 원본은 보호 규칙이 없는 개인 저장소에는 맞지 않는다고 판단했다.

### 병합 뒤 CI와 멈춤 조건

- main에서 CI가 도는지는 워크플로에 main `push` 트리거가 있는지에 달렸다.
- `pull_request` 워크플로는 기본으로 `opened`, `synchronize`, `reopened`에만 돈다. base만 바꾸는 것은 `edited`라 CI가 다시 돌지 않고, 충돌이 있는 PR에서는 아예 돌지 않는다. 그래서 retarget만 하고 병합하면 main 위에서 검증되지 않은 채 들어간다. 원본의 `-s ours` push가 `synchronize`를 일으켜 이 틈을 메운다.
- 중간에 실패하면 병합된 아래 PR은 main에 남고 나머지는 열린 채다. 브랜치를 지우거나 다시 쓰지 않았으므로 잃는 것이 없다. 되돌릴 때는 squash 커밋을 `git revert`해 새 PR로 올리고 위 PR들은 고칠 때까지 멈춘다.
- 원본 스크립트가 멈추는 때와 다음에 할 일:
  - 사슬 모양이 다름, draft, fork PR: PR 목록과 순서를 고친다.
  - 맨 아래 브랜치가 main 최신을 포함하지 않음: 손으로 `git merge origin/main` 뒤 push하고 다시 실행한다.
  - 아래 PR의 원래 head가 위 브랜치의 조상이 아님, main 트리가 아래 PR head 트리와 다름: 손으로 병합하고 충돌을 푼다.
  - 검사 실패, 5분 안에 검사가 잡히지 않음: 그 PR 브랜치에서 고쳐 push하고 다시 실행한다.
  - mergeable이 CONFLICTING: 손으로 병합해 충돌을 푼다.
  - 병합 뒤 위 PR이 닫힘: 진행을 멈추고 #14223 보고와 같은 상황인지 본다.
  - 이슈가 닫히지 않음: 확인 뒤 `gh issue close`.
  - main CI 실패: `git revert <SHA>`를 새 PR로 올리고 위 PR은 그대로 둔다.
- 다시 실행하면 MERGED인 PR은 건너뛴다. 원래 head SHA를 적은 상태 파일이 남아 있어야 한다.

## 어긋나는 것

- `gh pr merge --delete-branch`가 위 PR을 닫는 원인을 2022년 유지보수자는 API 타이밍으로, 2026년 유지보수자는 `--delete-branch`와 무관한 플랫폼 버그로 봤다.
- 웹 UI와 자동 삭제 설정에서는 문서대로 retarget된다는 보고와 `gh` 경로에서는 닫힌다는 보고가 함께 있다.
- squash 뒤 `rebase --onto`를 쓰라는 문제 해결 문서의 설명은 검색 요약에는 나왔지만 페이지를 직접 읽었을 때는 그 대목이 보이지 않았다. `gh stack rebase`가 병합된 PR에 대해 `--onto`로 바꾼다는 문장은 CLI 참조 문서에서 확인했다.

## 확인하지 않은 것

- 원본의 스크립트 전체를 실제 GitHub 저장소에서 돌리지 않았다. `gh` 호출의 JSON 필드 이름과 종료 코드는 문서와 기억에 따른 것이다.
- 자동 삭제 설정이 켜진 상태에서 삭제 플래그 없이 `gh pr merge`만 썼을 때의 동작. 원본의 절차는 설정을 끄게 한다.
- retarget한 PR의 `Closes #N`이 병합 때 이슈를 닫는지. 안 닫힌다는 보고 2건은 retarget 뒤 병합을 직접 시험한 것이 아니다.
- base 변경이 `pull_request`의 `edited` 이벤트라는 점. 공식 문서 문장으로는 확인하지 못했고 2차 출처뿐이다.
- `--body`에 빈 문자열을 주면 기본 본문으로 돌아가는지.
- squash 기본 커밋 메시지 규칙. 문서는 설정과 커밋 수에 따라 다르다고만 한다.
- 네이티브 스택의 최대 단수, 기존 PR을 `gh stack link`로 묶을 때 base 자동 교정이 건드리는 것, squash 뒤 자동 rebase가 강제 push인지. 일부 문서에는 preview 표기가 남아 있었다(검색 요약 기준).
- merge queue를 개인 계정 저장소에서 쓸 수 있는지.
- spr, ghstack, git-branchless의 병합 방식과 git-town의 squash 병합 감지 방식.
- CI 비용: 원본 절차는 PR마다 PR CI 1회와 main CI 1회를 기다려 18단이면 CI 시간의 36배 안팎이다.

## 규범 후보

- 쌓은 PR은 아래부터 하나씩 병합하고, 병합 전에 바로 위 PR의 base를 main으로 바꾼다.
- 스택을 내리는 동안 `gh pr merge --delete-branch`를 쓰지 않고 브랜치는 스택이 끝난 뒤 지운다.
- squash 병합 커밋 본문에 `Closes #N`을 넣고 병합 뒤 이슈가 닫혔는지 확인한다.
- `git merge -s ours origin/main`은 main 트리가 방금 병합한 PR의 원래 head 트리와 같고 그 head가 위 브랜치의 조상일 때만 쓴다.
