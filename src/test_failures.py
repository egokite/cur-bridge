"""고장 테스트: 일부러 망가뜨린 사본을 검증이 잡아내는지 확인한다.

원본 파일과 MySQL은 건드리지 않는다.
실행: .venv\\Scripts\\python.exe src\\test_failures.py
"""
import tempfile
from pathlib import Path

import duckdb

import validate
from allocate import load_org
from common import CORE, CUR2, ROOT


def delete_one_row(condition):
    """조건에 맞는 행 하나를 뺀 사본으로 변환 검증을 돌린다. 실패가 나와야 정상이다."""
    duckdb.sql(f"CREATE OR REPLACE TABLE broken AS SELECT row_number() OVER () AS n, * FROM {CORE}")
    duckdb.sql(f"DELETE FROM broken WHERE n = (SELECT min(n) FROM broken WHERE {condition})")
    return not validate.run(CUR2, "broken")


def duplicate_department():
    """같은 부서를 두 번 넣은 매핑표로 읽는다. 멈춰야 정상이다."""
    lines = (ROOT / "config" / "org_map.csv").read_text(encoding="utf-8-sig").splitlines()
    with tempfile.TemporaryDirectory() as folder:
        broken = Path(folder) / "org_map.csv"
        broken.write_text("\n".join(lines + [lines[1]]) + "\n", encoding="utf-8")
        try:
            load_org(map_file=broken)
        except SystemExit as error:
            print(error)
            return True
    return False


print("(a) 비용이 있는 행 하나 삭제")
a = delete_one_row("line_item_unblended_cost > 1")
print("\n(b) 비용이 0인 행 하나 삭제")
b = delete_one_row("line_item_unblended_cost = 0")
print("\n(c) 매핑표에 같은 부서 두 번")
c = duplicate_department()

print(f"\n잡아냄: (a) {a}, (b) {b}, (c) {c}")
if not (a and b and c):
    raise SystemExit("검증이 잡아내지 못한 고장이 있습니다.")
