# CUR 2.0 표준화와 관리회계 리포트

달마다 컬럼이 달라지는 AWS 예전 CUR(비용·사용량 보고서)을 CUR 2.0 형식으로 통일하고, 금액이 맞는지 검증한 뒤, 재무·기술·경영·팀용 표와 관리회계 엑셀을 만드는 프로젝트.

흐름: 예전 CUR 3개월 → CUR 2.0 형식 → 핵심 25개 컬럼 → 마트 4개(MySQL) → 엑셀

## 작업 방식
- 한국어로 답한다.
- 한 번에 한 단계만 한다. 끝나면 무엇을 왜 했는지 짧게 설명하고, 확인할 숫자를 보여준 뒤 내 확인을 기다린다.
- 짧고 읽기 쉬운 코드를 쓰고, 설계 결정은 `docs/decisions.md`에 이유와 함께 적는다.
- 아래 숫자는 기대값이다. 다르면 맞추려고 고치지 말고 차이를 먼저 알린다.

## 환경
- Windows, PowerShell, Python 3.11, MySQL 8.4(서비스 이름 `MySQL84`)
- 패키지: `duckdb`, `pandas`, `openpyxl`, `sqlalchemy`, `pymysql`, `python-dotenv`
- 가상환경은 `.venv`. 활성화가 막히면 `.venv\Scripts\python.exe`를 직접 쓴다.
- DB 비밀번호는 내가 `.env`에 직접 넣는다. 채팅에 묻거나 코드에 적지 않는다. `.env`, `.venv/`, `data/`, `output/`은 `.gitignore`에 넣는다.
- 원본 33만 행은 DuckDB(설치가 필요 없는 분석용 DB)로 처리하고, MySQL에는 요약한 마트와 매핑표만 넣는다.

## 데이터
AWS가 실습용으로 공개한 예전 CUR 3개월치. Parquet 파일 3개를 `data\raw`에 받는다. `Oct`를 `Nov`, `Dec`로 바꾸면 나머지 파일이다.
https://raw.githubusercontent.com/awslabs/aws-well-architected-labs/main/static/Cost/200_4_Cost_and_Usage_Analysis/Code/Oct2018-WorkshopCUR-00001.snappy.parquet

| 기대값 | 2018-10 | 2018-11 | 2018-12 | 합계 |
|---|---|---|---|---|
| 행 수 | 119,307 | 124,340 | 91,264 | 334,911 |
| 컬럼 수 | 124 | 126 | 120 | 합치면 126, 공통 119 |
| 청구 기준 비용(USD) | 4,064.4831 | 3,505.3270 | 408.3760 | 7,978.1861 |
| 상각 기준 비용(USD) | 4,195.9571 | 3,632.5598 | 539.8500 | 8,368.3669 |
| 상각된 RI 선결제 요금(USD) | 131.4740 | 127.2329 | 131.4740 | 390.1807 |

데이터 파일은 내 저장소에 올리지 않고 출처와 받는 방법만 README에 적는다.

### 두 가지 비용 기준
- **청구 기준:** `line_item_unblended_cost` 합계. 그달에 청구된 금액
- **상각 기준:** 약정(RI) 비용을 실제로 쓴 곳에 나눠 붙인 금액. 팀별 원가는 이 기준으로 본다.
  - `DiscountedUsage` 행: `reservation_effective_cost`
  - `RIFee` 행: `reservation_unused_amortized_upfront_fee_for_billing_period + reservation_unused_recurring_fee`(안 쓰고 버린 약정)
  - 나머지 행: `line_item_unblended_cost`
- 검증식: **상각 기준 − 청구 기준 = `reservation_amortized_upfront_fee_for_billing_period` 합계.** 세 달 모두 성립한다.

### 데이터의 함정
1. **달마다 컬럼이 다르다.** 위치가 아니라 이름으로 합치고(`union_by_name=true`), 없는 컬럼은 NULL로 둔다.
2. **빈 문자열과 NULL이 섞여 있다.** 둘 다 "값 없음"으로 통일한다.
3. **부서 태그가 없는 비용이 약 90.5%다**(7,978달러 중 7,221달러, 청구 기준). 상각 기준으로는 약 84.0%이므로 미배부율에는 항상 기준을 함께 적는다. 버리지 말고 `미배부`로 남긴다.
4. **태그 값이 섞여 있다.** `BaseLoad`와 `Base Load`는 통일한다. `Base`는 다른 값으로 둔다(확인함, `decisions.md` 10번).
5. **12월 비용이 11월보다 88% 줄었다.** 10~11월에 가장 컸던 Glue(두 달 약 4,395달러)와 RDS가 거의 사라진 영향이다. 변환 오류로 오해하지 않는다.
6. **RI 요금(`RIFee`)은 월초 한 행에 몰린다.** 이 프로젝트는 월 단위로만 집계하고 일별 추이는 만들지 않는다. 월은 `bill_billing_period_start_date` 기준이다.
7. **RI 절감액은 `DiscountedUsage`의 온디맨드 환산액에서 RI 상각 비용 전체(미사용분 포함)를 뺀다.** 전체 온디맨드 합계로 계산하면 정가가 비어 있는 서비스 때문에 틀린다. 기대값은 10월 56.77, 11월 61.62, 12월 52.43달러다.
8. **`line_item_legal_entity`는 AWS 쪽 판매 법인이다.** 우리 회사의 법인별 집계에 쓰지 않는다.
9. **`identity_line_item_id`만으로는 행이 구분되지 않는다**(334,911행에 고유값 3,548개). `identity_line_item_id + line_item_usage_start_date` 조합을 키로 쓴다. 이 조합은 전부 고유하다.
10. **계정 번호에 0으로 시작하는 값이 있다**(`011254002932`). 모든 단계에서 문자로 다룬다. 숫자로 읽으면 앞의 0이 사라진다. 엑셀 셀도 텍스트로 쓴다.
11. **같은 사용 유형에 단위가 두 가지인 경우가 있다.** 사용량은 `pricing_unit`이 같은 것끼리만 더한다.
12. **이 데이터에 없는 것:** Savings Plans, 세금, 크레딧, 환불. 실제 CUR에는 있으므로 README의 한계에 적는다.

