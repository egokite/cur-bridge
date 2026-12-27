"""변환 검증 1~4번: 원본 = CUR 2.0 표 = 25개 컬럼 표인지 확인한다.

하나라도 실패하면 오류로 끝나므로 다음 단계로 넘어가지 않는다.
실행: .venv\\Scripts\\python.exe src\\validate.py
"""
import csv

import duckdb

from common import AMORTIZED, BILLED, CORE, CUR2, MAPPING, MONTH, RAW
from reduce import COLUMNS

TOLERANCE = 0.01  # 월별 허용 오차(달러)


def by_month(table, expression):
    """월별 합계를 {월: 금액}으로 돌려준다."""
    sql = f"SELECT {MONTH}, sum({expression}) FROM {table} GROUP BY 1 ORDER BY 1"
    return dict(duckdb.sql(sql).fetchall())


def close(a, b):
    """두 월별 합계의 월이 같고, 금액 차이가 허용 오차 안인지 본다."""
    return a.keys() == b.keys() and all(abs(a[m] - b[m]) < TOLERANCE for m in a)


def show(totals):
    return ", ".join(f"{month} {value:,.4f}" for month, value in totals.items())


def check_rows(cur2, core):
    """1. 행 수가 같고 키가 중복되지 않는다."""
    counts = [duckdb.sql(f"SELECT count(*) FROM {t}").fetchall()[0][0] for t in (RAW, cur2, core)]
    keys = duckdb.sql(f"""
        SELECT count(DISTINCT (identity_line_item_id, line_item_usage_start_date)) FROM {core}
    """).fetchall()[0][0]
    duplicates = counts[2] - keys
    ok = len(set(counts)) == 1 and duplicates == 0
    return ok, f"원본 {counts[0]:,} / 2.0 {counts[1]:,} / 25개 {counts[2]:,}, 키 중복 {duplicates}건"


def check_billed(cur2, core):
    """2. 월별 청구 기준 비용이 같다."""
    raw, two, small = (by_month(t, BILLED) for t in (RAW, cur2, core))
    return close(raw, two) and close(raw, small), show(small)


def check_amortized(cur2, core):
    """3. 상각 - 청구 = 상각된 RI 선결제 요금. 25개 표의 상각 비용도 2.0 표와 같다."""
    gap = by_month(cur2, f"({AMORTIZED}) - {BILLED}")
    upfront = by_month(cur2, "reservation_amortized_upfront_fee_for_billing_period")
    small = by_month(core, AMORTIZED)
    return close(gap, upfront) and close(by_month(cur2, AMORTIZED), small), show(small)


def check_filled(cur2, core):
    """4. 컬럼마다 값이 있는 행 수가 같다(MAP으로 옮긴 값 포함)."""
    with open(MAPPING, encoding="utf-8-sig") as f:
        mapping = list(csv.DictReader(f))
    old = [f"count(NULLIF(CAST({r['old_column']} AS VARCHAR), ''))" for r in mapping]
    new = [
        f"count({r['new_column']})" if r["rule"] == "keep"
        else f"count({r['new_column']}['{r['map_key']}'])"
        for r in mapping
    ]
    before = duckdb.sql(f"SELECT {', '.join(old)} FROM {RAW}").fetchall()[0]
    after = duckdb.sql(f"SELECT {', '.join(new)} FROM {cur2}").fetchall()[0]
    wrong = [r["old_column"] for r, b, a in zip(mapping, before, after) if b != a]

    counts = ", ".join(f"count({c})" for c in COLUMNS)
    two, small = (duckdb.sql(f"SELECT {counts} FROM {t}").fetchall()[0] for t in (cur2, core))
    wrong += [c for c, b, a in zip(COLUMNS, two, small) if b != a]
    return not wrong, f"{len(mapping)}개 + {len(COLUMNS)}개 비교, 다른 컬럼 {wrong or '없음'}"


CHECKS = {
    "1. 행 수와 키 중복": check_rows,
    "2. 월별 청구 기준 비용": check_billed,
    "3. 월별 상각 기준 비용과 검증식": check_amortized,
    "4. 컬럼별 값이 있는 행 수": check_filled,
}


def get_results(cur2=CUR2, core=CORE):
    """검증을 모두 실행하고 {이름: (통과 여부, 설명)}으로 돌려준다."""
    return {name: check(cur2, core) for name, check in CHECKS.items()}


def run(cur2=CUR2, core=CORE):
    """검증 결과를 출력하고 전부 통과했는지 돌려준다."""
    results = get_results(cur2, core)
    for name, (ok, detail) in results.items():
        print(f"[{'통과' if ok else '실패'}] {name} | {detail}")
    return all(ok for ok, _ in results.values())


if __name__ == "__main__":
    if not run():
        raise SystemExit("검증 실패: 다음 단계로 넘어가지 않습니다.")
    print("변환 검증 4개 모두 통과")
