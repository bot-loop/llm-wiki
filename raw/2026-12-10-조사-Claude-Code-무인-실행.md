# Claude Code headless(-p) 무인 실행 조사 보고서

조사일: 2026-12-10 기준. 공식 문서는 code.claude.com/docs 를 우선했고, 문서에 없는 내용은 "(추측)" 또는 "(직접 검증 필요)"로 표시했다.
표기: (a) 확인된 사실과 URL, (b) 이 상황에서의 권고, (c) 문서로 확인되지 않아 직접 돌려 봐야 하는 것.

---

## 1. setup-token, CLAUDE_CODE_OAUTH_TOKEN, 인증 우선순위, --bare

### (a) 확인된 사실
- `claude setup-token`은 브라우저 승인 흐름을 거쳐 토큰을 터미널에 출력한다. 토큰을 저장하지는 않으므로 복사해서 `CLAUDE_CODE_OAUTH_TOKEN`에 넣어야 한다. 유효 기간은 "one-year OAuth token"으로 문서화되어 있다. 필요한 구독은 Pro, Max, Ultra, Team, Enterprise. Remote Control 세션과 claude.ai 커넥터는 이 토큰으로 만들 수 없다.
  - https://code.claude.com/docs/en/authentication.md (섹션 "Generate a long-lived token")
- 폐기(revoke) 방법: 이 토큰 전용 폐기 절차는 문서에서 찾지 못했다. 문서에 있는 것은 Console/프로필 로그인에 대한 `/logout`(자격 증명 제거와 폐기)과 `claude auth logout`, `ant auth logout`뿐이다. setup-token 폐기는 (추측) claude.ai 계정 설정에서 세션을 끊는 방식일 수 있으나 문서로 확인되지 않았다.
  - 같은 페이지, 섹션 "Anthropic profiles and federation credentials"
- 인증 우선순위(문서 기준, 높은 순서):
  1. 클라우드 제공자 변수(CLAUDE_CODE_USE_BEDROCK/VERTEX/FOUNDRY)
  2. ANTHROPIC_AUTH_TOKEN (Bearer)
  3. ANTHROPIC_API_KEY (X-Api-Key). 대화형에서는 한 번 승인해야 하지만 `-p`에서는 "the key is always used when present"
  4. apiKeyHelper 스크립트 출력
  5. CLAUDE_CODE_OAUTH_TOKEN
  6. Anthropic 프로필/연합 자격 증명 (ANTHROPIC_PROFILE 등)
  7. /login으로 저장된 구독 OAuth (키체인 또는 .credentials.json)
  - https://code.claude.com/docs/en/authentication.md (섹션 "Authentication precedence")
- 중요: 셸에 ANTHROPIC_API_KEY가 설정되어 있으면 구독이 있어도 API 키가 쓰인다. 구독 로그인을 쓰려면 `unset ANTHROPIC_API_KEY`가 필요하다.
  - 같은 페이지, 그리고 https://code.claude.com/docs/en/env-vars.md (ANTHROPIC_API_KEY 항목)
- `--bare`: 훅, 스킬, 커스텀 명령, 서브에이전트, MCP 서버, 자동 메모리, CLAUDE.md의 자동 탐색을 건너뛴다. 중요한 점은 bare 모드가 OAuth 자격 증명과 시스템 키체인을 아예 읽지 않는다는 것이다. 인증은 ANTHROPIC_API_KEY 또는 --settings로 넘기는 apiKeyHelper로 해야 한다. 문서는 "Bare mode does not read CLAUDE_CODE_OAUTH_TOKEN"이라고 명시한다.
  - https://code.claude.com/docs/en/headless.md (섹션 "Start faster with bare mode")
  - https://code.claude.com/docs/en/cli-reference.md (--bare 항목: "Sets CLAUDE_CODE_SIMPLE")
- `-p`에서의 차이: 대화형 로그인 프롬프트가 없으므로 인증 실패는 프롬프트 없이 결과 문자열로 출력된다. 문서는 "When a failure happens inside the run, such as missing authentication, Claude Code prints the failure as the result on stdout"라고 한다.
  - https://code.claude.com/docs/en/headless.md (섹션 "Basic usage")

### (b) 이 상황에서의 권고
- 무인 실행의 인증은 `CLAUDE_CODE_OAUTH_TOKEN`(구독) 또는 `ANTHROPIC_API_KEY`(API 과금) 둘 중 하나를 명시적으로 고른다. 둘 다 env에 두면 API 키가 이긴다.
- `--bare`를 쓰면 구독 토큰이 안 먹는다. 구독 인증을 쓰려면 `--bare`를 빼고, 대신 `--settings`와 `--setting-sources`로 로드 범위를 줄이는 방식을 택한다(섹션 3 참고).
- 토큰은 파일에 평문으로 두지 말고 Keychain 항목이나 Docker secret에서 읽어 env로만 넘긴다. 토큰 값은 이 보고서에 적지 않았다.

