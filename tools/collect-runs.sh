#!/bin/sh
# software-factory가 남긴 실행 기록 중 새 기록을 원본으로 들여와 검토 요청(PR)으로 올린다. 병합은 사람이 한다.
#
# 쓰는 법: sh tools/collect-runs.sh <실행 기록 폴더>
#
# - 이 스크립트가 든 저장소(운영 복제본)는 팩토리가 규범을 읽는 곳이라 브랜치를 바꾸지 않는다.
#   origin/main에서 임시 작업 트리를 따로 만들어 거기서 들이고 올린다.
# - 들이기 PR이 열려 있으면 아무것도 하지 않는다. 병합 전에 다시 들이면 같은 기록이 두 번 원본이 된다.
# - 비밀값으로 보이는 글자가 있는 기록 파일은 lint.py가 들이지 않고 1로 끝난다. 그때는 PR을 만들지 않고 1로 끝난다.
set -eu

[ $# -eq 1 ] || { echo "쓰는 법: sh tools/collect-runs.sh <실행 기록 폴더>" >&2; exit 2; }
runs=$(cd "$1" && pwd)
here=$(cd "$(dirname "$0")/.." && pwd)

open=$(cd "$here" && gh pr list --state open --json headRefName --jq '.[].headRefName' | grep '^runs/' || true)
if [ -n "$open" ]; then
  echo "열린 들이기 검토 요청이 있어 기다립니다: $open"
  exit 0
fi

branch="runs/$(date +%Y%m%d-%H%M%S)"
work=$(mktemp -d)
pushed=no
# 작업 트리를 먼저 지워야 브랜치를 지울 수 있다. 올린 브랜치는 검토 요청에 쓰이므로 남긴다
cleanup() {
  git -C "$here" worktree remove --force "$work" 2>/dev/null || rm -rf "$work"
  git -C "$here" worktree prune
  [ "$pushed" = yes ] || git -C "$here" branch -q -D "$branch" 2>/dev/null || true
}
trap cleanup EXIT

git -C "$here" fetch -q origin main
git -C "$here" worktree add -q -b "$branch" "$work" origin/main

if ! python3 "$work/tools/lint.py" --root "$work" --collect-runs "$runs"; then
  echo "들이지 못한 기록이 있어 검토 요청을 만들지 않았습니다. 위 줄을 보고 기록을 고친 뒤 다시 돌립니다" >&2
  exit 1
fi
# 한글 파일 이름을 따옴표와 8진수로 바꾸지 않게 한다
new=$(git -c core.quotepath=false -C "$work" status --porcelain -- raw | sed -n 's/^?? //p')
if [ -z "$new" ]; then
  echo "새 실행 기록이 없습니다"
  exit 0
fi

count=$(printf '%s\n' "$new" | wc -l | tr -d ' ')
git -C "$work" add -- raw
git -C "$work" commit -q -m "실행 기록 원본 ${count}개를 들임"
git -C "$work" push -q -u origin "$branch"
pushed=yes
body=$(printf '%s\n' \
  "software-factory의 실행 기록 중 새 기록을 원본으로 들였습니다 (\`tools/collect-runs.sh\`)." \
  "" \
  "$(printf '%s\n' "$new" | sed 's/^/- /')" \
  "" \
  "- 병합 전에 개인 정보나 패턴으로 못 잡는 비밀값이 없는지 봐 주세요" \
  "- 병합하면 \`--uncited\`와 \`--repeated-findings\` 점검이 다음 scout에서 관찰 페이지 일감을 만듭니다")
(cd "$work" && gh pr create --base main --head "$branch" --title "실행 기록 원본 ${count}개" --body "$body")
