---
title: 외부 API 제약 조사
sources: [raw/2026-12-10-조사-외부-API-제약.md]
updated: 2026-12-10
---
2026-12-10에 Discord 웹훅, Slack incoming webhook, Jira Cloud REST API v3, GitHub REST API, Linear GraphQL API의 길이 한도, 요청 한도, 오류 응답을 조사했다. Go 표준 라이브러리 `net/http`로 직접 부르는 개인용 도구를 전제로 했다. 공개 문서를 읽기만 했고 어느 서비스에도 쓰기 요청을 보내지 않았다. Jira는 공개 OpenAPI 파일에서 해당 경로만 뽑아 확인했다. 원본은 제공자 문서에서 본 것을 [공식], 제3자 글에서만 본 것을 [비공식], 문서에서 찾지 못한 것을 [미확인]으로 표시했고 이 페이지도 그 표시를 따른다. 한도 수치는 모두 조사일 기준이다.

## 확인된 것

### 공통 구현 규칙 (원본의 권고)

원본은 다섯 서비스에 같은 규칙을 권했다.

- `http.Client`에 `Timeout`을 준다(예: 30초). 기본값은 무제한이다.
- 재시도는 429와 502, 503, 504만, 한 번만 한다. 400, 401, 403, 404, 422는 재시도하지 않고 본문을 오류에 싣는다.
- 대기 시간은 `Retry-After` 헤더, 서비스별 본문과 헤더, 서비스별 기본값 순으로 정하고 상한(권장 60초)을 둔다. 상한을 넘으면 기다리지 않고 「N초 뒤 재시도 가능」 오류로 끝낸다.
- `Retry-After`는 날짜 형식도 허용되고 Discord 본문의 `retry_after`는 소수다.
- 429는 서버가 처리하지 않았다는 뜻이라 재시도해도 되지만, 타임아웃이나 연결 끊김 뒤의 POST는 중복을 만들 수 있어 자동 재시도하지 않는다.
- 요청은 서비스마다 직렬로 보내고 쓰기 사이에 최소 1초를 둔다(GitHub, Slack 문서의 권고와 같음).
- 응답 본문은 크기를 제한해 읽고 닫는다. 오류 로그에 토큰과 웹훅 URL이 찍히지 않게 한다. 비밀값은 환경변수로만 받는다.

### Discord 웹훅

- `content`는 「up to 2000 characters」 [공식]. 글자 단위는 공식 문서에 없고, 제3자 도구는 UTF-16 코드 유닛(이모지 하나가 2)이라고 한다 [비공식].
- `embeds`는 메시지당 10개. embed 필드 한도는 title 256, description 4096, fields 25개, field name 256, field value 1024, footer text 2048, author name 256이다. 한 메시지의 embed 글자 합은 6000 이하이고 넘으면 400이다 [공식].
- `wait`의 기본은 `false`이고 이때 저장에 실패해도 오류를 돌려주지 않는다. `wait=false`면 204, `wait=true`면 200과 메시지 JSON이다 [공식].
- `allowed_mentions`를 생략하면 웹훅은 사용자 멘션만 파싱한다. `{"parse": []}`면 모든 멘션을 억제한다 [공식].
- 공식 문서는 웹훅별 속도 제한 수치를 적지 않고 헤더를 읽으라고 한다. 버킷은 웹훅 단위로 나뉜다 [공식].
- 응답 헤더 `X-RateLimit-Reset`은 epoch 초, `X-RateLimit-Reset-After`는 초(소수 가능)다. 429 본문의 `retry_after`는 초 단위 float다 [공식].
- 401, 403, 429 응답이 10분에 10,000건을 넘으면 IP가 일시 차단된다 [공식].
- 웹훅이 404를 돌려주면 다시 쓰지 말라고 문서가 적는다 [공식].

### Slack incoming webhook

- 성공은 HTTP 200에 평문 `ok`이고 JSON이 아니다. 메시지 `ts`를 돌려주지 않고 보낸 메시지를 지울 수 없다 [공식].
- 실패는 400, 403, 404 등과 평문 오류 문자열(`invalid_payload`, `no_text`, `channel_not_found`, `channel_is_archived`, `too_many_attachments`(100개 초과), `no_service` 등)이다. 오류 문자열별 상태 코드는 문서가 짝짓지 않는다 [미확인].
- `text`는 4,000자 이하 권장이고 더 길면 약 4,000자씩 나뉠 수 있으며 40,000자 초과분은 잘린다. 이 수치는 `chat.postMessage` 문서에 있고 웹훅 문서에는 길이 언급이 없다 [공식].
- 채널당 초당 1건. 짧은 버스트는 허용하지만 저장과 표시를 보장하지 않는다. 429에는 `Retry-After`(초)가 붙고, 계속 넘기면 앱이 영구히 꺼질 수 있다 [공식].
- 이스케이프는 `&`, `<`, `>` 세 글자만 한다. 웹훅 URL은 비밀값이고 Slack이 공개된 URL을 찾아 폐기한다 [공식].
- legacy 웹훅은 폐기 날짜 없이 Slack 앱으로 옮기라는 권고만 있다 [공식]. 2025~2026에 incoming webhook을 겨냥한 변경 공지는 찾지 못했다.

