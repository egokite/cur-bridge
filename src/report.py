"""7단계 엑셀: MySQL 마트를 읽어 월별 관리회계 보고서를 만든다.

검증 1~8번을 먼저 돌리고, 엑셀에 쓴 값도 다시 읽어 마트와 비교한다.
하나라도 실패하면 보고서를 만들지 않는다.
출력: output/관리회계_YYYY-MM.xlsx
실행: .venv\\Scripts\\python.exe src\\report.py
"""
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as letter
from sqlalchemy import text

import marts
import validate
from allocate import NONE, build_team, load_org, query
from common import AMORTIZED, CORE, MONTH, ROOT

TOLERANCE = 0.01
MONEY, PERCENT, NUMBER = "#,##0.00;[Red]-#,##0.00", "0.0%", "#,##0.00"
OVER = "[Red]+#,##0.00;-#,##0.00;0.00"  # 예산 대비: 초과(+)일 때만 빨간색
FIRST = 5  # 모든 표는 4행이 제목줄, 5행부터 자료
HEAD_FILL, TOTAL_FILL = PatternFill("solid", fgColor="1F3864"), PatternFill("solid", fgColor="E7ECF4")


# ---- 엑셀에 쓰는 도구 ----
def title(ws, name, note):
    ws["A1"], ws["A2"] = name, note
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"].font = Font(color="666666")
    ws.sheet_view.showGridLines = False


def put_table(ws, col, headers, rows, formats):
    """제목줄과 자료를 쓰고 마지막 행 번호를 돌려준다."""
    for i, name in enumerate(headers):
        cell = ws.cell(FIRST - 1, col + i, name)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), HEAD_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r, row in enumerate(rows, start=FIRST):
        for i, value in enumerate(row):
            ws.cell(r, col + i, value).number_format = formats[i]
    return FIRST + len(rows) - 1


def put_total(ws, last, width, sum_columns, extra=None):
    """표 아래에 합계 수식을 넣고 합계 행 번호를 돌려준다."""
    row = last + 1
    ws.cell(row, 1, "합계")
    for c in sum_columns:
        ws[f"{c}{row}"] = f"=ROUND(SUM({c}{FIRST}:{c}{last}),6)"  # 계산 오차가 -0.00으로 보이지 않게
    for c, formula in (extra or {}).items():
        ws[f"{c}{row}"] = formula.format(r=row)
    for i in range(1, width + 1):
        cell = ws.cell(row, i)
        cell.font, cell.fill = Font(bold=True), TOTAL_FILL
        cell.number_format = ws.cell(last, i).number_format
    return row


def set_widths(ws, widths):
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[letter(i)].width = width


# ---- 시트별 내용 ----
def finance_sheet(ws, read):
    title(ws, "법인·프로젝트별 비용", "단위 USD. 법인, 프로젝트, 예산은 가상 값. 예산 대비 = 상각 기준 배부 후 비용 - 예산(+면 초과)")
    rows = read("""SELECT entity, project, billed_direct, billed_total, amort_direct, amort_total, budget_usd
                   FROM mart_finance WHERE month = :m ORDER BY budget_usd IS NULL, entity, project""")
    rows = [r + ((f"=F{n}-G{n}", f"=F{n}/G{n}") if r[6] is not None else (None, None))
            for n, r in enumerate(rows, start=FIRST)]
    last = put_table(ws, 1, ["법인", "프로젝트", "청구 기준\n직접", "청구 기준\n배부 후", "상각 기준\n직접",
                             "상각 기준\n배부 후", "예산", "예산 대비", "예산 사용률"],
                     rows, ["@", "@"] + [MONEY] * 5 + [OVER, PERCENT])
    set_widths(ws, [14, 18, 14, 14, 14, 14, 14, 14, 12])
    return put_total(ws, last, 9, "CDEFGH", {"I": "=F{r}/G{r}"})


