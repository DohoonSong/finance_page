# API 규약

기본 경로 `/api/v1`. 모든 요청은 로그인 세션 쿠키가 필요합니다. 성공 응답은 `{"data": ..., "request_id": "..."}`, 실패 응답은 `{"error":{"code":"...","message":"..."},"request_id":"..."}`입니다. 백업 다운로드만 전체 JSON 문서 형식입니다.

변경 요청은 `Content-Type: application/json`, `X-CSRFToken`(로그인 후 페이지 meta 태그), `X-Request-ID`(8~100자 영문/숫자/밑줄/하이픈)를 사용합니다. UUID를 권장합니다. 동일 작업 재시도에는 동일 ID와 본문을 유지합니다. 새 작업은 새 ID를 사용합니다.

```json
{
  "expected_version": 0,
  "name": "생활비 계좌",
  "type": "bank",
  "currency": "KRW",
  "institution": "은행",
  "active": true
}
```

`POST /accounts` 예시입니다. 생성은 `expected_version: 0`, 수정/삭제는 조회한 행의 정수 `version`이 필요합니다. 서버가 UUID, UTC 시각, 버전을 채웁니다. 알 수 없는 입력 필드는 422입니다.

| 경로 | 메서드 | 설명 |
|---|---|---|
| `/dashboard?month=YYYY-MM` | GET | 월말 자산, 예산, 투자, 마감 추이 |
| `/accounts`, `/accounts/{id}` | GET, POST / PATCH | 계좌 |
| `/asset-items`, `/asset-items/{id}` | GET, POST / PATCH, DELETE | 일반 자산 기준정보 |
| `/budgets?month=YYYY-MM`, `/budgets/{id}` | GET, POST / PATCH, DELETE | 월별 예산 |
| `/budget-summary?month=YYYY-MM` | GET | 5가지 흐름별 합계. 선택 파라미터 `category`로 예산 분류 필터 |
| `/budgets/{month}/copy` | POST | `source_month`, `expected_version: 0`. 비어 있는 월만 가능 |
| `/recurring-items`, `/recurring-items/{id}` | GET, POST / PATCH, DELETE | 반복 템플릿 |
| `/assets?date=YYYY-MM-DD` | GET | 통화별 자산·부채·순자산과 근거 |
| `/asset-snapshots`, `/asset-snapshots/{id}` | GET, POST / PATCH, DELETE | 자산 스냅샷 |
| `/liabilities`, `/liabilities/{id}` | GET, POST / PATCH, DELETE | KRW 대출 |
| `/liability-snapshots`, `/liability-snapshots/{id}` | GET, POST / PATCH, DELETE | 대출 잔액 |
| `/holdings?account_id=...`, `/holdings/{id}` | GET, POST / PATCH, DELETE | 보유종목 스냅샷 |
| `/portfolio-summary` | GET | 계좌별 최신 보유종목과 누적 투자 손익. 선택 파라미터 `account_id`, `investment_category` |
| `/dividends?year=YYYY`, `/dividends/{id}` | GET, POST / PATCH, DELETE | 배당 원장 |
| `/holdings/batch` | PATCH | 여러 보유종목 스냅샷의 취득 원가와 평가액을 일괄 수정 |
| `/dividends/batch` | PATCH | 토스증권 또는 ISA 한 계좌의 배당 금액을 일괄 수정 |
| `/dividends/batch` | POST | 공통 `payment_date`와 `items` 1~50건을 한 번에 등록 |
| `/dividend-summary?year=YYYY` | GET | 월·통화별 총배당/세금/순배당. 선택 파라미터 `account_id`, `investment_category` |
| `/realized-gains`, `/realized-gains/{id}` | GET, POST / PATCH, DELETE | 실현 손익 |
| `/closings`, `/closings/{month}` | GET | 전체 리비전 / 특정 월 상세 |
| `/closings/{month}/preview` | POST | `{}` 또는 `expected_version` 필드. 계산만 수행 |
| `/closings/{month}/finalize` | POST | 미리보기의 `revision`을 `expected_version`으로, `data_hash` 전달 |
| `/closings/{month}/reopen` | POST | 이전 클라이언트 호환용. 현재 `revision`으로 열린 리비전 생성 |
| `/net-worth/history` | GET | 월별 최신 리비전 중 closed만 반환 |
| `/settings` | GET, PATCH | 수정은 `display_name`, 조회 결과의 문자열 `version`을 `expected_version`으로 전달 |
| `/backup` | GET | 인증된 JSON 다운로드 |