### Jira Cloud REST API v3

- 인증: 2024-12-15 뒤에 만든 API 토큰은 기본 1년 만료이고 만들 때 1일~1년 사이로 고른다. 그 전에 만든 토큰은 2026-03-14 ~ 2026-05-12 사이에 만료되어 조사일 기준 모두 죽었다 [공식].
- 범위를 고른(scoped) 토큰은 기준 URL이 `https://api.atlassian.com/ex/jira/{cloudId}/...`로 다르다. 토큰 길이는 가변이다. 로그인 실패가 쌓이면 CAPTCHA가 걸려 REST 인증이 막힌다 [공식].
- 옛 검색 `/rest/api/3/search`는 OpenAPI에 deprecated, 「Currently being removed」로 표시돼 있다 [공식]. 커뮤니티 글로는 지금 `410 Gone`이다 [비공식].
- 새 검색 `/rest/api/3/search/jql`은 `fields`를 지정하지 않으면 `id`만 돌려준다. 조건 없는 JQL은 거부되고 `order by` 필드는 7개까지다. `startAt`과 `total`이 없고 `nextPageToken`으로 넘기며 토큰은 7일 뒤 만료된다. `maxResults` 기본 50, `id`와 `key`만 요청하면 최대 5000이다 [공식].
- 방금 쓴 변경이 검색에 바로 안 보일 수 있다 [공식].
- v3의 `description`과 댓글 본문은 ADF(JSON)다 [공식].
- 전환 조회에 권한이 없으면 오류 없이 빈 목록이 온다. 전환 실행 성공은 204, 실패는 400, 404, 409, 413, 422다. 전환 ID는 워크플로와 현재 상태마다 다르다 [공식].
- 댓글 성공은 201, 413은 이슈당 댓글 한도 초과다. 레이블을 `update.labels`로 바꾸면 204이고 `fields.labels`는 전체 교체다 [공식].
- 속도 제한: 시간당 점수제(2026-03-02 시행)는 앱 대상이고 API 토큰 트래픽은 대상이 아니다. 버스트 한도는 API 토큰에도 적용되어 기본 GET, POST 초당 100, PUT, DELETE 초당 50이다. 이슈 하나에 쓰기는 2초 20회, 30초 100회다 [공식].
- 429에는 `Retry-After`(정수 초)와 `X-RateLimit-Reset`(ISO 8601 시각)이 붙고 503에도 `Retry-After`가 붙을 수 있다. 문서는 지수 백오프와 지터, 최대 4회, 대기 상한 30초, 멱등 요청만 재시도하기를 권한다 [공식].
- 무료 플랜: 사용자 10명, 저장 2GB, 사이트 1개. 쓰지 않는 무료 사이트는 비활성화될 수 있다 [공식]. 무료 플랜의 REST API 제한은 문서에 없다 [미확인].

### GitHub REST API

- fine-grained 개인 토큰의 최소 조합은 Issues read/write, Pull requests read/write, Metadata read다 [공식]. 브랜치 push에 필요한 Contents write는 문서로 확인하지 않았다.
- check-runs는 fine-grained 개인 토큰으로 부를 수 없고 지원 토큰은 GitHub App 토큰뿐이다. 커밋 상태(Commit statuses read)와 워크플로 실행(Actions read)은 된다 [공식].
- 조직이 승인을 요구하면 승인 전까지 공개 자원 읽기만 된다. 기본 만료는 30일이다 [공식].
- 1차 한도: 인증된 사용자 시간당 5,000(개인 토큰끼리 공유), `GITHUB_TOKEN`은 저장소당 시간당 1,000, 미인증 60 [공식].
- 2차 한도: 동시 요청 100, REST 분당 900점(GET 1점, 쓰기 5점), 60초당 CPU 90초, 내용 생성 분당 80건과 시간당 500건 [공식].
- 넘으면 403이나 429가 온다. `retry-after`가 있으면 그 초만큼, `x-ratelimit-remaining`이 0이면 `x-ratelimit-reset`(epoch 초)까지, 둘 다 없으면 최소 1분 기다린다 [공식].
- `Authorization` 헤더로 인증한 조건부 요청이 304를 받으면 1차 한도에 세지 않는다 [공식].
- 원본의 추정: 10분마다 저장소 3개를 폴링하고 PR 5개를 상세 조회하면 시간당 약 66건으로 한도 5,000의 약 1.3%다.
- PR 만들기 성공은 201, 같은 head의 PR이 이미 있으면 422다. 비공개 저장소의 draft PR은 Team과 Enterprise Cloud에서만 된다 [공식].
- PR 목록 응답에는 `merged` 불리언이 없고 `merged_at`만 있다. `mergeable`이 null이면 계산 중이다 [공식].
- `GITHUB_TOKEN`으로 일으킨 이벤트는 새 워크플로 실행을 만들지 않고, `GITHUB_TOKEN`으로 만든 PR의 `pull_request` 워크플로는 승인 대기가 된다. 개인 토큰이나 GitHub App 설치 토큰으로 만들면 승인 없이 돈다 [공식].

