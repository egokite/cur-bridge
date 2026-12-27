"""8단계 분석: 12월 청구 기준 비용이 왜 줄었는지 숫자를 뽑는다.

결과를 해석한 글은 docs/december_analysis.md에 있다.
실행: .venv\\Scripts\\python.exe src\\analyze_december.py
"""
from allocate import query
from common import AMORTIZED, BILLED, CORE, CUR2, MONTH

NOV, DEC = f"{MONTH} = '2018-11'", f"{MONTH} = '2018-12'"
START = "line_item_usage_start_date"


def show(title, sql):
    print(f"\n[{title}]")
    for row in query(sql):
        print("  " + " | ".join(f"{v:,.2f}" if isinstance(v, float) else str(v) for v in row))


show("1. 데이터가 끊기지 않았나: 월, 첫 시각, 마지막 시각, 자료가 있는 날 수", f"""
    SELECT {MONTH}, min({START}), max({START}), count(DISTINCT CAST({START} AS DATE))
    FROM {CORE} GROUP BY 1 ORDER BY 1""")

show("2. 서비스별: 11월, 12월, 차이, 전체 감소액 중 비중(%)", f"""
    WITH s AS (
        SELECT line_item_product_code AS service,
               coalesce(sum({BILLED}) FILTER ({NOV}), 0) AS nov, coalesce(sum({BILLED}) FILTER ({DEC}), 0) AS dec
        FROM {CORE} GROUP BY 1)
    SELECT service, nov, dec, dec - nov, 100 * (dec - nov) / sum(dec - nov) OVER ()
    FROM s ORDER BY 4 LIMIT 4""")

show("3. 12월 전에 멈춘 사용: 서비스, 리소스, 사용 유형, 마지막 사용 시각, 그때까지의 비용", f"""
    SELECT line_item_product_code, regexp_replace(line_item_resource_id, '^arn:.*:[0-9]+:', ''),
           line_item_usage_type, max({START}), sum({BILLED})
    FROM {CORE} WHERE line_item_line_item_type = 'Usage' AND line_item_resource_id IS NOT NULL
    GROUP BY 1, 2, 3 HAVING max({START}) < '2018-12-01' AND sum({BILLED}) > 40 ORDER BY 5 DESC""")

show("4. Glue 개발용 환경: 이름, 첫 시각, 마지막 시각, 켜진 시간, 기간 전체 시간, DPU-시간, 비용, 부서 태그", f"""
    SELECT regexp_extract(line_item_resource_id, '[^/]+$'), min({START}), max({START}),
           count(DISTINCT {START}), date_diff('hour', min({START}), max({START})) + 1,
           sum(line_item_usage_amount), sum({BILLED}), max(resource_tags['user_department'])
    FROM {CORE} WHERE line_item_usage_type LIKE '%DEVED%' GROUP BY 1 ORDER BY 7 DESC""")

show("5. Glue 개발용 환경 비용: 평일 9~18시(UTC), 그 밖의 시간", f"""
    SELECT sum({BILLED}) FILTER (work), sum({BILLED}) FILTER (NOT work)
    FROM (SELECT *, isodow({START}) <= 5 AND hour({START}) BETWEEN 9 AND 17 AS work FROM {CORE})
    WHERE line_item_usage_type LIKE '%DEVED%'""")

show("6. 12월에 남은 비용: 서비스, 사용 유형, 줄 종류, 청구, 상각", f"""
    SELECT line_item_product_code, line_item_usage_type, line_item_line_item_type, sum({BILLED}), sum({AMORTIZED})
    FROM {CORE} WHERE {DEC} GROUP BY 1, 2, 3 ORDER BY 4 DESC LIMIT 6""")

show("7. 12월에도 켜져 있던 t2.large: 서버, 켜진 시간, 비용, 부서 태그, 이름 태그", f"""
    SELECT line_item_resource_id, count(DISTINCT {START}), sum({BILLED}),
           max(resource_tags['user_department']), max(resource_tags['user_name'])
    FROM {CORE} WHERE {DEC} AND line_item_usage_type = 'BoxUsage:t2.large' GROUP BY 1 ORDER BY 3 DESC""")

show("8. 사용 기록이 없는 약정: 사용 유형, 시작, 끝, 사용 줄 수, 세 달 상각 비용", f"""
    SELECT max(line_item_usage_type), max(reservation_start_time), max(reservation_end_time),
           count(*) FILTER (line_item_line_item_type = 'DiscountedUsage'), sum({AMORTIZED})
    FROM {CUR2} WHERE reservation_reservation_a_r_n IS NOT NULL
    GROUP BY reservation_reservation_a_r_n
    HAVING count(*) FILTER (line_item_line_item_type = 'DiscountedUsage') = 0""")

show("9. 미배부 비용 중 Glue의 비중(%), 상각 기준", f"""
    SELECT 100 * sum({AMORTIZED}) FILTER (line_item_product_code = 'AWSGlue') / sum({AMORTIZED})
    FROM {CORE} WHERE resource_tags['user_department'] IS NULL""")
