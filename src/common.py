"""여러 단계가 함께 쓰는 파일 위치와 계산식."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAPPING = ROOT / "docs" / "cur_to_cur2_mapping.csv"
CUR2_FILE = ROOT / "data" / "cur2.parquet"
CORE_FILE = ROOT / "data" / "core.parquet"

# SQL의 FROM 뒤에 쓰는 표
# union_by_name: 컬럼을 위치가 아니라 이름으로 합치고, 없는 컬럼은 NULL로 둔다
RAW = f"read_parquet('{ROOT / 'data' / 'raw' / '*.parquet'}', union_by_name=true)"
CUR2 = f"read_parquet('{CUR2_FILE}')"
CORE = f"read_parquet('{CORE_FILE}')"

MONTH = "strftime(bill_billing_period_start_date, '%Y-%m')"
BILLED = "line_item_unblended_cost"

# 상각 기준: 약정(RI) 비용을 실제로 쓴 행에 나눠 붙인 금액
AMORTIZED = """
    CASE line_item_line_item_type
        WHEN 'DiscountedUsage' THEN reservation_effective_cost
        WHEN 'RIFee' THEN reservation_unused_amortized_upfront_fee_for_billing_period
                        + reservation_unused_recurring_fee
        ELSE line_item_unblended_cost
    END
"""