def team_sheet(ws, read):
    title(ws, "팀별 배부", "단위 USD. 미배부 비용을 인원(MM) 비율로 나눔. 인원과 예산은 가상 값이며, 결과가 인원 가정에 크게 좌우됨")
    detail = read("""SELECT department, service, billed_direct, billed_alloc, amort_direct, amort_alloc
                     FROM mart_team WHERE month = :m ORDER BY department, amort_direct + amort_alloc DESC""")
    end = FIRST + len(detail) - 1
    org = read("SELECT department, mm, budget_usd FROM org_monthly WHERE month = :m ORDER BY mm DESC")

    def pick(column, n):  # 오른쪽 상세 표에서 이 부서의 금액만 더하는 수식
        return f"=SUMIFS(${column}${FIRST}:${column}${end},$M${FIRST}:$M${end},$A{n})"

    rows = []
    mm_end = FIRST + len(org) - 1
    for n, (department, mm, budget) in enumerate(org + [(NONE, None, None)], start=FIRST):
        known = mm is not None
        rows.append((department, mm, f"=B{n}/SUM(B${FIRST}:B${mm_end})" if known else None,
                     pick("Q", n), pick("R", n), f"=ROUND(D{n}+E{n},6)", budget, f"=F{n}-G{n}" if known else None,
                     pick("O", n), pick("P", n), f"=ROUND(I{n}+J{n},6)"))
    last = put_table(ws, 1, ["부서", "인원(MM)", "배부 비율", "상각 기준\n직접", "상각 기준\n배부", "상각 기준\n합계",
                             "예산", "예산 대비", "청구 기준\n직접", "청구 기준\n배부", "청구 기준\n합계"],
                     rows, ["@", "0.0", PERCENT] + [MONEY] * 4 + [OVER] + [MONEY] * 3)
    put_table(ws, 13, ["부서", "서비스", "청구 직접", "청구 배부", "상각 직접", "상각 배부"], detail, ["@", "@"] + [MONEY] * 4)
    set_widths(ws, [14, 10, 10] + [13] * 8 + [3, 14, 20] + [13] * 4)
    return put_total(ws, last, 11, "BCDEFGHIJK")


def service_sheet(ws, read):
    title(ws, "서비스별 비용", "단위 USD. 왼쪽은 서비스별 합계, 오른쪽은 상세. 사용량은 단위가 같은 것끼리만 비교")
    detail = read("""SELECT account_id, region, service, usage_type, unit, usage_amount, billed, amort
                     FROM mart_tech WHERE month = :m ORDER BY amort DESC, billed DESC""")
    end = FIRST + len(detail) - 1
    services = read("SELECT service FROM mart_tech WHERE month = :m GROUP BY service ORDER BY SUM(amort) DESC")
    total = FIRST + len(services)
    rows = [(name, f"=SUMIFS(L${FIRST}:L${end},$H${FIRST}:$H${end},$A{n})",
             f"=SUMIFS(M${FIRST}:M${end},$H${FIRST}:$H${end},$A{n})", f"=C{n}/C${total}")
            for n, (name,) in enumerate(services, start=FIRST)]
    last = put_table(ws, 1, ["서비스", "청구 기준", "상각 기준", "비중\n(상각)"], rows, ["@", MONEY, MONEY, PERCENT])
    put_table(ws, 6, ["계정", "리전", "서비스", "사용 유형", "단위", "사용량", "청구 기준", "상각 기준"],
              detail, ["@"] * 5 + [NUMBER, MONEY, MONEY])
    set_widths(ws, [20, 13, 13, 10, 3, 15, 16, 20, 34, 24, 14, 13, 13])
    return put_total(ws, last, 4, "BCD")


