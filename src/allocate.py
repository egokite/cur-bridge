"""5단계 배부: 부서 태그가 없는 비용을 그달의 부서별 인원(MM) 비율로 나눈다.

입력: data/core.parquet, config/org_map.csv, config/org_monthly.csv
결과: DuckDB 메모리 표 team (월, 부서, 서비스별 직접 비용과 배부액)
실행: .venv\\Scripts\\python.exe src\\allocate.py
"""
import duckdb

from common import AMORTIZED, BILLED, CORE, MONTH, ROOT

NONE = "미배부"
TOLERANCE = 0.01  # 월별 허용 오차(달러)


def query(sql):
    return duckdb.sql(sql).fetchall()


def load_org(map_file=ROOT / "config" / "org_map.csv",
             monthly_file=ROOT / "config" / "org_monthly.csv"):
    """매핑표 두 개를 읽고, 비용을 부풀리거나 빠뜨릴 문제가 있으면 멈춘다."""
    duckdb.sql(f"CREATE OR REPLACE TABLE org_map AS FROM read_csv('{map_file}', all_varchar=true)")
    duckdb.sql(f"""
        CREATE OR REPLACE TABLE org_monthly AS FROM read_csv('{monthly_file}', header=true, columns={{
            'month': 'VARCHAR', 'department': 'VARCHAR', 'mm': 'DOUBLE', 'budget_usd': 'DOUBLE'}})
    """)
    problems = {
        "org_map에 같은 부서가 두 번 있음":
            "SELECT department FROM org_map GROUP BY 1 HAVING count(*) > 1",
        "org_monthly에 같은 월·부서가 두 번 있음":
            "SELECT month, department FROM org_monthly GROUP BY 1, 2 HAVING count(*) > 1",
        "org_monthly의 부서가 org_map에 없음":
            "SELECT DISTINCT department FROM org_monthly ANTI JOIN org_map USING (department)",
        "비용은 있는데 org_monthly에 없는 월":
            f"SELECT DISTINCT {MONTH} FROM {CORE} WHERE {MONTH} NOT IN (SELECT month FROM org_monthly)",
    }
    for message, sql in problems.items():
        found = query(sql)
        if found:
            raise SystemExit(f"매핑표 오류: {message} {found}")


def build_team():
    """직접 비용을 부서별로 모으고, 미배부 비용을 MM 비율로 나눈다."""
    # 1. 청구 행에 부서를 붙인다. 태그가 없거나 매핑표에 없는 부서는 미배부로 남긴다
    duckdb.sql(f"""
        CREATE OR REPLACE TABLE tagged AS
        SELECT {MONTH} AS month,
               coalesce(org_map.department, '{NONE}') AS department,
               line_item_product_code AS service,
               {BILLED} AS billed,
               {AMORTIZED} AS amort
        FROM {CORE} AS core
        LEFT JOIN org_map ON core.resource_tags['user_department'] = org_map.department
    """)
    # 2. 월, 부서, 서비스별로 합친다
    duckdb.sql("""
        CREATE OR REPLACE TABLE direct AS
        SELECT month, department, service, sum(billed) AS billed, sum(amort) AS amort
        FROM tagged GROUP BY ALL
    """)
    # 3. 직접 비용, 나눠 받은 금액(+), 미배부에서 나간 금액(-)을 쌓아서 합친다
    duckdb.sql(f"""
        CREATE OR REPLACE TABLE team AS
        WITH share AS (
            SELECT month, department, mm / sum(mm) OVER (PARTITION BY month) AS ratio
            FROM org_monthly
        ),
        untagged AS (SELECT * FROM direct WHERE department = '{NONE}'),
        stacked AS (
            SELECT month, department, service,
                   billed AS billed_direct, 0 AS billed_alloc,
                   amort AS amort_direct, 0 AS amort_alloc
            FROM direct
            UNION ALL
            SELECT u.month, s.department, u.service, 0, u.billed * s.ratio, 0, u.amort * s.ratio
            FROM untagged AS u JOIN share AS s ON u.month = s.month
            UNION ALL
            SELECT month, department, service, 0, -billed, 0, -amort
            FROM untagged
        )
        SELECT month, department, service,
               sum(billed_direct) AS billed_direct, sum(billed_alloc) AS billed_alloc,
               sum(amort_direct) AS amort_direct, sum(amort_alloc) AS amort_alloc
        FROM stacked GROUP BY ALL
    """)


def check():
    """부서를 붙이고 나눈 뒤에도 행 수와 금액이 그대로인지 확인한다."""
    before = query(f"SELECT {MONTH}, count(*), sum({BILLED}), sum({AMORTIZED}) FROM {CORE} GROUP BY 1 ORDER BY 1")
    joined = query("SELECT month, count(*), sum(billed), sum(amort) FROM tagged GROUP BY 1 ORDER BY 1")
    after = query("""
        SELECT month, sum(billed_direct + billed_alloc), sum(amort_direct + amort_alloc),
               sum(billed_alloc), sum(amort_alloc)
        FROM team GROUP BY 1 ORDER BY 1
    """)
    left = query(f"""
        SELECT max(abs(billed_direct + billed_alloc)), max(abs(amort_direct + amort_alloc))
        FROM team WHERE department = '{NONE}'
    """)[0]

    def same(pairs):
        return all(abs(a - b) < TOLERANCE for a, b in pairs)

    results = {
        "부서를 붙인 뒤 행 수와 금액이 같다":
            len(before) == len(joined)
            and all(b[:2] == j[:2] and same(zip(b[2:], j[2:])) for b, j in zip(before, joined)),
        "나눈 뒤 월별 총액이 같다":
            len(before) == len(after) and all(same(zip(b[2:], a[1:3])) for b, a in zip(before, after)),
        "월별 배부액 합계가 0이다": same((x, 0) for a in after for x in a[3:]),
        "나눈 뒤 미배부가 0이다": same((x, 0) for x in left),
    }
    for name, ok in results.items():
        print(f"[{'통과' if ok else '실패'}] {name}")
    return all(results.values())


if __name__ == "__main__":
    load_org()
    build_team()
    if not check():
        raise SystemExit("배부 검증 실패")

    print("\n상각 기준 (USD) | 예산은 가상 값")
    rows = query("""
        WITH cost AS (
            SELECT month, department, sum(amort_direct) AS direct, sum(amort_alloc) AS alloc
            FROM team GROUP BY ALL
        )
        SELECT month, department, direct, alloc, direct + alloc, budget_usd
        FROM cost LEFT JOIN org_monthly USING (month, department)
        ORDER BY month, budget_usd DESC NULLS LAST
    """)
    for month, department, direct, alloc, total, budget in rows:
        print(f"{month} | {department} | 직접 {direct:,.2f} | 배부 {alloc:,.2f} | "
              f"합계 {total:,.2f} | 예산 {'-' if budget is None else f'{budget:,.0f}'}")
