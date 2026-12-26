"""2단계 탐색: 원본 CUR 3개월의 행 수, 컬럼 수, 금액을 기대값과 비교한다.

실행: .venv\\Scripts\\python.exe src\\explore.py
"""
from pathlib import Path

import duckdb

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
FILES = {
    "2018-10": RAW / "Oct2018-WorkshopCUR-00001.snappy.parquet",
    "2018-11": RAW / "Nov2018-WorkshopCUR-00001.snappy.parquet",
    "2018-12": RAW / "Dec2018-WorkshopCUR-00001.snappy.parquet",
}

# 월: (행 수, 컬럼 수, 청구 기준, 상각 기준, 상각된 RI 선결제 요금)
EXPECTED = {
    "2018-10": (119307, 124, 4064.4831, 4195.9571, 131.4740),
    "2018-11": (124340, 126, 3505.3270, 3632.5598, 127.2329),
    "2018-12": (91264, 120, 408.3760, 539.8500, 131.4740),
}

# 상각 기준: 약정(RI) 비용을 실제로 쓴 행에 나눠 붙인 금액
AMORTIZED = """
    CASE line_item_line_item_type
        WHEN 'DiscountedUsage' THEN reservation_effective_cost
        WHEN 'RIFee' THEN reservation_unused_amortized_upfront_fee_for_billing_period
                        + reservation_unused_recurring_fee
        ELSE line_item_unblended_cost
    END
"""


def get_columns(path):
    """파일의 컬럼 이름과 자료형을 {이름: 자료형}으로 돌려준다."""
    rows = duckdb.sql(f"DESCRIBE SELECT * FROM read_parquet('{path}')").fetchall()
    return {row[0]: row[1] for row in rows}


def get_totals(path):
    """행 수, 청구 기준, 상각 기준, 상각된 RI 선결제 요금을 돌려준다."""
    return duckdb.sql(f"""
        SELECT count(*),
               sum(line_item_unblended_cost),
               sum({AMORTIZED}),
               sum(reservation_amortized_upfront_fee_for_billing_period)
        FROM read_parquet('{path}')
    """).fetchall()[0]


columns = {month: get_columns(path) for month, path in FILES.items()}

print("[1] 기대값 비교")
for month, path in FILES.items():
    rows, billed, amortized, upfront = get_totals(path)
    actual = (rows, len(columns[month]), billed, amortized, upfront)
    same = all(abs(a - e) < 0.0001 for a, e in zip(actual, EXPECTED[month]))
    gap = amortized - billed - upfront  # 검증식: 0이어야 한다
    print(f"{month} | 행 {rows:,} | 컬럼 {actual[1]} | 청구 {billed:,.4f} | "
          f"상각 {amortized:,.4f} | 선결제 {upfront:,.4f} | "
          f"검증식 차이 {gap:.6f} | {'일치' if same else '다름'}")

print("\n[2] 달마다 다른 컬럼 (O: 있음, -: 없음)")
all_names = set().union(*columns.values())
common = set.intersection(*(set(c) for c in columns.values()))
print(f"합치면 {len(all_names)}개, 공통 {len(common)}개")
for name in sorted(all_names - common):
    marks = "  ".join("O" if name in columns[m] else "-" for m in FILES)
    print(f"  {marks}  {name}")

print("\n[3] 달마다 자료형이 다른 컬럼")
different = [n for n in sorted(common) if len({columns[m][n] for m in FILES}) > 1]
for name in different:
    print(f"  {name}: {[columns[m][name] for m in FILES]}")
print(f"  {len(different)}개")

print("\n[4] 파일별 청구 월")
for month, path in FILES.items():
    periods = duckdb.sql(f"""
        SELECT DISTINCT CAST(bill_billing_period_start_date AS VARCHAR)
        FROM read_parquet('{path}')
    """).fetchall()
    print(f"  {month} 파일: {[p[0] for p in periods]}")