## 1차 변환: 예전 CUR → CUR 2.0
전체 규칙은 `docs/cur_to_cur2_mapping.csv`(126개 컬럼)에 있다.

| 예전 CUR | CUR 2.0 형식 | 개수 |
|---|---|---|
| 청구, 사용, 가격, 예약 컬럼과 2.0에 고정 컬럼으로 남은 상품 컬럼 | 이름 그대로 | 68 |
| 나머지 `product_*` | `product` MAP(키-값 묶음) | 48 |
| `resource_tags_*` | `resource_tags` MAP. 키는 `user_department`처럼 접두어 유지 | 10 |

- 값이 있는 키만 MAP에 넣는다.
- `product_region`은 `product_region_code`에도 넣는다. 값의 모양을 보고 정한 가정이므로 `decisions.md`에 적는다.
- 2.0에만 있는 계정 이름 등은 억지로 만들지 않고 비워 둔다. 그래서 결과는 "CUR 2.0 형식에 맞춘 표"이지 AWS가 내보낸 진짜 2.0 파일은 아니다.
- DuckDB 2.x에서는 람다를 `lambda x: ...`로 쓰고, 결과는 `fetchall()`로 읽는다.

## 2차 축소: 핵심 25개 컬럼
`line_item_unblended_cost` 등 금액이 축소 전후로 같아야 한다.

- **식별·청구(4):** identity_line_item_id, bill_billing_period_start_date, bill_payer_account_id, bill_bill_type
- **사용(10):** line_item_usage_account_id, line_item_usage_start_date, line_item_line_item_type, line_item_product_code, line_item_usage_type, line_item_operation, line_item_resource_id, line_item_usage_amount, line_item_unblended_cost, line_item_currency_code
- **가격(3):** pricing_term, pricing_unit, pricing_public_on_demand_cost
- **상품(3):** product_product_family, product_instance_type, product_region_code
- **예약(4):** reservation_reservation_a_r_n, reservation_effective_cost, reservation_unused_amortized_upfront_fee_for_billing_period, reservation_unused_recurring_fee
- **태그(1):** resource_tags

## 매핑표(직접 만드는 가상 값)
원본 청구 데이터는 고치지 않고, 아래 두 표를 옆에 붙이기만 한다.

- `config/org_map.csv`: 부서, 프로젝트, 법인. **부서당 딱 한 행**
- `config/org_monthly.csv`: 월, 부서, MM(투입 인원), 예산. **월과 부서 조합당 딱 한 행**

부서는 CentralIT, Sales, Analytics, Marketing, Finance. 이름과 숫자는 모두 가상으로 만들고 README에 밝힌다. 실제 회사 이름은 쓰지 않는다.

꼬이지 않게 지킬 것:
- 붙이기 전에 두 표의 키가 중복되지 않는지 검사한다. 중복이 있으면 비용이 두 배로 늘어나므로 멈춘다.
- `LEFT JOIN`으로 붙인다. 표에 없는 부서도 버리지 않고 `미배부`로 남긴다.
- MM과 예산은 비용을 부서·월로 먼저 합친 뒤에 붙인다. 청구 행마다 붙여서 더하면 예산이 여러 번 더해진다.
- 붙이기 전후의 행 수와 금액이 같은지 확인한다.

## 마트 4개(MySQL)
| 테이블 | 보는 사람과 질문 | 한 행의 기준(기본 키) |
|---|---|---|
| `mart_finance` | 재무: 이번 달 얼마를, 어느 법인·프로젝트가 썼나? 예산 대비는? | 월, 법인, 프로젝트 |
| `mart_tech` | 기술: 어떤 사용 유형이 비싼가? | 월, 계정, 리전, 서비스, 사용 유형, 단위 |
| `mart_management` | 경영: 전월 대비 변화, 미배부율, RI 절감액은? | 월 |
| `mart_team` | 팀: 우리 팀 비용은 직접·배부 합쳐 얼마인가? | 월, 부서, 서비스 |

