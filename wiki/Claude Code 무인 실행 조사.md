---
title: Claude Code 무인 실행 조사
sources: [raw/2026-12-10-조사-Claude-Code-무인-실행.md]
updated: 2026-12-10
---
2026-12-10에 Claude Code를 사람 없이 `-p`(headless)로 돌릴 때의 인증, 키체인, 권한, 네트워크, 약관과 한도, GitHub Actions, 샌드박스와 Docker 격리를 조사했다. 공식 문서(code.claude.com/docs)를 우선했고 문서에 없는 내용은 원본이 「(추측)」이나 「(직접 검증 필요)」로 표시했다. 버전 번호와 한도는 조사일 기준이다. 원본 끝에 적힌 대로 permissions, settings-reference, interactive-mode, sandbox-environments 문서는 전문을 읽지 않았다.

## 확인된 것

### 인증 (1절)

- `claude setup-token`은 브라우저 승인 뒤 토큰을 터미널에 출력하고 저장하지 않는다. 그 값을 `CLAUDE_CODE_OAUTH_TOKEN`에 넣는다. 문서에는 「one-year OAuth token」으로 적혀 있고 Pro, Max, Ultra, Team, Enterprise 구독이 필요하다. Remote Control 세션과 claude.ai 커넥터는 이 토큰으로 만들 수 없다.
- 이 토큰 전용 폐기 절차는 문서에서 찾지 못했다.
- 문서의 인증 우선순위는 높은 순서로 클라우드 제공자 변수, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY`, apiKeyHelper, `CLAUDE_CODE_OAUTH_TOKEN`, Anthropic 프로필과 연합 자격 증명, `/login`으로 저장한 구독 OAuth다. `-p`에서는 `ANTHROPIC_API_KEY`가 있으면 승인 없이 늘 쓰인다. 그래서 셸에 API 키가 있으면 구독이 있어도 API 키가 쓰인다.
- `--bare`는 훅, 스킬, 커스텀 명령, 서브에이전트, MCP 서버, 자동 메모리, CLAUDE.md 자동 탐색을 건너뛰고 OAuth 자격 증명과 키체인을 읽지 않는다. 문서에 「Bare mode does not read CLAUDE_CODE_OAUTH_TOKEN」이라고 적혀 있다.
- `-p`에서 인증이 빠지는 실패는 프롬프트 없이 stdout의 결과로 출력된다.
- 원본은 구독 토큰과 API 키 가운데 하나를 명시해 고르고, 구독 인증이면 `--bare`를 빼고 `--settings`와 `--setting-sources`로 읽는 범위를 줄이고, 토큰은 키체인 항목이나 Docker secret에서 읽어 env로만 넘기기를 권했다.

### macOS cron과 launchd의 키체인 (2절)

- macOS의 구독 로그인은 키체인에 저장되고, 키체인 쓰기가 거부되면 `~/.claude/.credentials.json`(0600)에 저장된다.
- 문서는 cron과 launchd의 차이와 키체인 접근 제약을 설명하지 않는다.
- anthropics/claude-code 이슈 다섯 건이 cron, LaunchAgent, 터미널 밖 실행에서 OAuth 인증이 실패하거나 만료되는 문제를 보고했고 조사일에 모두 CLOSED였다(#9403, #24343, #38813, #79685, #80075). 닫힌 사유는 확인하지 않았다.
- 공식이 아닌 글 여러 편이 cron은 GUI 로그인 세션 밖에서 돌아 키체인 항목이 잠겨 있을 수 있다고 설명한다.
- 원본은 cron이 키체인의 구독 로그인을 읽는 방식을 피하고 토큰이나 API 키를 env로 주입하기를 권했다. 같은 계정의 대화형 세션과 cron이 키체인 항목을 공유하면 서로 로그아웃시키는 경쟁이 있었다는 보고(#79685 계열)를 들어 무인 실행에 별도 토큰을 쓰기를 권했다.

### 권한과 종료 코드 (3절)

- `--permission-mode` 값은 문서 기준 여섯이다(`manual`은 `default`의 별칭). `acceptEdits`는 읽기와 파일 편집, mkdir, touch, mv, cp만 묻지 않고 그 밖의 셸 명령과 네트워크는 묻는다. `dontAsk`는 묻게 될 호출을 모두 거부하고 읽기와 미리 허용한 도구만 실행한다. `bypassPermissions`는 전부 실행하며 격리 환경 전용이다.
- `-p`에서 승인이 필요한 호출은 allow 규칙, 훅, canUseTool, `--permission-prompt-tool`로 승인하지 않으면 거부되고 실행은 계속된다. `--permission-prompts none`은 거부 사실을 Claude에게 알리고 재시도하지 말라고 전한다. v2.1.302 이상에서 `-p`는 모드를 지정하지 않으면 default로 시작한다.
- `--allowedTools`의 패턴은 공백 뒤 `*`가 중요하다. `git diff*`는 `git diff-index`까지 맞는다. `--disallowedTools`에 도구 이름만 쓰면 도구가 문맥에서 빠지고, `--tools ""`는 내장 도구를 모두 끈다. settings.json에는 `permissions.allow`, `permissions.deny`, `permissions.denyInsteadOfPrompting`이 있다.
- `--max-turns`(기본 무제한)와 `--max-budget-usd`는 print 모드 전용이다. 예산 상한은 클라이언트 측 추정이라 청구액과 다를 수 있고 상한을 넘을 수 있다.
- `--output-format json`은 `result`, `session_id`, `total_cost_usd`(추정), `structured_output`을 준다.
- 종료 코드는 성공 0, 실패는 0이 아닌 값이라고만 문서화되어 있다. SIGTERM을 받으면 143으로 끝난다.
- `--dangerously-skip-permissions`는 root나 sudo에서 거부되고, 샌드박스 안에서는 이 검사를 건너뛴다.
- 원본은 격리 없는 방식에서 `acceptEdits` 대신 `dontAsk`에 명시 허용을 붙이기를 권했다. `acceptEdits`가 묻는 셸 명령은 무인 실행에서 거부로 끝나기 때문이다. 프로젝트 `.claude/settings.json`의 `permissions.deny`가 명령줄 플래그보다 안정적이라고 적었고, `bypassPermissions`는 네트워크 허용 목록과 non-root를 갖춘 컨테이너 방식에서만 고려하라고 했다.

### 네트워크 (4절)

- 문서의 필수 호스트 표: `api.anthropic.com`(API, 피처 플래그, 텔레메트리, WebFetch 안전 검사), `claude.ai`(계정 인증), `platform.claude.com`(Console 인증, 구독 OAuth 토큰 교환과 갱신, 폐기). 브라우저 로그인 흐름에만 쓰는 호스트와 기능이 있을 때만 쓰는 호스트(`downloads.claude.ai`, `registry.npmjs.org`, GitHub 호스트 등)는 따로 있다.
- 원본은 API 키 방식에는 `api.anthropic.com`이, 구독 방식에는 `platform.claude.com`과 `claude.ai`가 더 필요하다고 표의 설명에서 도출했다(추측 표시).
- `HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY`를 지원하고 SOCKS는 지원하지 않는다. v2.1.327 이상에서 cron이 시작한 경우 `HTTPS_PROXY`에 `http://`가 없으면 문제가 될 수 있다. 사용자 CA는 `NODE_EXTRA_CA_CERTS`다.
- `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`는 자동 업데이트, 텔레메트리, 에러 보고, 피처 플래그 조회 등을 끄고 값이 0이어도 꺼진다. `DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `DISABLE_FEEDBACK_COMMAND`, `DISABLE_AUTOUPDATER`도 있다.
- WebFetch 안전 검사는 위 변수로 꺼지지 않고 settings의 `skipWebFetchPreflight: true`로 끈다.
- `sandbox.network.allowedDomains`는 Bash 샌드박스 프록시에 대한 것이고 Claude Code 자체의 API 호출을 제한하지 않는다.
- 원본은 구독 로그인, 텔레메트리 끔, 자동 업데이트 끔 기준의 최소 허용 목록으로 `api.anthropic.com`, `platform.claude.com`, `claude.ai`를 권했다.

### 약관과 사용량 한도 (5절)

- legal-and-compliance 문서는 OAuth 인증을 구독 구매자의 일반적인 Claude Code 사용을 위한 것으로 적고, Agent SDK를 포함해 제품이나 서비스를 만드는 개발자는 API 키를 쓰라고 한다. 제3자 개발자가 사용자 대신 Free, Pro, Max, Ultra 자격 증명으로 요청을 보내거나 자격 증명을 모으는 것을 허용하지 않는다.
- 같은 절에 이 제한이 수정되지 않은 Claude Code 바이너리에 본인 구독으로 로그인하는 것을 막지 않는다는 예외 문장이 있다. 광고된 Pro, Max, Ultra 한도는 일반적인 개인 사용을 전제로 한다.
- 원본의 해석(추측 포함): 본인 구독으로 수정 없는 바이너리를 본인 머신과 cron에서 돌리는 것은 예외에 가깝고, 「ordinary, individual usage」와 자동화의 관계는 문서가 정하지 않는다. 다른 사람에게 배포하거나 다른 사용자의 토큰을 모아 쓰면 금지 영역이다.
- 문서에서 확인한 한도 메시지는 「You've hit your session limit」, 「You've hit your weekly limit」 등이다. 5시간 창과 주간 창 설명은 Team/Enterprise 좌석에 대한 것이고 Pro/Max의 창 길이는 확인하지 않았다.
- headless 호출은 같은 구독 한도를 쓴다. 원본은 10분마다 도는 cron이 한도를 빠르게 소진할 수 있다고 적었다.
- 한도 도달 때 `-p`의 출력과 종료 코드는 문서에 없다.
- `claude auth status`는 로그인되어 있으면 0, 아니면 1을 반환한다. 만료 10일 안에는 `-p` 텍스트 출력의 stderr에 `Warning: this sign-in` 경고가 나온다.
- 원본은 배포하거나 남의 자격 증명을 다루면 API 키로 바꾸고, 실행 전에 `claude auth status`로 상태를 확인하기를 권했다. 약관 해석은 법률 판단이 아니므로 약관 원문과 지원 문의로 확인하라고 적었다.

### GitHub Actions (6절)

- claude-code-action은 `claude_code_oauth_token` 입력으로 `claude setup-token`의 구독 토큰을 받는다. OAuth 토큰을 쓰면 실행이 구독을 사용한다.
- 스케줄 워크플로는 기본 브랜치에서만 돌고, 공개 저장소는 60일 활동이 없으면 스케줄이 꺼진다. 스케줄 실행은 저장소 사용자 누군가가 실행한 것으로 보이며 봇이면 `allowed_bots`에 넣는다.
- claude-code-base-action의 입력 이름도 `claude_code_oauth_token`이다. README는 이슈나 포크 PR 같은 신뢰되지 않은 입력에는 claude-code-action을 쓰라고 권한다(2차 자료, 최신 README 미확인).
- 문서는 조직 공용 secret에는 API 키를 쓰라고 권한다. OAuth 토큰은 발급자 구독에 묶인다.
- 원본은 개인 저장소라면 Actions 스케줄이 로컬 cron보다 낫다고 적었다. 맥이 꺼져 있어도 돌고 키체인 문제가 없고 로그가 남는다. 단점으로 10분 주기의 Actions 분 사용, 기본 브랜치 한정, 이슈 본문을 프롬프트로 쓸 때의 프롬프트 주입 위험을 들었다.

### 샌드박스와 Docker (7절)

- sandbox는 기본 꺼짐이다. macOS는 Seatbelt, Linux와 WSL2는 bubblewrap과 socat을 쓰고 네이티브 Windows에서는 샌드박스 없이 실행된다.
- 쓰기는 작업 디렉터리와 임시 디렉터리, 추가한 디렉터리로 제한되고, 읽기는 `~/.ssh`, `~/.aws` 같은 자격 증명 위치를 빼고 대부분 허용된다. 네트워크는 허용 도메인만 통과하고 시작 때 비어 있다.
- `dangerouslyDisableSandbox` 재시도는 `-p`에서 승인자가 없으면 거부되고, `"allowUnsandboxedCommands": false`로 끌 수 있다.
- 문서는 악성 명령을 막는 데 샌드박스 제한에 기대지 말라고 경고한다. 훅, MCP 서버, 상태줄 명령은 샌드박스 밖에서 전체 권한으로 돈다. `docker`는 샌드박스와 호환되지 않는다.
- devcontainer 문서는 `--dangerously-skip-permissions`로 돌리면 `~/.claude`의 자격 증명을 포함해 컨테이너 안의 것이 유출될 수 있다고 경고하고 호스트 비밀을 마운트하지 말라고 권한다.
- devcontainer 참조 구현의 `init-firewall.sh`(2026-12-10 기준 main)는 GitHub IP 대역, `registry.npmjs.org`, `api.anthropic.com`, `sentry.io`, `statsig.com`, VS Code 관련 호스트 셋을 허용한다. 방화벽에는 `NET_ADMIN`, `NET_RAW` 권한이 필요하다.
- 원본은 Docker가 가장 현실적인 격리이고 sandbox는 보조 장치로만 쓰기를 권했다. `--dangerously-skip-permissions`는 컨테이너 안에서 non-root로, 호스트 비밀 없이 쓰라고 했다.

### 종합 권고

원본은 현재 설계 기준으로 다음을 권했다.

- 인증: `setup-token`의 1년짜리 토큰을 `CLAUDE_CODE_OAUTH_TOKEN`으로만 넘기고 `env -u ANTHROPIC_API_KEY`로 API 키를 제거한다. `--bare`는 쓰지 않는다.
- 실행 환경: macOS cron 대신 non-root Docker나 Actions 스케줄을 먼저 검토한다.
- 권한: `--permission-mode dontAsk`, `--allowedTools` 명시, `--disallowedTools`, `--max-turns`, `--permission-prompts none`.
- 네트워크: 세 호스트를 허용하고 텔레메트리와 자동 업데이트를 끈다. 나머지는 실측 뒤 더한다.
- 약관: 본인 구독, 수정 없는 바이너리, 본인 머신이면 예외 영역에 가깝고 배포나 남의 자격 증명이면 API 키로 바꾼다.
- 한도: 10분 주기는 구독 한도에 불리하므로 `/usage`로 소진 속도를 먼저 잰다.

## 어긋나는 것

- devcontainer 방화벽 스크립트는 `sentry.io`, `statsig.com`을 허용하는데 문서의 네트워크 표에는 두 호스트가 없다.

## 확인하지 않은 것

- 인증(1절): setup-token 토큰의 실제 만료일과 폐기 방법. `claude auth status --text`가 setup-token 자격에 대해 출력하는 줄.
- 키체인(2절): 이 머신에서 cron과 LaunchAgent로 `claude auth status --text`와 `claude -p "ping"`을 돌린 결과 비교. 쓰는 버전에서 위 이슈들이 재현되는지.
- 권한(3절): 인증 실패, 사용량 한도, 예산 초과, 턴 초과의 종료 코드 번호. `--max-turns` 도달 때의 출력 형식과 종료 코드. `dontAsk`에서 `Edit`를 허용하지 않아도 편집이 되는지.
- 네트워크(4절): 허용 목록만으로 `claude -p`가 끝까지 도는지. `statsig.com`, `sentry.io`가 필수인지.
- 약관과 한도(5절): 한도 도달 때 `claude -p`의 stdout 문구와 종료 코드. 10분 주기 호출이 5시간 창 안에서 얼마나 소진되는지. 약관의 「ordinary use」 해석.
- Actions(6절): claude-code-action의 최신 버전과 입력 이름. 스케줄 지연과 분 사용량. 구독 OAuth 토큰이 러너에서 만료 없이 도는지(#38813 관련).
- 격리(7절): 컨테이너 안에서 `claude -p`가 `~/.claude`를 쓸 수 있는지와 `--read-only`에서 막히는 경로. 방화벽 목록이 구독 인증과 텔레메트리 끔 조건에서 충분한지. `statsig.com`, `sentry.io`의 필요 여부.

## 규범 후보

- 무인 실행은 `CLAUDE_CODE_OAUTH_TOKEN`과 `ANTHROPIC_API_KEY` 가운데 하나만 env에 두고, 구독 토큰을 쓸 때 `--bare`를 붙이지 않는다.
- 격리 없는 무인 실행은 `--permission-mode dontAsk`에 `--allowedTools`를 명시하고 `--max-turns`를 건다.
- `--dangerously-skip-permissions`는 호스트 비밀을 마운트하지 않은 컨테이너 안에서 non-root로만 쓴다.
- 토큰 값은 파일과 기록에 적지 않고 실행 시점에 env로만 넘긴다.