```bash
# 예: 1회 발급 후 보관 (값은 셸 히스토리에 남지 않도록 주의)
claude setup-token          # 출력된 토큰을 안전한 저장소에 보관
# 실행 시점에만 주입
CLAUDE_CODE_OAUTH_TOKEN="$(security find-generic-password -s my-claude-oauth -w)" \
  env -u ANTHROPIC_API_KEY claude -p "..." 
```
(추측이 아닌 문서 근거: `env -u`로 API 키를 확실히 제거하는 방식은 문서의 `unset ANTHROPIC_API_KEY` 권고와 같다. 키체인 조회 명령 자체는 문서 밖의 예시다.)

### (c) 직접 검증 필요
- setup-token 토큰의 실제 만료일과 폐기 방법(claude.ai 설정 화면에서 끊는지 여부).
- `claude auth status --text`가 setup-token 자격에 대해 어떤 줄을 출력하는지(`loginExpiresAt`은 "stored login"에 대한 것으로만 문서화됨).

---

## 2. macOS cron과 launchd의 키체인 접근

### (a) 확인된 사실
- macOS에서 구독 로그인은 암호화된 키체인에 저장된다. 키체인 쓰기가 거부되면(예: SSH 세션에서 잠긴 경우) `~/.claude/.credentials.json`(0600)으로 대체 저장된다.
  - https://code.claude.com/docs/en/authentication.md (섹션 "Credential management")
- 문서는 cron과 launchd의 차이를 설명하지 않는다. 키체인 접근 제약에 대한 공식 설명도 찾지 못했다.
- 관련 GitHub 이슈(anthropics/claude-code, 이번 조사에서 `gh issue view`로 상태 확인):
  - #9403 "[BUG] v2.0.14 macOS Keychain issue - OAuth authentication doesn't persist without security unlock-keychain each session" CLOSED (2025-10-11)
  - #24343 "[Bug] v2.1.37 regression: OAuth authentication fails in sdk-cli/headless mode on macOS (cron-spawned processes)" CLOSED (2026-02-09)
  - #38813 "[BUG] OAuth tokens expire silently, breaking unattended automation (LaunchAgent/cron)" CLOSED (2026-03-25)
  - #79685 "Headless `claude -p` fails 'OAuth session expired and could not be refreshed' while concurrent interactive session works" CLOSED (2026-07-21)
  - #80075 "claude -p fails to authenticate outside an attended Terminal session (401), despite valid credentials" CLOSED (2026-07-22)
  - 주의: CLOSED 상태가 곧 수정을 뜻하지는 않는다. 닫힌 사유(수정 버전 또는 중복/무효)는 이번에 확인하지 않았다.
