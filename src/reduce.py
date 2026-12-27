"""4단계 축소: CUR 2.0 표에서 핵심 25개 컬럼만 고른다.

입력: data/cur2.parquet
출력: data/core.parquet
실행: .venv\\Scripts\\python.exe src\\reduce.py
"""
import duckdb

from common import CORE_FILE, CUR2

# 마트와 검증에 꼭 필요한 16개
REQUIRED = [
    "identity_line_item_id",
    "line_item_usage_start_date",
    "bill_billing_period_start_date",
    "line_item_usage_account_id",
    "line_item_product_code",
    "line_item_usage_type",
    "product_region_code",
    "line_item_usage_amount",
    "pricing_unit",
    "line_item_line_item_type",
    "line_item_unblended_cost",
    "pricing_public_on_demand_cost",
    "reservation_effective_cost",
    "reservation_unused_amortized_upfront_fee_for_billing_period",
    "reservation_unused_recurring_fee",
    "resource_tags",
]
# 원인을 추적할 때 쓰는 9개
DETAIL = [
    "line_item_resource_id",
    "line_item_operation",
    "product_product_family",
    "product_instance_type",
    "reservation_reservation_a_r_n",
    "line_item_currency_code",
    "bill_payer_account_id",
    "bill_bill_type",
    "pricing_term",
]
COLUMNS = REQUIRED + DETAIL

if __name__ == "__main__":
    duckdb.sql(f"COPY (SELECT {', '.join(COLUMNS)} FROM {CUR2}) TO '{CORE_FILE}' (FORMAT parquet)")
    print(f"핵심 컬럼 {len(COLUMNS)}개 저장: {CORE_FILE.name}")
