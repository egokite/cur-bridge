"""6단계 마트: 요약표 4개를 만들어 MySQL에 저장하고 검증한다.

지우기, 넣기, 검증을 한 트랜잭션으로 묶는다. 검증에 실패하면 전부 취소된다.
실행: .venv\\Scripts\\python.exe src\\marts.py
"""
import duckdb
from dotenv import dotenv_values
from sqlalchemy import URL, create_engine, text

from allocate import NONE, build_team, load_org, query
from common import AMORTIZED, BILLED, CORE, MONTH, ROOT

TOLERANCE = 0.01  # 월별 허용 오차(달러)
MONEY = "DECIMAL(28,12)"

# 표마다: 기본 키 컬럼과 길이, 숫자 컬럼
TABLES = {
    "mart_finance": (
        {"month": 7, "entity": 50, "project": 50},
        ["billed_direct", "billed_total", "amort_direct", "amort_total", "budget_usd", "budget_diff"],
    ),
    "mart_tech": (
        {"month": 7, "account_id": 12, "region": 30, "service": 50, "usage_type": 100, "unit": 50},
        ["usage_amount", "billed", "amort"],
    ),
    "mart_management": (
        {"month": 7},
        ["billed", "amort", "billed_change", "billed_change_pct", "amort_change", "amort_change_pct",
         "billed_untagged_pct", "amort_untagged_pct", "ri_on_demand", "ri_cost", "ri_savings"],
    ),
    "mart_team": (
        {"month": 7, "department": 50, "service": 50},
        ["billed_direct", "billed_alloc", "amort_direct", "amort_alloc"],
    ),
    "org_monthly": ({"month": 7, "department": 50}, ["mm", "budget_usd"]),
}

SELECTS = {
    # 부서 예산은 법인·프로젝트로 먼저 합친 뒤 한 번만 붙인다
    "mart_finance": f"""
        WITH cost AS (
            SELECT month, coalesce(entity, '{NONE}') AS entity, coalesce(project, '{NONE}') AS project,
                   sum(billed_direct) AS billed_direct, sum(billed_direct + billed_alloc) AS billed_total,
                   sum(amort_direct) AS amort_direct, sum(amort_direct + amort_alloc) AS amort_total
            FROM team LEFT JOIN org_map USING (department) GROUP BY ALL
        ),
        budget AS (
            SELECT month, entity, project, sum(budget_usd) AS budget_usd
            FROM org_monthly JOIN org_map USING (department) GROUP BY ALL
        )
        SELECT *, amort_total - budget_usd AS budget_diff
        FROM cost LEFT JOIN budget USING (month, entity, project)
    """,
    "mart_tech": f"""
        SELECT {MONTH} AS month, line_item_usage_account_id AS account_id,
               product_region_code AS region, line_item_product_code AS service,
               line_item_usage_type AS usage_type, coalesce(pricing_unit, '(없음)') AS unit,
               sum(line_item_usage_amount) AS usage_amount, sum({BILLED}) AS billed, sum({AMORTIZED}) AS amort
        FROM {CORE} GROUP BY ALL
    """,
    # 전월이 없는 첫 달은 lag가 NULL이라 전월 대비도 빈 값이 된다
    "mart_management": f"""
        WITH total AS (
            SELECT month, sum(billed_direct) AS billed, sum(amort_direct) AS amort,
                   100 * sum(billed_direct) FILTER (department = '{NONE}') / sum(billed_direct) AS billed_untagged_pct,
                   100 * sum(amort_direct) FILTER (department = '{NONE}') / sum(amort_direct) AS amort_untagged_pct
            FROM team GROUP BY month
        ),
        ri AS (
            SELECT {MONTH} AS month,
                   sum(pricing_public_on_demand_cost) FILTER (line_item_line_item_type = 'DiscountedUsage') AS ri_on_demand,
                   sum({AMORTIZED}) FILTER (line_item_line_item_type IN ('DiscountedUsage', 'RIFee')) AS ri_cost
            FROM {CORE} GROUP BY 1
        )
        SELECT *, ri_on_demand - ri_cost AS ri_savings,
               billed - lag(billed) OVER (ORDER BY month) AS billed_change,
               100 * (billed / lag(billed) OVER (ORDER BY month) - 1) AS billed_change_pct,
               amort - lag(amort) OVER (ORDER BY month) AS amort_change,
               100 * (amort / lag(amort) OVER (ORDER BY month) - 1) AS amort_change_pct
        FROM total JOIN ri USING (month)
    """,
    "mart_team": "SELECT * FROM team",
    "org_monthly": "SELECT * FROM org_monthly",
}


def connect():
    """.env의 접속 정보로 DB를 만들고(없을 때만) 연결한다."""
    env = dotenv_values(ROOT / ".env", encoding="utf-8-sig")
    url = URL.create("mysql+pymysql", env["MYSQL_USER"], env["MYSQL_PASSWORD"],
                     env["MYSQL_HOST"], int(env["MYSQL_PORT"]), query={"charset": "utf8mb4"})
    database = env["MYSQL_DATABASE"]
    with create_engine(url).begin() as conn:
        conn.execute(text(f"CREATE DATABASE IF NOT EXISTS `{database}` CHARACTER SET utf8mb4"))
    return create_engine(url.set(database=database))