- 2차 자료(검색 결과, 공식 아님): 여러 글이 cron은 GUI 로그인 세션 밖에서 돌기 때문에 키체인 항목이 잠겨 있을 수 있다고 설명한다(https://openclawdc.com/blog/claude-code-works-in-terminal-fails-in-cron/ 등). 공식 문서로 확인되지는 않았다.

### (b) 이 상황에서의 권고
- cron으로 키체인 구독 로그인을 읽히는 방식은 피한다. 이슈 목록을 보면 같은 계열의 실패가 여러 번 보고되었다.
- 무인 실행에는 `CLAUDE_CODE_OAUTH_TOKEN`(setup-token) 또는 API 키를 env로 주입한다.
- launchd를 쓰면 LaunchAgent(사용자 gui 세션)가 cron보다 키체인 접근 조건이 나을 수 있으나 (추측) 확실하지 않다. 어느 쪽이든 토큰 env 주입이 가장 단순하다.
- 같은 계정의 대화형 세션과 cron이 키체인 항목을 공유하면 서로 로그아웃시키는 경쟁이 있었다는 보고가 있다(#79685 계열). 무인 실행은 별도 토큰을 쓴다.

### (c) 직접 검증 필요
- 이 머신에서 cron과 LaunchAgent 각각으로 `claude auth status --text`와 `claude -p "ping"`을 실행해 결과를 비교한다.
- 사용 중인 Claude Code 버전에서 위 이슈들이 재현되는지.

---

## 3. headless 권한: --permission-mode, 도구 허용·거절, 종료 코드

### (a) 확인된 사실
- --permission-mode 값(문서 기준 6개, `manual`은 `default`의 별칭):
  | 모드 | 묻지 않고 실행하는 것 | 용도 |
  |---|---|---|
  | default | 읽기 등 승인 불필요 동작 | 민감한 작업 |
  | acceptEdits | 읽기, 파일 편집, mkdir/touch/mv/cp. 그 밖의 셸 명령과 네트워크는 여전히 묻는다 | 검토 중인 코드 반복 수정 |
  | plan | 읽기 + (auto 가능 시) 분류기 승인 명령 | 탐색 |
  | auto | 분류기가 위험하다고 판단한 것만 차단 | 긴 작업 |
  | dontAsk | 묻게 될 호출은 전부 자동 거부. 읽기와 미리 허용한 도구만 실행 | 잠긴 CI, 스크립트 |
  | bypassPermissions | 전부 실행 (격리 환경 전용) | 격리 컨테이너 |
  - https://code.claude.com/docs/en/permission-modes.md
- `-p`에서의 동작: 승인이 필요한 호출은 allow 규칙, 훅, canUseTool, --permission-prompt-tool 중 하나로 승인하지 않으면 거부된다. 멈추는 것이 아니라 거부하고 계속 진행한다(문서는 "Calls needing approval are denied unless you approve them ..."). `--permission-prompts none`을 주면 거부 사실을 Claude에게 알리고 재시도하지 말라고 전하며 실행을 이어 간다.
  - https://code.claude.com/docs/en/headless.md (섹션 "Auto-approve tools", "Turn off permission prompts in unattended runs")
  - 시작 모드: v2.1.302 이상에서 `-p`는 권한 모드를 지정하지 않으면 Manual(=default)로 시작한다.
- 도구 허용·거절:
  - `--allowedTools "Read,Edit,Bash(go test *),Bash(git diff *)"`: 승인 없이 실행. 공백 뒤 `*`가 중요하다(`git diff*`는 `git diff-index`까지 매칭).
  - `--disallowedTools "Bash(rm *)"`: 해당 패턴만 거부. 도구 이름만 쓰면 도구를 컨텍스트에서 제거한다.
  - `--tools`: 내장 도구 자체를 제한(`""`로 전부 끔).
  - settings.json의 `permissions.allow`, `permissions.deny`, `permissions.denyInsteadOfPrompting`(true면 프롬프트 대신 거부).
  - https://code.claude.com/docs/en/cli-reference.md (--allowedTools, --disallowedTools, --tools)
  - https://code.claude.com/docs/en/headless.md (섹션 "Create a commit")
- `--max-turns`: 에이전트 턴 수 제한(print 모드 전용), 기본 무제한.
- `--max-budget-usd`: 추정 API 지출이 상한에 닿으면 중단(print 모드 전용). 클라이언트 측 추정이며 청구액과 다를 수 있다. 상한을 넘을 수 있으니 여유를 둔다.
  - https://code.claude.com/docs/en/cli-reference.md
- `--output-format json`: `result`(텍스트 결과), `session_id`, 메타데이터, `total_cost_usd`(추정), `structured_output`(--json-schema 사용 시). `stream-json`은 줄 단위 JSON 이벤트.
  - https://code.claude.com/docs/en/headless.md (섹션 "Get structured output")
- 종료 코드: 성공은 0, 실패는 0이 아닌 값이라고만 문서화되어 있다. 개별 번호(예: 1, 2)의 뜻은 찾지 못했다. SIGTERM을 받으면 143으로 끝난다.
  - https://code.claude.com/docs/en/headless.md (섹션 "Stop a run with SIGTERM")
- 권한 우회 플래그 주의: `--dangerously-skip-permissions`(=bypassPermissions)는 root/sudo에서 거부된다. 컨테이너에서는 non-root 사용자로 실행해야 한다. 샌드박스 안에서는 이 검사를 건너뛴다.
  - https://code.claude.com/docs/en/permission-modes.md (섹션 "bypassPermissions")

### (b) 이 상황에서의 권고
- (가) 격리 없는 방식에는 `acceptEdits` 대신 `dontAsk`에 명시 허용을 붙이는 편이 안전하다. acceptEdits는 셸 명령을 묻는데, 무인 실행에서는 그 질문이 거부로 끝난다.
```bash
claude -p "<이슈 본문에서 만든 작업 지시>" \
  --permission-mode dontAsk \
  --allowedTools "Read,Edit,Bash(go test ./...),Bash(go vet ./...),Bash(gofmt *)" \
  --disallowedTools "Bash(rm *)" \
  --max-turns 30 \
  --max-budget-usd 2 \
  --permission-prompts none \
  --output-format json
```
  (주의: `--max-budget-usd`는 API 추정 지출 기준이다. 구독 인증에서 이 값이 어떻게 계산되는지는 확인하지 못했다. 섹션 5 참고.)
- 프로젝트의 `.claude/settings.json`에 `permissions.deny`로 `Bash(curl *)`, `Read(~/.ssh/**)` 등을 넣어 두면 명령줄 플래그보다 안정적이다. 문서 근거는 settings reference(https://code.claude.com/docs/en/settings-reference.md)이며 이번에 전문은 읽지 않았다.
- 컨테이너(나) 방식에서만 `--permission-mode bypassPermissions`를 고려한다. 그때도 네트워크 허용 목록과 non-root가 전제다.

### (c) 직접 검증 필요
- 정확한 종료 코드 번호(인증 실패, 사용량 한도, 예산 초과, 턴 초과가 각각 몇 번인지).
- `--max-turns` 도달 시 출력 형식과 종료 코드.
- dontAsk에서 `Edit`를 allow로 명시하지 않아도 파일 편집이 되는지(문서상 "read-only tools unless granted"로 보이나 이번에 실행 확인 안 함).

---

## 4. 네트워크: 최소 허용 호스트, 프록시, 텔레메트리 끄기

### (a) 확인된 사실
- 필수 호스트(문서 표 기준, https://code.claude.com/docs/en/network-config.md "Network access requirements"):
  - `api.anthropic.com`: API 요청, 피처 플래그, 텔레메트리 이벤트. WebFetch 안전 검사에도 쓰인다.
  - `claude.ai`: claude.ai 계정 인증
  - `platform.claude.com`: Console 인증. 구독 로그인도 OAuth 토큰 교환·갱신·폐기에 이 호스트가 필요하다고 명시된다.
  - `claude.com`: 로그인 시 브라우저 페이지(대화형 로그인 단계에서 필요. 무인 실행에서는 필요성 낮음, 추측)
  - `sso.claude.com`, `hcaptcha.com`, `*.hcaptcha.com`: 브라우저 로그인 흐름 전용
  - 그 밖에 `downloads.claude.ai`(네이티브 설치/업데이트), `registry.npmjs.org`(npm 설치 또는 npx MCP), `github.com`, `api.github.com`, `raw.githubusercontent.com`, `code.claude.com` 등은 쓰는 기능이 있을 때만 필요하다.
- API 키 방식에서 필수는 `api.anthropic.com`이다. 구독 방식에서는 여기에 `platform.claude.com`과 `claude.ai`가 더해진다. 문서는 구독 방식과 API 키 방식의 호스트 목록을 따로 나누지 않으므로 (추측) 위 차이는 표의 설명에서 도출한 것이다.
- 프록시: `HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY`를 지원한다. 우선순위는 `https_proxy`, `HTTPS_PROXY`, `http_proxy`, `HTTP_PROXY` 순이다. SOCKS는 지원하지 않는다. v2.1.327 이상에서 cron이 시작한 경우 `HTTPS_PROXY`에 `http://`가 없으면 문제가 될 수 있으니 완전한 URL로 쓴다. 사용자 정의 CA는 `NODE_EXTRA_CA_CERTS`, 클라이언트 인증서는 `CLAUDE_CODE_CLIENT_CERT`/`CLAUDE_CODE_CLIENT_KEY`.
- 텔레메트리와 업데이트 끄기:
  - `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`: 자동 업데이트, 텔레메트리, 에러 보고, /feedback, 릴리스 노트, PR 상태 확인, 피처 플래그 조회 등을 끈다. 값이 0이어도 꺼진다는 점이 특이하다(해제는 변수를 unset). 두 Datadog 수집 호스트를 끈다고 명시되어 있다.
  - `DISABLE_TELEMETRY=1`: 메트릭 전송 끔. 이 변수를 설정하면 피처 플래그 조회도 꺼진다.
  - `DISABLE_ERROR_REPORTING=1`: 에러 보고 끔.
  - `DISABLE_FEEDBACK_COMMAND=1`: /feedback 끔.
  - `DISABLE_AUTOUPDATER=1`: 자동 업데이트 끔. devcontainer 문서의 예시에 나온다(https://code.claude.com/docs/en/devcontainer.md, "Enforce organization policy").
  - https://code.claude.com/docs/en/env-vars.md, https://code.claude.com/docs/en/data-usage.md (섹션 "Telemetry services", "Default behaviors by API provider")
- 텔레메트리를 끄면 필요한 호스트가 줄어든다. 문서 표에서 `http-intake.logs.us5.datadoghq.com`과 `browser-intake-us5-datadoghq.com`은 "Optional"로 표시되어 있다. 단, 웹 검색 도구(WebFetch)의 안전 검사(`api.anthropic.com`)는 `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`로 꺼지지 않는다. 끄려면 settings의 `skipWebFetchPreflight: true`를 쓴다.
- 샌드박스 격리 참고: 샌드박스 네트워크 설정은 `sandbox.network.allowedDomains`로 호스트를 허용하는데, 이는 Bash 샌드박스 프록시에 대한 것이고 Claude Code 자체 API 호출을 그 목록으로 제한하는 것은 아니다.
  - https://code.claude.com/docs/en/sandboxing.md

### (b) 이 상황에서의 권고
- 구독 로그인 + 텔레메트리 끔 + 자동 업데이트 끔 기준 최소 허용 목록(문서 근거):
  - `api.anthropic.com`, `platform.claude.com`, `claude.ai`
  - 필요 시: `registry.npmjs.org`(npm 설치 방식일 때), `github.com`/`api.github.com`(Go 도구가 git을 쓰는 경우는 별도)
  - 선택: `*.frame.claudeusercontent.com`은 Artifact 도구를 끄면(`CLAUDE_CODE_DISABLE_ARTIFACT=1`) 불필요
- 무인 실행 env 예:
```bash
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
export DISABLE_AUTOUPDATER=1
export ENABLE_CLAUDEAI_MCP_SERVERS=false
export HTTPS_PROXY=http://proxy.internal:3128
export NO_PROXY=localhost,127.0.0.1
```
- 주의: `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`를 켜면 원격 제어 등 피처 플래그 의존 기능이 꺼진다. 무인 `-p`에는 영향이 없다고 본다(추측).

### (c) 직접 검증 필요
- 허용 목록만으로 `claude -p`가 끝까지 도는지. 방법: 프록시 로그에서 차단된 호스트를 확인하며 한 번 실행해 본다.
- `statsig.com`, `sentry.io`는 문서 표에 없다. 방화벽 스크립트에는 있으나(섹션 7) 필수인지 문서로 확인되지 않았다.

---

## 5. 구독 자동화의 약관·정책과 사용량 한도

### (a) 확인된 사실
- 약관 근거: https://code.claude.com/docs/en/legal-and-compliance.md (섹션 "Authentication and credential use")
  - "OAuth authentication is intended exclusively for purchasers of Claude Free, Pro, Max, Ultra, Team, and Enterprise subscription plans and is designed to support ordinary use of Claude Code and other native Anthropic applications."
  - "Developers building products or services that interact with Claude's capabilities, including those using the Agent SDK, should use API key authentication ..."
  - "Anthropic does not permit third-party developers to offer Claude.ai login into their own applications, or to route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users. ... developers may not collect, store, or intermediate Claude.ai credentials or session tokens."
  - 같은 섹션의 예외 문장: 이 제한은 "does not prevent an end user from signing in to the unmodified Claude Code binary with their own Claude subscription".
  - "Advertised usage limits for Pro, Max, and Ultra plans assume ordinary, individual usage of Claude Code and the Agent SDK."
- 해석(추측 포함): 본인이 본인 구독으로 수정되지 않은 claude 바이너리를 본인 머신과 본인 cron에서 돌리는 것은 "end user signs in with their own subscription" 예외에 가깝다. 다만 "ordinary, individual usage"와 "automation" 해석은 문서가 명확히 정하지 않는다. 이 도구를 다른 사람에게 배포하거나, 다른 사용자의 구독 토큰을 모아 쓰면 명백히 금지 영역이다.
- 한도: 문서에서 확인된 것은 다음 메시지 문자열이다: "You've hit your session limit", "You've hit your weekly limit", "You've hit your Opus limit", "You've hit your Sonnet limit", "Usage limit reached · wrapping up". 한도가 5시간 창과 주간 창이라는 설명은 Team/Enterprise seat 허용량에 대한 costs 문서 내용이다. Pro/Max의 창 길이는 이번에 확인하지 않았다.
  - https://code.claude.com/docs/en/errors.md (섹션 "usage-limits" 항목들)
  - https://code.claude.com/docs/en/costs.md (섹션 "Claude for Teams and Enterprise")
- 한도가 headless 호출에 적용되는 방식: 같은 구독 한도를 공유한다(문서상 "The allowance is shared with Claude chat and Cowork"는 Team/Enterprise에 대한 설명). 10분마다 도는 cron은 한도를 빠르게 소진할 수 있다. `costs.md`는 세션이 길수록 컨텍스트 재전송으로 사용량이 커진다고 설명한다.
- 한도 도달 시 `-p`의 출력과 종료 코드: 문서에 `-p` 전용 설명이 없다. errors 페이지는 대화형 메시지 문자열만 나열한다. 대화형에는 "wait for a usage limit to reset" 기능이 있다(https://code.claude.com/docs/en/interactive-mode.md 참조, 이번에 전문 미확인). `-p`에서 이 기능이 동작하는지는 확인하지 못했다.
- 로그인 만료: `claude auth status --text`의 `Sign-in ends` 줄, `-p` 텍스트 출력의 stderr 경고 `Warning: this sign-in`(만료 10일 이내). `claude auth status`는 로그인되어 있으면 0, 아니면 1을 반환한다.
  - https://code.claude.com/docs/en/authentication.md (섹션 "Check when a stored login ends")
  - https://code.claude.com/docs/en/cli-reference.md (claude auth status 항목)

### (b) 이 상황에서의 권고
- 개인 용도(본인 구독, 수정 없는 바이너리, 본인 머신)로 10분 주기 실행은 문서상 가장 가까운 허용 영역이다. 법률 판단이 아니므로 확실한 답은 Anthropic 약관 원문과 지원 문의로 확인한다.
- 도구를 공개 배포하거나 다른 사람의 자격 증명을 다루면 API 키 방식으로 바꾼다.
- 10분 주기는 구독 한도 측면에서 공격적이다. 실행 전에 `claude auth status`로 상태를 확인하고, 이슈가 없으면 `-p`를 호출하는 식으로 가볍게 만든다.

```bash
# 실행 전 로그인 상태 확인 (로그인 안 되면 종료 1)
claude auth status --text >/dev/null 2>&1 || { echo "login missing" >&2; exit 1; }
```

### (c) 직접 검증 필요
- 구독 한도 도달 시 `claude -p`의 stdout 문구와 종료 코드(실제로 한도에 걸려 본다. 한도 소진은 다른 작업에 영향이 있으니 주의).
- 10분 주기 호출이 5시간 창 안에서 얼마나 소진되는지(`/usage`로 측정).
- 약관의 "ordinary use" 해석은 Anthropic 지원 문의가 필요하다.

---

## 6. GitHub Actions 대안: claude-code-action, claude-code-base-action

### (a) 확인된 사실
- anthropics/claude-code-action은 `claude_code_oauth_token` 입력으로 구독 토큰을 받는다. 워크플로 예: `claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}`. 토큰은 `claude setup-token`으로 로컬에서 만든다.
  - https://code.claude.com/docs/en/github-actions.md (섹션 "Manual setup", "Action parameters")
- 스케줄 예(문서에 있음): `on: schedule: - cron: "0 9 * * *"`, 프롬프트는 `prompt`, 도구는 `claude_args`의 `--allowedTools`로 허용한다. 스케줄 워크플로는 기본 브랜치에서만 돌고, 공개 저장소는 60일 활동이 없으면 스케줄이 꺼진다.
  - https://code.claude.com/docs/en/github-actions.md (섹션 "Run on a schedule")
- 제약: 스케줄 실행은 저장소 사용자 중 누군가가 실행한 것으로 보이며, 봇 사용자라면 `allowed_bots`에 넣어야 한다.
- 비용: GitHub Actions 분(minutes)과 API 토큰(또는 `CLAUDE_CODE_OAUTH_TOKEN`이면 구독 사용)이 든다. 문서는 OAuth 토큰을 쓰면 실행이 구독을 사용한다고 명시한다.
  - https://code.claude.com/docs/en/github-actions.md (섹션 "Manage costs")
- claude-code-base-action: 입력 이름은 `claude_code_oauth_token`이다(환경변수 이름 `CLAUDE_CODE_OAUTH_TOKEN`이 아님). README 예에 OAuth 사용이 나온다. 같은 README는 이슈나 포크 PR처럼 신뢰되지 않은 입력을 다루면 claude-code-action을 쓰라고 권한다. 2차 자료 기준이며 최신 README는 직접 확인하지 않았다.
  - https://github.com/anthropics/claude-code-base-action (검색 결과로 확인, 전문 미확인)
- 토큰 공유 주의: 조직 공용 secret에는 API 키를 쓰라고 문서가 권한다. OAuth 토큰은 발급자 구독에 묶인다.
  - https://code.claude.com/docs/en/github-actions.md (섹션 "Set up for an organization")

### (b) 이 상황에서의 권고
- 개인 저장소라면 Actions의 schedule이 로컬 cron보다 낫다. 맥이 꺼져 있어도 돌고, 키체인 문제가 없고, 로그가 남는다. 다만 "자기 도구의 바이너리"를 Actions 러너에서 빌드하고, 실행 로그와 저장소 쓰기 권한을 고려해야 한다.
- 장점: 키체인과 GUI 세션 문제가 없다. 공개 로그로 디버깅이 된다. 비밀값은 secret으로만 주입된다.
- 단점: 10분 주기는 Actions 분을 많이 쓴다(GitHub 최소 스케줄 간격과 지연이 있다는 것은 (추측) 일반 GitHub 동작). 실행이 기본 브랜치에서만 된다. 이슈 본문으로 작업하면 프롬프트 주입 위험이 생긴다(섹션 7의 샌드박스 경고와 같은 맥락). 실제 cron 주기 정확도는 (추측) 지연이 있을 수 있다.
- 예시 워크플로(자기 도구를 빌드하고 claude를 실행, 값은 secret에서만):
```yaml
on:
  schedule:
    - cron: "*/10 * * * *"
permissions:
  contents: write
  issues: read
jobs:
  work:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-go@v5
        with: { go-version: "1.24" }
      - run: go build -o ./mytool ./cmd/mytool
      - uses: anthropics/claude-code-action@v1
        with:
          claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
          prompt: "Run ./mytool to pick the next issue and make the change."
          claude_args: "--max-turns 30 --allowedTools Read,Edit,Bash(go test *)"
```
  (주의: 위 예시의 `prompt`와 mytool 호출은 자기 도구에 맞게 바꿔야 한다. `schedule`은 "*/10"이 최소 간격 근처이며 실제 간격은 보장되지 않는다는 점은 (추측)이다.)

### (c) 직접 검증 필요
- claude-code-action의 최신 버전과 입력 이름(`claude_code_oauth_token`)을 실제 저장소에서 확인.
- schedule 지연과 분 사용량.
- 구독 OAuth 토큰이 Actions 러너에서 만료 없이 도는지(섹션 2의 만료 이슈 #38813 관련).

---

## 7. Claude Code sandbox와 Docker 격리, devcontainer 방화벽 허용 목록

### (a) 확인된 사실
- sandbox 기능: 기본 꺼짐. macOS는 Seatbelt, Linux/WSL2는 bubblewrap과 socat을 쓴다. 네이티브 Windows에서는 명령이 샌드박스 없이 실행된다.
  - https://code.claude.com/docs/en/sandboxing.md
- 쓰기는 작업 디렉터리, 사용자별 임시 디렉터리, 추가한 디렉터리로 제한된다. 읽기는 `~/.ssh`, `~/.aws` 같은 자격 증명 위치를 빼고 대부분 허용된다. 네트워크는 허용 도메인만 프록시로 통과한다(시작 시 비어 있음).
- 설정 키: `sandbox.enabled`, `sandbox.filesystem.allowWrite/denyWrite/denyRead/allowRead`, `sandbox.network.allowedDomains/deniedDomains`, `allowUnsandboxedCommands`.
- 샌드박스 탈출 경로: `dangerouslyDisableSandbox` 재시도. `-p`에서 승인자가 없으면 재시도는 거부된다(섹션 "headless" 문서에 명시). `"allowUnsandboxedCommands": false`로 끌 수 있다.
- 보안 경계에 대한 문서의 경고: "Don't rely on any of the sandbox's restrictions ... to stop a malicious command." 훅, MCP 서버, 상태줄 명령은 샌드박스 밖에서 전체 권한으로 돈다.
- Docker: "`docker` is incompatible with the sandbox." 문서는 Claude Code 프로세스 자체를 컨테이너나 VM에서 돌리는 것을 권장하고, 환경 비교는 https://code.claude.com/docs/en/sandbox-environments.md 에 있다(이번에 전문 미확인).
- devcontainer 문서 경고: "When executed with `--dangerously-skip-permissions`, dev containers do not prevent a malicious project from exfiltrating anything accessible inside the container, including the Claude Code credentials stored in ~/.claude." 호스트 비밀(`~/.ssh`, 클라우드 자격 증명)을 마운트하지 말라고 권장한다.
  - https://code.claude.com/docs/en/devcontainer.md (섹션 상단 경고)
- devcontainer 참조 구현의 방화벽 스크립트(`init-firewall.sh`, 저장소 `anthropics/claude-code`)가 기본 허용하는 목록은 다음과 같다(gh API로 확인, 2026-12-10 기준 main):
  - GitHub 공개 IP 대역(`api.github.com/meta`의 web, api, git 범위)
  - `registry.npmjs.org`
  - `api.anthropic.com`
  - `sentry.io`
  - `statsig.com`
  - `marketplace.visualstudio.com`
  - `vscode.blob.core.windows.net`
  - `update.code.visualstudio.com`
  - 방화벽은 `NET_ADMIN`과 `NET_RAW` 권한이 필요하다(devcontainer 문서). 이 권한은 Claude Code 자체에는 필요 없고 선택 사항이다.
  - https://github.com/anthropics/claude-code/blob/main/.devcontainer/init-firewall.sh
  - https://code.claude.com/docs/en/devcontainer.md (섹션 "Restrict network egress")

### (b) 이 상황에서의 권고
- 나 방식(Docker)이 가장 현실적인 격리다. sandbox 기능은 보조 장치로 같이 쓰되, 보안 경계로는 믿지 않는다.
- Docker 실행 예(non-root, 읽기 전용 루트, 프록시 경유, 필요한 env만 주입):
```bash
docker run --rm \
  --user 1000:1000 \
  --read-only --tmpfs /tmp --tmpfs /home/app/.claude \
  --cap-drop ALL \
  -v "$PWD/work:/work" -w /work \
  -e CLAUDE_CODE_OAUTH_TOKEN \
  -e CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
  -e DISABLE_AUTOUPDATER=1 \
  -e HTTPS_PROXY=http://egress-proxy:3128 \
  -e NO_PROXY=localhost,127.0.0.1 \
  my-agent-image \
  claude -p "..." --permission-mode dontAsk --allowedTools "Read,Edit,Bash(go test *)"
```
  (주의: `--read-only`와 tmpfs 경로는 Claude Code가 쓰는 설정 디렉터리 위치에 맞춰 조정해야 한다. 위 값은 (추측)이다. `CLAUDE_CONFIG_DIR`을 tmpfs로 두면 세션마다 로그인 상태가 사라진다. 토큰은 env로만 넘긴다.)
- 프록시 허용 목록: 섹션 4의 최소 목록을 쓰고, 방화벽 스크립트의 GitHub 대역과 npm은 Go 도구의 필요에 따라서만 추가한다.
- `--dangerously-skip-permissions`는 컨테이너 안에서만, non-root로, 호스트 비밀을 마운트하지 않고 쓴다.
- macOS에서 `docker` 명령을 샌드박스 안에서 호출하는 것은 문서상 비호환이다. 도구가 Docker를 실행해야 한다면 `excludedCommands`에 넣는다는 설명이 있다(sandboxing 문서).

### (c) 직접 검증 필요
- Docker 컨테이너 안에서 `claude -p`가 `~/.claude`를 쓸 수 있는지, 그리고 `--read-only`에서 어떤 경로가 막히는지.
- 방화벽 스크립트 목록이 구독 인증 + 텔레메트리 끔 조건에서 충분한지(섹션 4의 "직접 검증" 항목과 같다).
- `statsig.com`, `sentry.io`가 실제로 필요한지.

---

## 종합 권고 (현재 설계 기준)

1. 인증: 구독 방식이면 `claude setup-token`으로 1년짜리 토큰을 만들어 `CLAUDE_CODE_OAUTH_TOKEN`으로만 넘긴다. 셸에 ANTHROPIC_API_KEY가 있으면 `env -u ANTHROPIC_API_KEY`로 제거한다. `--bare`는 쓰지 않는다.
2. 실행 환경: macOS cron 대신 Docker(non-root)나 Actions schedule로 옮기는 것을 우선 검토한다. 키체인 의존 cron은 공식 이슈 여러 건과 겹친다.
3. 권한: `--permission-mode dontAsk` + `--allowedTools` 명시 + `--disallowedTools` + `--max-turns` + `--permission-prompts none`.
4. 네트워크: `api.anthropic.com`, `platform.claude.com`, `claude.ai`를 허용하고, 텔레메트리와 자동 업데이트를 끈다. 나머지는 실측 후 추가한다.
5. 약관: 개인 본인 구독, 수정 없는 바이너리, 본인 머신이면 문서상 예외 영역에 가깝다. 배포하거나 타인의 자격 증명을 다루면 API 키로 바꾼다.
6. 한도: 10분 주기는 구독 한도에 불리하다. `/usage`로 소진 속도를 먼저 측정한다.
7. 직접 검증 목록: 종료 코드 번호, 한도 도달 시 -p 출력, setup-token 폐기 방법, cron과 LaunchAgent 실제 동작, 방화벽 목록의 필요성.

---

## 참조 URL

- https://code.claude.com/docs/en/authentication.md
- https://code.claude.com/docs/en/headless.md
- https://code.claude.com/docs/en/permission-modes.md
- https://code.claude.com/docs/en/cli-reference.md
- https://code.claude.com/docs/en/network-config.md
- https://code.claude.com/docs/en/env-vars.md
- https://code.claude.com/docs/en/data-usage.md
- https://code.claude.com/docs/en/sandboxing.md
- https://code.claude.com/docs/en/devcontainer.md
- https://code.claude.com/docs/en/legal-and-compliance.md
- https://code.claude.com/docs/en/costs.md
- https://code.claude.com/docs/en/errors.md
- https://code.claude.com/docs/en/github-actions.md
- https://github.com/anthropics/claude-code-base-action (검색 결과로 확인)
- https://github.com/anthropics/claude-code/blob/main/.devcontainer/init-firewall.sh
- https://github.com/anthropics/claude-code/issues/9403
- https://github.com/anthropics/claude-code/issues/24343
- https://github.com/anthropics/claude-code/issues/38813
- https://github.com/anthropics/claude-code/issues/79685
- https://github.com/anthropics/claude-code/issues/80075

미확인 페이지(섹션 4, 5 일부 근거): permissions.md, settings-reference.md, interactive-mode.md(사용량 한도 대기), sandbox-environments.md. 본 보고서의 해당 문장은 다른 페이지의 교차 링크에만 근거하며 전문을 읽지 않았다.