### Linear GraphQL API

- 개인 API 키는 `Authorization: <API_KEY>`로 보내고 `Bearer`를 붙이지 않는다. `Bearer`는 OAuth 토큰에만 붙인다 [공식].
- HTTP 200이어도 `errors` 배열이 있을 수 있다 [공식].
- 페이지는 `first`/`after` 방식이고 기본 50건이다 [공식].
- 요청 한도는 API 키 시간당 2,500(사용자 단위로 키끼리 공유), OAuth 5,000, 미인증 600이다. 복잡도 한도는 API 키 시간당 3,000,000점, 쿼리 하나 최대 10,000점이다 [공식].
- 제한되면 HTTP 429, `errors[].extensions.code == "RATELIMITED"`, `Retry-After`(초)가 온다. `X-RateLimit-Requests-Reset`은 epoch 밀리초다. 문서는 폴링을 강하게 말리고 웹훅을 권한다 [공식].

## 어긋나는 것

- Discord 웹훅 속도 제한: 공식 문서는 수치를 주지 않고, 비공식 글은 「웹훅당 2초 5건」(실패한 요청도 셈)과 「채널당 분당 30건」을 말한다. 원본은 헤더를 따르기로 했다.
- Discord 필수 본문: 같은 공식 문서의 표와 주석이 `components` 포함 여부에서 다르다.
- Slack 40,000자: 웹훅 문서에는 없고 `chat.postMessage` 문서에만 있다.
- Jira 옛 검색 엔드포인트 제거 날짜: 커뮤니티 글마다 2025-05-01을 「제거일」로도 「폐기일, 동작은 유지」로도 적는다. 공식 OpenAPI는 날짜 없이 「Currently being removed」다.
- Jira 무료 플랜 자동화 한도: 공식 플랜 문서는 월 150단계, 커뮤니티 글은 월 100회 실행이다.
- Slack classic app 폐기 날짜: 출처마다 2026-03, 2026-05-25, 2026-11-16, 「일시 중지」로 다르다. 웹훅과는 무관하다.
- GitHub 권한 표에는 check-runs가 없고 엔드포인트 문서는 fine-grained 개인 토큰을 지원 목록에서 뺀다. 둘은 서로 맞지만 「Checks read를 주면 된다」는 흔한 설명과 다르다.

## 확인하지 않은 것

- Discord: 2000자의 글자 단위. 웹훅별, 채널별 속도 제한 수치. 2000자를 넘었을 때 400 본문의 모양.
- Slack: 오류 문자열별 HTTP 상태 코드. 40,000자 제한이 웹훅에도 적용되는지와 글자 단위. legacy 웹훅의 폐기 일정. Slack 변경 기록 전체는 훑지 못해 2025~2026 웹훅 변경은 「없다」가 아니라 「찾지 못했다」다.
- Jira: CHANGE-2046 공식 변경 기록 본문과 정확한 제거 날짜(페이지가 스크립트로 그려져 읽히지 않음). scoped 토큰에 필요한 최소 scope 이름. API 토큰 트래픽에 걸리는 버스트 한도의 헤더 모양. ADF `date`, `status`, `hardBreak` 노드의 attrs. 무료 플랜 비활성화 기준 일수(다른 글은 120일이라 함)와 자동화 한도의 엇갈림.
- GitHub: Actions 밖에서 개인 토큰으로 만든 PR의 워크플로 트리거를 명시한 문장. fine-grained 토큰으로 check-runs를 불렀을 때의 실제 응답 코드. PR에 레이블과 댓글을 달 때 Pull requests write만으로 되는지. 내용 생성 2차 한도에서 `retry-after`가 늘 오는지. Metadata read가 자동 선택된다는 문장.
- Linear: `workflowStates`를 팀으로 거르는 필터 문법. `first`의 최댓값. 문법 오류와 인증 실패 때의 HTTP 상태 코드.

## 규범 후보

- 외부 API 재시도는 429와 502, 503, 504에만 한 번 하고, 타임아웃 뒤의 POST는 자동 재시도하지 않는다.
- 서비스가 준 `Retry-After`를 대기 시간으로 쓰고 상한을 넘으면 기다리지 않고 오류로 끝낸다.
- 토큰과 웹훅 URL은 환경변수로만 받고 오류 로그에 찍지 않는다.
- 남이 쓴 글을 웹훅 메시지에 넣을 때는 멘션을 억제한다(Discord `allowed_mentions`, Slack 세 글자 이스케이프).