- 모든 마트에 청구 기준과 상각 기준을 둘 다 넣는다. 부서가 없으면 법인·프로젝트도 `미배부`로 둔다.
- 금액은 `DECIMAL(28,12)`로 저장한다. 반올림은 엑셀에서 보여줄 때만 한다.
- 다시 실행해도 중복되지 않게 월 단위로 지우고 다시 넣는다. 지우기와 넣기는 **한 트랜잭션**(전부 성공하거나 전부 취소되는 묶음)으로 처리한다.
- 10월은 전월 자료가 없으므로 전월 대비를 0이 아니라 빈 값으로 둔다.

### 배부 규칙
`미배부` 비용을 그달의 부서별 MM 비율로 서비스마다 나눈다. 청구 기준과 상각 기준에 같은 비율을 쓴다.

`mart_team`의 금액 컬럼: `billed_direct`, `billed_alloc`, `amort_direct`, `amort_alloc`. 배부 후 비용은 `direct + alloc`이다.

- **부서 목록은 비용이 아니라 `org_monthly`에서 가져온다.** Marketing은 12월 비용이 없지만 MM과 예산은 있다. 비용에 나온 부서에만 나누면 12월 배부액 일부와 예산이 사라진다.
- **`미배부` 행의 alloc에는 나눠 준 금액을 마이너스로 넣는다.** 그래야 `미배부` 행이 0이 되고 같은 비용이 두 번 더해지지 않는다. 즉 월별 `alloc` 합계는 항상 0이다.
- 직접 비용이 없던 부서·서비스 조합도 새 행으로 만든다.
- 미배부가 대부분이라 결과가 MM 가정에 크게 좌우된다는 점을 엑셀과 README에 적는다.

### 예산 비교
`mart_finance`에 직접 비용, 배부 후 비용, 예산을 각각 둔다. 예산 대비는 **상각 기준의 배부 후 비용**으로 계산한다. `미배부`에는 예산을 넣지 않는다. 부서 예산은 프로젝트·법인으로 합쳐서 한 번만 붙인다.

## 엑셀
`output/관리회계_YYYY-MM.xlsx`. 시트: 요약, 법인·프로젝트별, 팀별 배부, 서비스별, RI 약정, 검증 결과. 합계는 엑셀 수식으로 넣어 누구나 따라 계산할 수 있게 한다. `openpyxl`은 수식을 계산하지 않으므로, 검증은 수식 칸을 읽지 말고 엑셀에 쓴 상세 값을 다시 읽어 더한 뒤 마트와 비교한다.

## 검증(매 실행마다 자동)
**변환 검증(4단계)**
1. 행 수와 키 중복: 원본 = 2.0 = 25개 컬럼 표, 키 중복 0건
2. 월별 청구 기준 비용: 원본 = 2.0 = 25개 컬럼 표
3. 상각 검증식 성립. 선결제 요금 컬럼은 25개에 없으므로 **2.0 표에서** 읽는다.
4. 컬럼마다 값이 있는 행 수: 원본 = MAP으로 옮긴 뒤

**마트 검증(6단계)**

5. 매핑표: 키 중복 없음, 붙이기 전후 행 수와 금액 일치
6. 월별 청구·상각 비용: 25개 컬럼 표 = 마트 4개. `mart_team`은 `direct` 합계와 `direct + alloc` 합계가 모두 같아야 한다.
7. 월별 `alloc` 합계 0, 배부 후 `미배부` 0
8. 월별 예산 합계: `org_monthly` = `mart_finance`

금액 허용 오차는 월별 0.01달러. 하나라도 실패하면 엑셀을 만들지 않고 멈춘다.

**검증이 정말 잡아내는지 테스트:** (a) 비용이 있는 행 하나 삭제 (b) 비용이 0인 행 하나 삭제. 전체의 절반가량이 0원이라 금액이 아니라 행 수로만 잡힌다 (c) 매핑표에 같은 부서를 두 번 넣기. 셋 다 실패로 나와야 한다.

## 단계
- [x] 1. 준비: 폴더, Git, 가상환경, 데이터 3개 받기
- [x] 2. 탐색: 월별 행 수·컬럼 수·금액을 기대값과 비교, 달라진 컬럼 찾기
- [x] 3. 변환: 매핑표를 읽어 CUR 2.0 형식으로 통일
- [x] 4. 축소와 검증: 25개 컬럼, 상각 비용, 변환 검증 1~4번
- [x] 5. 매핑표와 배부 규칙
- [x] 6. 마트 4개를 MySQL에 저장, 마트 검증 5~8번과 고장 테스트
- [x] 7. 엑셀 자동 생성
- [x] 8. 마무리: README, 화면 캡처, 12월 비용 급감 분석 한 쪽

단계가 끝나면 체크하고 커밋한다. GitHub에 올리는 것은 내가 요청할 때만 한다.

## 이번에 하지 않는 것
대시보드, MCP·AI 질의(별도 프로젝트에서 다룸), FOCUS 통합. FOCUS는 README에 다음 계획으로만 적는다.