상태: 400 잘못된 형식/CSRF, 401 미인증, 403 읽기 전용, 404 없음, 405 허용되지 않은 메서드, 409 충돌/마감/중복, 422 업무 검증 실패, 429 로그인 속도 제한, 503 Sheets/스키마/복구 오류.

상세 필드와 순서는 인계 문서 및 `finance/models.py`를 참고합니다. 계좌 유형은 `bank/cash/brokerage/retirement/other`, 일반 자산 분류는 `cash/deposit/property/other`, 흐름은 `income/expense/investment/transfer/debt_principal`입니다. 스냅샷 중복 키는 자산·날짜, 대출·날짜, 계좌·종목·날짜입니다.


보유종목, 배당, 실현 손익 응답에는 `investment_category`가 포함됩니다. 입력·수정 시 토스 계좌에만 아래 값을 지정할 수 있습니다.

`기타주식`, `미국배당주`, `워렌버핏`, `주간배당`, `테크빅`, `ETF`, `켄피셔`

빈 문자열은 미분류입니다. PATCH에서 필드를 생략하면 토스 계좌의 기존 분류가 유지됩니다. 요약 API에서 이 분류로 필터링할 때는 `account_id`도 함께 전달합니다. 분류 값은 기존 `settings` 탭에 기록 ID별로 저장되며 JSON 백업에 포함됩니다.


월별 예산은 기존 `category`를 1차 분류로 사용합니다. POST와 PATCH에는 선택 텍스트 필드 `category_2`, `category_3`을 전달할 수 있습니다. 3차 분류에는 2차 분류가 필요합니다. 월 복사는 하위 분류도 복사합니다.

보유종목의 `portfolio_group`은 포트폴리오 묶음입니다. 토스는 기존 투자 분류를 읽고, 다른 계좌는 이름을 직접 입력할 수 있습니다. `/portfolio-summary`의 `investment_category` 필터에는 묶음 이름을 전달할 수 있습니다. 배당 목록은 지급일 내림차순이며, `/dividend-summary`에는 선택 파라미터 `month=YYYY-MM`과 `symbol`을 함께 전달할 수 있습니다.

보유종목 금액 일괄 수정의 각 `items` 항목에는 `holding_id`, `expected_version`, `cost_basis`, `market_value`가 필요합니다. 유효하지 않거나 버전이 달라진 스냅샷이 하나라도 있으면 요청 전체가 거부됩니다.

배당 금액 일괄 수정의 각 `items` 항목에는 `dividend_id`, `expected_version`, `gross_amount`, `tax_amount`가 필요합니다. 선택 필드 `payment_date`로 지급일을 변경할 수 있습니다. 순배당은 총배당에서 세금을 빼서 계산합니다.

배당 일괄 등록의 각 `items` 항목에는 `account_id`, `gross_amount`, 선택 필드 `dividend_group`, `symbol`을 전달합니다. 종목 코드는 선택한 계좌의 보유종목에서 가져옵니다. 통화는 계좌에서 가져오며 세금은 0으로 저장합니다. 유효하지 않은 항목이 있으면 요청 전체가 거부됩니다.

`POST /budgets/<month>/save-template`은 선택 월의 항목을 반복 템플릿으로 복사합니다. `POST /budgets/<month>/load-template`은 해당 월에 활성화된 템플릿으로 비어 있는 월의 예산을 생성합니다. 두 경로의 본문은 `{}`입니다.

`PATCH /actual-transactions?month=YYYY-MM`의 본문은 `source_id`와 불리언 `selected`입니다. 선택한 달의 소비 거래에만 적용되며, 선택 상태는 기존 Google Sheets의 `settings` 탭에 저장합니다. 가져온 거래에는 체크를 기록하지 않습니다. 월별 조회 결과에는 거래별 `event_expense`가 포함됩니다.

