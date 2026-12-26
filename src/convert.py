"""3단계 변환: 예전 CUR 3개월을 매핑표대로 CUR 2.0 형식으로 통일한다.

입력: data/raw/*.parquet, docs/cur_to_cur2_mapping.csv
출력: data/cur2.parquet
실행: .venv\\Scripts\\python.exe src\\convert.py
"""
import csv
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
MAPPING = ROOT / "docs" / "cur_to_cur2_mapping.csv"
OUTPUT = ROOT / "data" / "cur2.parquet"
# union_by_name: 컬럼을 위치가 아니라 이름으로 합치고, 없는 컬럼은 NULL로 둔다
SOURCE = f"read_parquet('{ROOT / 'data' / 'raw' / '*.parquet'}', union_by_name=true)"


def clean(column, dtype):
    """문자 컬럼의 빈 문자열을 NULL로 바꾼다. 숫자와 날짜는 그대로 둔다."""
    return f"NULLIF({column}, '')" if dtype == "VARCHAR" else column


def build_map(rows, types):
    """여러 컬럼을 MAP 하나로 묶는 SQL을 만든다. 값이 있는 키만 넣는다."""
    pairs = ", ".join(
        f"{{'k': '{r['map_key']}', 'v': {clean(r['old_column'], types[r['old_column']])}}}"
        for r in rows
    )
    return f"map_from_entries(list_filter([{pairs}], lambda x: x.v IS NOT NULL))"


# 1. 원본 컬럼과 매핑표를 읽는다
types = {r[0]: r[1] for r in duckdb.sql(f"DESCRIBE SELECT * FROM {SOURCE}").fetchall()}
with open(MAPPING, encoding="utf-8-sig") as f:
    mapping = list(csv.DictReader(f))

# 2. 매핑표에 없는 컬럼이 있으면 멈춘다
unknown = set(types) - {r["old_column"] for r in mapping}
if unknown:
    raise SystemExit(f"매핑표에 없는 컬럼이 있습니다: {sorted(unknown)}")
mapping = [r for r in mapping if r["old_column"] in types]

# 3. 매핑표대로 SELECT 문을 만든다
select = [
    f"{clean(r['old_column'], types[r['old_column']])} AS {r['new_column']}"
    for r in mapping if r["rule"] == "keep"
]
select.append("NULLIF(product_region, '') AS product_region_code")  # 가정: decisions.md 참고
for name in ("product", "resource_tags"):
    rows = [r for r in mapping if r["rule"] == "map" and r["new_column"] == name]
    select.append(f"{build_map(rows, types)} AS {name}")

# 4. 변환해서 저장한다
duckdb.sql(f"COPY (SELECT {', '.join(select)} FROM {SOURCE}) TO '{OUTPUT}' (FORMAT parquet)")

# 5. 변환 전후의 행 수와 청구 기준 비용을 보여준다
TOTALS = """
    SELECT strftime(bill_billing_period_start_date, '%Y-%m') AS month,
           count(*), sum(line_item_unblended_cost)
    FROM {} GROUP BY month ORDER BY month
"""
before = duckdb.sql(TOTALS.format(SOURCE)).fetchall()
after = duckdb.sql(TOTALS.format(f"read_parquet('{OUTPUT}')")).fetchall()
print(f"컬럼: {len(types)}개 -> {len(select)}개")
for (month, rows1, cost1), (_, rows2, cost2) in zip(before, after, strict=True):
    same = rows1 == rows2 and abs(cost1 - cost2) < 0.01
    print(f"{month} | 행 {rows1:,} -> {rows2:,} | 청구 {cost1:,.4f} -> {cost2:,.4f} | "
          f"{'일치' if same else '다름'}")