def ri_sheet(ws, month):
    title(ws, "RI(예약 약정) 현황", "단위 USD. 절감액 = 온디맨드 환산액 - 사용한 약정 비용 - 미사용 약정 비용. 마이너스는 약정이 손해라는 뜻")
    used, fee = "line_item_line_item_type = 'DiscountedUsage'", "line_item_line_item_type = 'RIFee'"
    rows = query(f"""
        SELECT reservation_reservation_a_r_n, max(product_instance_type),
               coalesce(sum(line_item_usage_amount) FILTER ({used}), 0),
               coalesce(sum(pricing_public_on_demand_cost) FILTER ({used}), 0),
               coalesce(sum({AMORTIZED}) FILTER ({used}), 0),
               coalesce(sum({AMORTIZED}) FILTER ({fee}), 0)
        FROM {CORE} WHERE {MONTH} = '{month}' AND ({used} OR {fee})
        GROUP BY 1 ORDER BY 4 DESC, 1
    """)
    rows = [r + (f"=D{n}-E{n}-F{n}",) for n, r in enumerate(rows, start=FIRST)]
    last = put_table(ws, 1, ["약정 번호(ARN)", "서버 종류", "사용량(시간)", "온디맨드\n환산액", "사용한\n약정 비용",
                             "미사용\n약정 비용", "절감액"], rows, ["@", "@", NUMBER] + [MONEY] * 4)
    set_widths(ws, [88, 14, 14, 14, 14, 14, 14])
    return put_total(ws, last, 7, "CDEFG")


def checks_sheet(ws, results):
    title(ws, "검증 결과", "보고서를 만들 때마다 자동으로 실행. 하나라도 실패하면 보고서를 만들지 않음. 1~4번 금액은 세 달 전체")
    rows = [(name, "통과" if ok else "실패", detail) for name, (ok, detail) in results.items()]
    put_table(ws, 1, ["검증 항목", "결과", "내용"], rows, ["@"] * 3)
    set_widths(ws, [36, 10, 90])


def summary_sheet(ws, month, read, totals):
    title(ws, f"{month} 클라우드 비용 관리회계 요약", "단위 USD. 부서별 인원, 예산, 프로젝트, 법인은 가상 값")
    previous_billed, previous_amort = read("""
        SELECT billed - billed_change, amort - amort_change FROM mart_management WHERE month = :m""")[0]
    fin, team, ri = (f"'{name}'!{{}}{totals[name]}" for name in ("법인·프로젝트별", "팀별 배부", "RI 약정"))
    untagged = totals["팀별 배부"] - 1  # 미배부는 합계 바로 위 행
    empty = "전월 자료 없음"
    has_previous = previous_billed is not None
    rows = [
        ("청구 기준 비용", "=" + fin.format("C"), "이번 달에 청구된 금액", MONEY),
        ("  전월", previous_billed if has_previous else empty, "", MONEY),
        ("  전월 대비 증감률", "=B5/B6-1" if has_previous else empty, "", PERCENT),
        ("상각 기준 비용", "=" + fin.format("E"), "약정 비용을 실제로 쓴 곳에 나눠 붙인 금액", MONEY),
        ("  전월", previous_amort if has_previous else empty, "", MONEY),
        ("  전월 대비 증감률", "=B8/B9-1" if has_previous else empty, "", PERCENT),
        ("예산 합계", "=" + fin.format("G"), "가상 값", MONEY),
        ("  예산 대비", "=B8-B11", "상각 기준. +면 초과, -면 예산 안", OVER),
        ("  예산 사용률", "=B8/B11", "", PERCENT),
        ("미배부율(청구 기준)", f"='팀별 배부'!I{untagged}/" + team.format("I"), "부서 태그가 없는 비용의 비율. 배부하기 전 기준", PERCENT),
        ("미배부율(상각 기준)", f"='팀별 배부'!D{untagged}/" + team.format("D"), "부서별 결과가 인원 가정에 좌우되는 정도", PERCENT),
        ("RI 절감액", "=" + ri.format("G"), "약정 덕분에 아낀 금액. 미사용 약정 비용을 뺀 값", MONEY),
    ]
    put_table(ws, 1, ["항목", "값", "설명"], [r[:3] for r in rows], ["@", MONEY, "@"])
    for n, row in enumerate(rows, start=FIRST):
        ws.cell(n, 2).number_format = row[3]
        ws.cell(n, 2).alignment = Alignment(horizontal="right")
        if not row[0].startswith(" "):
            ws.cell(n, 1).font = ws.cell(n, 2).font = Font(bold=True)
    set_widths(ws, [24, 18, 52])