`POST /closings/<month>/actual-preview`는 선택 월의 예산과 실제 수입·지출 집계를 미리 보여줍니다. `POST /closings/<month>/actual-finalize`에 미리보기의 `expected_version`, `data_hash`, 선택 `memo`를 전달하면 해당 시점의 비교 입력과 이벤트 지출 표시를 새 리비전으로 확정합니다. `PATCH /closings/<month>/memo`는 `expected_version`과 `memo`로 메모만 새 리비전에 저장합니다. `GET /closings/<month>`의 `snapshots`에서 리비전별 저장 내역을 조회합니다.

`GET /tax-settlement?year=YYYY`는 연간 예상 세액과 월별 급여·참고 항목을 반환합니다. `PATCH /tax-settlement/YYYY-MM`의 `changes`에는 `kind` (`payroll` 또는 `activity`), `row`, `version`, 원 단위 정수 또는 `null`인 `values`를 전달합니다. 해당 월에 정기급여나 참고 행이 없으면 `row: 0`으로 생성할 수 있습니다. 별도지급은 `kind: "payroll"`, `row: 0`, `payment_label`(1~100자)로 추가합니다. 동일한 요청 ID와 내용으로 재시도하면 별도지급 행을 중복 생성하지 않습니다. 기존 급여 행의 `values.exclude_from_settlement`에 1을 보내면 연말정산 계산에서 제외하고, 0을 보내면 다시 포함합니다. 조회 응답의 공제·세율 기준에서 `applied`는 이번 계산에 적용한 행을 나타냅니다.

`PATCH /tax-settlement/annual/YYYY`는 `field`, `version`, 원 단위 정수 또는 기본공제 인원인 `value`를 받아 연간 공제 근거액을 저장합니다. 필드 ID와 현재 값의 버전은 연말정산 조회 응답의 `annual_fields`에 포함됩니다.


`GET /maple-bosses`는 목요일 0시(한국 시간)에 시작하는 현재 주차, 보스와 난이도, 캐릭터별 완료 목록, 동일 보스·난이도별 서버 보상 횟수를 반환합니다. `PATCH /maple-bosses`에 `week`, `character`, 난이도 항목 `id`, 불리언 `cleared`를 전달합니다. 캐릭터당 12마리와 동일 보스·난이도당 서버 전체 6회 한도를 적용하며, 한 캐릭터에서 같은 보스의 난이도를 중복 체크할 수 없습니다. 기존 사용자 등록 목록의 API는 계속 지원합니다.

캐릭터의 `plan`은 주차가 바뀌어도 유지됩니다. `PATCH /maple-bosses/plan/<character>`는 `plan` 배열에 보스·난이도 ID를 최대 12개 받아 저장합니다. 완료 체크는 저장 목록의 보스에만 할 수 있고, 목록을 변경해도 이미 완료한 건의 주차 기록은 보존됩니다.

완료 체크 일괄 저장은 `PATCH /maple-bosses`에 `week`와 `changes` 배열을 전달합니다. 각 배열 요소는 `character`, 보스·난이도 `id`, 불리언 `cleared`를 받습니다. 최종 체크 상태로 한도를 검사한 후 모든 변경을 같은 시트 쓰기에 반영합니다.

완료 체크 일괄 요청에 `monthly_count`를 넣으면 해당 주에 잡은 월간 보스 수를 함께 저장합니다. 완료 체크 건수와 월간 보스 수의 합계가 주당 90마리를 넘거나, 체크리스트의 동일 보스·난이도가 6회를 넘으면 요청 전체가 반려됩니다.

메이플 보스 조회의 `crystal_prices`는 `settings` 탭의 `maple_boss/crystal_prices` 값에서 읽습니다. 해당 값은 `as_of`(확인일), `source_url`, 보스·난이도 ID별 1인 클리어 판매가인 `prices`를 담은 JSON입니다. 이번 주 완료 및 저장 목록의 합계를 계산할 때 이 기준표를 사용합니다.

메이플 보스 일괄 저장의 `guild`에는 변경할 캐릭터의 플래그 참여 여부를 담은 `flags` 객체와 지하 수로 스킬 포인트인 `sewer_points`를 선택적으로 전달합니다. 주차별로 저장하며, 새 주차의 기본 지하 수로 포인트는 19점입니다.

`guild.hunting_points`는 변경할 캐릭터 ID와 사냥으로 얻은 주간미션 포인트를 담은 객체입니다. 원본 점수는 그대로 저장하고, 보스 환산 점수와 더할 때 캐릭터별 합산을 10점으로 제한합니다.
