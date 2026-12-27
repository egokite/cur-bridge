# cur-bridge: AWS 비용 데이터 표준화와 관리회계 리포트

달마다 컬럼이 달라지는 AWS 예전 CUR(비용·사용량 보고서) 3개월치 334,911행을 CUR 2.0 형식으로 통일하고, 금액이 맞는지 검증한 뒤, 부서별 관리회계 엑셀까지 만드는 개인 프로젝트입니다.

## 찾아낸 것

- **12월 비용이 88% 줄어든 이유:** 11월 20일과 24일에 Glue 개발용 환경, 데이터베이스, 일부 서버의 사용이 멈췄습니다. 이 세 서비스가 감소액의 99.8%를 설명합니다.
- **줄일 수 있었던 비용:** Glue 개발용 환경 비용 4,394달러 중 약 73%가 평일 낮 9시간(UTC 9~18시) 밖에서 나왔습니다.
- **쓰지 않는 약정:** `c4.large` 예약 약정은 세 달 동안 사용 기록이 없는데 132.53달러(상각 기준)가 나갔습니다.
- **주인 없는 비용:** 부서 태그가 없는 비용이 84.0%(상각 기준)이고, 그중 62.5%가 Glue입니다.

자세한 내용: [12월 비용 분석](docs/december_analysis.md)

## 결과물

월별 엑셀 파일에 요약, 법인·프로젝트별, 팀별 배부, 서비스별, RI 약정, 검증 결과 시트가 있습니다. 합계는 수식이라 계산 과정을 따라갈 수 있습니다.

**요약 (2018-11)**

![요약 시트](docs/images/summary.png)

**팀별 배부 (2018-10)**

![팀별 배부 시트](docs/images/team.png)

**RI 약정 (2018-10):** 마지막 줄이 한 번도 쓰지 않은 약정입니다.

![RI 약정 시트](docs/images/ri.png)

## 흐름

```
예전 CUR 3개월 → CUR 2.0 형식 → 핵심 25개 컬럼 → 마트 4개 → 엑셀
 (120~126개 컬럼)   (71개 컬럼)                     (MySQL)
 └──────────── DuckDB로 처리 ────────────┘
```

| 단계 | 코드 | 하는 일 |
|---|---|---|
| 탐색 | `src/explore.py` | 월별 행 수, 금액, 달라진 컬럼 확인 |
| 변환 | `src/convert.py` | [매핑표](docs/cur_to_cur2_mapping.csv)대로 CUR 2.0 형식으로 통일 |
| 축소 | `src/reduce.py` | 25개 컬럼 선택 |
| 변환 검증 | `src/validate.py` | 원본 = 2.0 = 25개 표인지 확인 |
| 배부 | `src/allocate.py` | 부서 태그가 없는 비용을 인원 비율로 나눔 |
| 마트 | `src/marts.py` | 요약표 4개를 MySQL에 저장하고 검증 |
| 엑셀 | `src/report.py` | 월별 보고서 생성 |
| 분석 | `src/analyze_december.py` | 12월 비용 급감 분석 숫자 |

## 두 가지 비용 기준

| 월 | 청구 기준 (USD) | 상각 기준 (USD) |
|---|---:|---:|
| 2018-10 | 4,064.48 | 4,195.96 |
| 2018-11 | 3,505.33 | 3,632.56 |
| 2018-12 | 408.38 | 539.85 |

- **청구 기준:** 그달에 청구된 금액
- **상각 기준:** 미리 약정한 비용(RI)을 실제로 쓴 달과 자원에 나눠 붙인 금액. 부서별 원가는 이 기준으로 봅니다.

## 숫자를 믿을 수 있게 한 방법

- 단계마다 행 수, 월별 금액, 컬럼별로 값이 있는 행 수를 원본과 비교합니다. 전체의 59%가 0원인 행이라 금액만으로는 누락을 찾을 수 없습니다.
- 마트는 지우기, 넣기, 검증을 한 트랜잭션으로 묶었습니다. 검증에 실패하면 이전 자료가 그대로 남습니다.
- 하나라도 실패하면 엑셀을 만들지 않습니다.
- `src/test_failures.py`로 행 삭제와 매핑표 중복을 일부러 만들어, 검증이 실제로 잡아내는지 확인합니다.

설계를 이렇게 정한 이유는 [docs/decisions.md](docs/decisions.md)에 있습니다.

## 실행 방법

Windows PowerShell, Python 3.11, MySQL 8.4가 필요합니다.

**1. 설치**
```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**2. 데이터 받기** (AWS가 실습용으로 공개한 CUR, 이 저장소에는 넣지 않았습니다)
```powershell
New-Item -ItemType Directory -Force data\raw, output
$base = "https://raw.githubusercontent.com/awslabs/aws-well-architected-labs/main/static/Cost/200_4_Cost_and_Usage_Analysis/Code"
foreach ($m in "Oct", "Nov", "Dec") {
  $f = "${m}2018-WorkshopCUR-00001.snappy.parquet"
  Invoke-WebRequest "$base/$f" -OutFile "data\raw\$f" -UseBasicParsing
}
```

**3. 접속 정보:** 프로젝트 폴더에 `.env` 파일을 만듭니다. DB는 없으면 자동으로 만들어집니다.
```
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=비밀번호
MYSQL_DATABASE=cur_bridge
```

**4. 순서대로 실행**
```powershell
.venv\Scripts\python.exe src\convert.py
.venv\Scripts\python.exe src\reduce.py
.venv\Scripts\python.exe src\validate.py
.venv\Scripts\python.exe src\marts.py
.venv\Scripts\python.exe src\report.py
```

엑셀은 `output` 폴더에 생깁니다. 다시 실행하면 같은 이름의 엑셀은 새로 만들어집니다.

## 한계

- **부서별 인원, 예산, 프로젝트, 법인은 가상 값입니다.** 공개 데이터에 없어 직접 정했습니다. 미배부 비용이 대부분이라 부서별 결과는 인원 가정에 크게 좌우됩니다. 실제 값으로 바꾸려면 `config` 폴더의 표를 고치면 됩니다.
- **결과는 CUR 2.0 형식에 맞춘 표이며, AWS가 내보낸 2.0 파일은 아닙니다.** 계정 이름처럼 예전 CUR에 없는 값은 만들지 않았습니다.
- **Savings Plans, 세금, 크레딧, 환불이 없는 데이터입니다.** 실제 CUR에 적용하려면 이 항목의 상각 규칙을 추가해야 합니다.
- **청구 데이터만으로는 자원을 실제로 사용했는지 알 수 없습니다.** 절감 추정액은 사용률을 확인하기 전의 값입니다.

## 다음 계획

- FOCUS(여러 클라우드의 비용 형식을 통일하는 표준) 지원

대시보드와 챗봇은 별도 프로젝트에서 다루므로 이 저장소에는 넣지 않았습니다.

## 데이터 출처

[AWS Well-Architected Labs](https://github.com/awslabs/aws-well-architected-labs) (200_4_Cost_and_Usage_Analysis)