# ---- 만들기와 확인 ----
def verify(path, read):
    """엑셀의 상세 값(수식 아님)을 다시 읽어 더한 뒤 마트와 비교한다."""
    book = load_workbook(path)

    def total(sheet, column):
        values = [row[0].value for row in book[sheet][f"{column}{FIRST}:{column}{book[sheet].max_row}"]]
        return sum(v for v in values if isinstance(v, (int, float)))

    billed, amort, savings = read("SELECT billed, amort, ri_savings FROM mart_management WHERE month = :m")[0]
    budget = read("SELECT SUM(budget_usd) FROM mart_finance WHERE month = :m")[0][0]
    ri = total("RI 약정", "D") - total("RI 약정", "E") - total("RI 약정", "F")
    pairs = [
        (total("법인·프로젝트별", "C"), billed), (total("법인·프로젝트별", "D"), billed),
        (total("법인·프로젝트별", "E"), amort), (total("법인·프로젝트별", "F"), amort),
        (total("법인·프로젝트별", "G"), budget), (total("팀별 배부", "G"), budget),
        (total("팀별 배부", "O"), billed), (total("팀별 배부", "P"), 0),
        (total("팀별 배부", "Q"), amort), (total("팀별 배부", "R"), 0),
        (total("서비스별", "L"), billed), (total("서비스별", "M"), amort), (ri, savings),
    ]
    accounts = [c[0].value for c in book["서비스별"][f"F{FIRST}:F{book['서비스별'].max_row}"]]
    return (all(abs(a - b) < TOLERANCE for a, b in pairs)
            and all(isinstance(a, str) and len(a) == 12 for a in accounts))


def make_report(conn, month, results):
    def read(sql):
        rows = conn.execute(text(sql), {"m": month} if ":m" in sql else {}).fetchall()
        return [tuple(v if v is None or isinstance(v, str) else float(v) for v in row) for row in rows]

    book = Workbook()
    summary = book.active
    summary.title = "요약"
    sheets = {name: book.create_sheet(name) for name in ("법인·프로젝트별", "팀별 배부", "서비스별", "RI 약정", "검증 결과")}
    totals = {
        "법인·프로젝트별": finance_sheet(sheets["법인·프로젝트별"], read),
        "팀별 배부": team_sheet(sheets["팀별 배부"], read),
        "서비스별": service_sheet(sheets["서비스별"], read),
        "RI 약정": ri_sheet(sheets["RI 약정"], month),
    }
    checks_sheet(sheets["검증 결과"], results)
    summary_sheet(summary, month, read, totals)
    for ws in book:
        ws.row_dimensions[FIRST - 1].height = 32
        ws.freeze_panes = f"A{FIRST}"
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True

    # 임시 파일로 저장하고, 확인이 끝난 뒤에만 진짜 이름으로 바꾼다
    final = ROOT / "output" / f"관리회계_{month}.xlsx"
    draft = final.with_name(f"확인중_{month}.xlsx")
    book.save(draft)
    if not verify(draft, read):
        draft.unlink()
        raise SystemExit(f"엑셀 검증 실패: {month} 보고서를 만들지 않았습니다.")
    try:
        draft.replace(final)
    except PermissionError:
        draft.unlink()
        raise SystemExit(f"{final.name}이 엑셀에서 열려 있습니다. 닫고 다시 실행하세요.")
    print(f"[통과] {final.name}: 엑셀 값 = 마트")


if __name__ == "__main__":
    load_org()
    build_team()
    with marts.connect().connect() as conn:
        results = validate.get_results()
        results |= {name: (ok, "월별 허용 오차 0.01달러") for name, ok in marts.get_results(conn).items()}
        failed = [name for name, (ok, _) in results.items() if not ok]
        if failed:
            raise SystemExit(f"검증 실패로 엑셀을 만들지 않습니다: {failed}")
        print(f"[통과] 변환·마트 검증 {len(results)}개 항목")
        for (month,) in query("SELECT DISTINCT month FROM team ORDER BY 1"):
            make_report(conn, month, results)