def create_tables(engine):
    """표가 없으면 만든다. utf8mb4_bin은 대소문자가 다르면 다른 값으로 본다."""
    with engine.begin() as conn:
        for table, (keys, numbers) in TABLES.items():
            columns = [f"{k} VARCHAR({size}) NOT NULL" for k, size in keys.items()]
            columns += [f"{n} {MONEY}" for n in numbers]
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS {table} ({', '.join(columns)}, PRIMARY KEY ({', '.join(keys)}))
                CHARACTER SET utf8mb4 COLLATE utf8mb4_bin
            """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS org_map (
                department VARCHAR(50) NOT NULL PRIMARY KEY, project VARCHAR(50) NOT NULL, entity VARCHAR(50) NOT NULL
            ) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin
        """))


def insert(conn, table, relation):
    """DuckDB 결과를 MySQL 표에 넣는다."""
    names = relation.columns
    sql = text(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join(':' + n for n in names)})")
    conn.execute(sql, [dict(zip(names, row)) for row in relation.fetchall()])


def save(conn):
    """이번 데이터에 있는 월만 지우고 다시 넣는다."""
    months = [row[0] for row in query("SELECT DISTINCT month FROM team")]
    for table, (keys, numbers) in TABLES.items():
        columns = list(keys) + [f"CAST({n} AS {MONEY}) AS {n}" for n in numbers]
        relation = duckdb.sql(f"SELECT {', '.join(columns)} FROM ({SELECTS[table]})")
        for month in months:
            conn.execute(text(f"DELETE FROM {table} WHERE month = :month"), {"month": month})
        insert(conn, table, relation)
    conn.execute(text("DELETE FROM org_map"))
    insert(conn, "org_map", duckdb.sql("SELECT department, project, entity FROM org_map"))


def get_results(conn):
    """마트 검증 5~8번. MySQL에 넣은 값을 다시 읽어 25개 컬럼 표와 비교한다."""
    core = query(f"SELECT {MONTH}, count(*), sum({BILLED}), sum({AMORTIZED}) FROM {CORE} GROUP BY 1 ORDER BY 1")
    tagged = query("SELECT month, count(*), sum(billed), sum(amort) FROM tagged GROUP BY 1 ORDER BY 1")
    months = [row[0] for row in core]

    def totals(table, *expressions):
        sums = ", ".join(f"SUM({e})" for e in expressions)
        rows = conn.execute(text(f"SELECT month, {sums} FROM {table} GROUP BY month")).fetchall()
        found = {row[0]: [float(v) for v in row[1:]] for row in rows}
        return [found.get(m) for m in months]

    def same(actual, expected):
        return all(a is not None and all(abs(x - y) < TOLERANCE for x, y in zip(a, e, strict=True))
                   for a, e in zip(actual, expected, strict=True))

    cost = [row[2:] for row in core]
    zero = [(0, 0)] * len(months)
    budget = [query(f"SELECT sum(budget_usd) FROM org_monthly WHERE month = '{m}'")[0] for m in months]
    return {
        "5. 매핑표를 붙인 뒤 행 수와 금액":
            [r[:2] for r in core] == [r[:2] for r in tagged] and same([r[2:] for r in tagged], cost),
        "6. 총액: mart_finance 직접": same(totals("mart_finance", "billed_direct", "amort_direct"), cost),
        "6. 총액: mart_finance 배부 후": same(totals("mart_finance", "billed_total", "amort_total"), cost),
        "6. 총액: mart_tech": same(totals("mart_tech", "billed", "amort"), cost),
        "6. 총액: mart_management": same(totals("mart_management", "billed", "amort"), cost),
        "6. 총액: mart_team 직접": same(totals("mart_team", "billed_direct", "amort_direct"), cost),
        "6. 총액: mart_team 배부 후":
            same(totals("mart_team", "billed_direct + billed_alloc", "amort_direct + amort_alloc"), cost),
        "7. 월별 배부액 합계 0": same(totals("mart_team", "billed_alloc", "amort_alloc"), zero),
        "7. 배부 후 미배부 0": same(totals(
            "mart_team",
            f"CASE WHEN department = '{NONE}' THEN ABS(billed_direct + billed_alloc) ELSE 0 END",
            f"CASE WHEN department = '{NONE}' THEN ABS(amort_direct + amort_alloc) ELSE 0 END"), zero),
        "8. 월별 예산 합계": same(totals("mart_finance", "budget_usd"), budget),
    }


def check(conn):
    """마트 검증 결과를 출력하고 전부 통과했는지 돌려준다."""
    results = get_results(conn)
    for name, ok in results.items():
        print(f"[{'통과' if ok else '실패'}] {name}")
    return all(results.values())


def load_marts(engine):
    """저장과 검증을 한 트랜잭션으로 처리한다. 오류가 나면 begin()이 전부 취소한다."""
    with engine.begin() as conn:
        save(conn)
        if not check(conn):
            raise SystemExit("마트 검증 실패: MySQL 변경을 모두 취소했습니다.")


if __name__ == "__main__":
    load_org()  # 매핑표 키 중복도 여기서 검사한다(검증 5번)
    build_team()
    engine = connect()
    create_tables(engine)
    load_marts(engine)
    with engine.connect() as conn:
        for table in [*TABLES, "org_map"]:
            print(f"{table}: {conn.execute(text(f'SELECT COUNT(*) FROM {table}')).scalar():,}행")
