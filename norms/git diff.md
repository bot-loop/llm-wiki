---
title: git diff
sources: [wiki/devloop 코드 리뷰.md]
updated: 2026-12-15
approved_by: 범수
approved_on: 2026-12-15
---
적용 범위: software-factory 저장소에서 git 출력(`git diff`, `git status`, `git ls-files` 등)을 읽어 바뀐 파일의 경로를 판정하는 코드를 새로 쓰거나 고치는 일감.

- 경로 목록을 읽을 때는 `-z`와 `--no-renames`를 함께 쓴다.
- `--no-renames`가 없으면 이름 바꾸기가 새 이름 하나로만 나와, 보호 파일을 다른 이름으로 옮긴 변경이 보호 경로 검사를 통과했다 ([[devloop 코드 리뷰]]).
- `-z`가 없으면 특수 문자나 한글이 든 경로가 따옴표와 이스케이프로 바뀌어 나온다.
