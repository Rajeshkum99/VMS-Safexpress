"""Presentation-ready Excel (.xlsx) exporter for GST Reco - Group Companies."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

INDIAN_FMT = "#,##,##0.00"
_thin = Side(style="thin", color="CBD5E1")
_med = Side(style="medium", color="0F172A")
THIN_BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
TOTAL_BORDER = Border(left=_thin, right=_thin, top=_med, bottom=_med)


def export_gst_reco_excel(record: dict[str, Any]) -> bytes:
    """Export Statutory GST 3-Way Reconciliation Audit Report to a formatted .xlsx workbook."""
    wb = Workbook()
    audit = record.get("audit_report") or {}
    company = record.get("company_name") or "Company"
    gstin = record.get("gstin") or "—"
    period = record.get("period") or "—"
    verdict = audit.get("verdict") or "—"
    is_ok = bool(audit.get("is_ok"))
    today_str = datetime.now().strftime("%d-%b-%Y %I:%M %p")

    navy = PatternFill("solid", fgColor="0F172A")
    teal = PatternFill("solid", fgColor="0F766E")
    ok_fill = PatternFill("solid", fgColor="DCFCE7")
    err_fill = PatternFill("solid", fgColor="FEE2E2")
    zebra = PatternFill("solid", fgColor="F8FAFC")
    sub_fill = PatternFill("solid", fgColor="E0F2FE")
    tot_fill = PatternFill("solid", fgColor="EEF2FF")

    # Sheet 1: Audit Summary & Master Table
    ws = wb.active
    ws.title = "Audit Summary"
    ws.merge_cells("A1:J1")
    ws["A1"] = f"GST 3-WAY STATUTORY AUDIT RECONCILIATION — {company.upper()}"
    ws["A1"].fill = navy
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    ws.merge_cells("A2:J2")
    ws["A2"] = f"GSTIN: {gstin}   |   Period: {period}   |   Generated: {today_str}"
    ws["A2"].fill = sub_fill
    ws["A2"].font = Font(name="Calibri", size=10.5, bold=True, color="0F172A")
    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 20

    ws.merge_cells("A4:J4")
    ws["A4"] = f"AUDITOR VERDICT:  {verdict}"
    ws["A4"].fill = ok_fill if is_ok else err_fill
    ws["A4"].font = Font(name="Calibri", size=12, bold=True, color="166534" if is_ok else "991B1B")
    ws["A4"].alignment = Alignment(horizontal="center", vertical="center")
    ws["A4"].border = TOTAL_BORDER
    ws.row_dimensions[4].height = 26

    # 4 Audit Checks Summary
    ws.cell(row=6, column=1, value="Check #").font = Font(bold=True, color="FFFFFF")
    ws.cell(row=6, column=1).fill = teal
    ws.merge_cells("B6:G6")
    ws.cell(row=6, column=2, value="Statutory Audit Check").font = Font(bold=True, color="FFFFFF")
    ws.cell(row=6, column=2).fill = teal
    ws.cell(row=6, column=8, value="Status").font = Font(bold=True, color="FFFFFF")
    ws.cell(row=6, column=8).fill = teal
    ws.merge_cells("I6:J6")
    ws.cell(row=6, column=9, value="Issues Found").font = Font(bold=True, color="FFFFFF")
    ws.cell(row=6, column=9).fill = teal
    for ci in range(1, 11):
        ws.cell(row=6, column=ci).alignment = Alignment(horizontal="center", vertical="center")
        ws.cell(row=6, column=ci).border = THIN_BORDER

    rr = 7
    for chk in audit.get("checks") or []:
        ws.cell(row=rr, column=1, value=chk.get("no")).alignment = Alignment(horizontal="center", vertical="center")
        ws.merge_cells(start_row=rr, start_column=2, end_row=rr, end_column=7)
        ws.cell(row=rr, column=2, value=chk.get("name")).alignment = Alignment(horizontal="left", vertical="center")
        st_c = ws.cell(row=rr, column=8, value=chk.get("status"))
        st_c.alignment = Alignment(horizontal="center", vertical="center")
        st_c.fill = ok_fill if chk.get("status") == "PASS" else err_fill
        st_c.font = Font(bold=True, color="166534" if chk.get("status") == "PASS" else "991B1B")
        ws.merge_cells(start_row=rr, start_column=9, end_row=rr, end_column=10)
        ws.cell(row=rr, column=9, value=int(chk.get("issues") or 0)).alignment = Alignment(horizontal="center", vertical="center")
        for ci in range(1, 11):
            ws.cell(row=rr, column=ci).border = THIN_BORDER
        rr += 1

    # Master 3-Way Table
    mt_start = rr + 2
    ws.merge_cells(start_row=mt_start - 1, start_column=1, end_row=mt_start - 1, end_column=10)
    ws.cell(row=mt_start - 1, column=1, value="MASTER 3-WAY RECONCILIATION TABLE").font = Font(name="Calibri", size=11, bold=True, color="0F172A")

    hdrs = [
        "Tax Head",
        "GSTR-1 Tax (₹)",
        "GSTR-3B Liability 3.1 (₹)",
        "Tally Output (₹)",
        "GSTR-3B ITC 4 (₹)",
        "Tally Input (₹)",
        "Cash Paid 6.1 (₹)",
        "Tally Closing Bal (₹)",
        "Expected Closing (₹)",
        "Unexplained Variance (₹)",
    ]
    for ci, h in enumerate(hdrs, start=1):
        c = ws.cell(row=mt_start, column=ci, value=h)
        c.fill = navy
        c.font = Font(name="Calibri", size=9.5, bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = THIN_BORDER
    ws.row_dimensions[mt_start].height = 28

    data_r = mt_start + 1
    for idx, row in enumerate(audit.get("master_table") or []):
        vals = [
            row.get("head"),
            float(row.get("gstr1_tax") or 0),
            float(row.get("gstr3b_liability") or 0),
            float(row.get("tally_output") or 0),
            float(row.get("gstr3b_itc") or 0),
            float(row.get("tally_input") or 0),
            float(row.get("cash_paid") or 0),
            float(row.get("tally_closing") or 0),
            float(row.get("expected_closing") or 0),
            float(row.get("unexplained_variance") or 0),
        ]
        for ci, v in enumerate(vals, start=1):
            c = ws.cell(row=data_r, column=ci, value=v)
            c.border = THIN_BORDER
            if ci == 1:
                c.font = Font(bold=True)
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.number_format = INDIAN_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
                if ci == 10 and abs(float(v)) > 1.0:
                    c.fill = err_fill
                    c.font = Font(bold=True, color="991B1B")
                elif idx % 2 == 1:
                    c.fill = zebra
        data_r += 1

    # Totals row with formulas
    ws.cell(row=data_r, column=1, value="TOTAL").alignment = Alignment(horizontal="center", vertical="center")
    for ci in range(2, 11):
        cl = get_column_letter(ci)
        c = ws.cell(row=data_r, column=ci, value=f"=SUM({cl}{mt_start + 1}:{cl}{data_r - 1})")
        c.number_format = INDIAN_FMT
        c.alignment = Alignment(horizontal="right", vertical="center")
    for ci in range(1, 11):
        c = ws.cell(row=data_r, column=ci)
        c.fill = tot_fill
        c.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
        c.border = TOTAL_BORDER

    widths = [14, 16, 18, 16, 16, 16, 16, 17, 17, 18]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    # Sheet 2: Mistakes & Exact TallyPrime JV Fixes
    ws2 = wb.create_sheet("Mistakes & Tally JV Fixes")
    ws2.merge_cells("A1:F1")
    ws2["A1"] = f"MISTAKES IDENTIFIED & EXACT TALLYPRIME JOURNAL VOUCHER FIXES — {company.upper()} ({period})"
    ws2["A1"].fill = navy
    ws2["A1"].font = Font(name="Calibri", size=12.5, bold=True, color="FFFFFF")
    ws2["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws2.row_dimensions[1].height = 26

    j_hdrs = ["Check", "Tax Head", "Issue / Mismatch", "Root Cause", "Dr / Cr", "TallyPrime Ledger & Amount (₹)"]
    for ci, h in enumerate(j_hdrs, start=1):
        c = ws2.cell(row=3, column=ci, value=h)
        c.fill = teal
        c.font = Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER

    jr = 4
    mistakes = audit.get("mistakes_and_fixes") or []
    if not mistakes:
        ws2.merge_cells("A4:F4")
        ws2["A4"] = "No mistakes found. Books are properly reconciled and OK for Audit."
        ws2["A4"].fill = ok_fill
        ws2["A4"].font = Font(bold=True, color="166534")
        ws2["A4"].alignment = Alignment(horizontal="center", vertical="center")
    else:
        for m in mistakes:
            entries = m.get("jv_entries") or [{"side": "—", "ledger": "Verify return filing / GSTR-1 vs 3B amendment", "amount": 0.0}]
            for ei, ent in enumerate(entries):
                ws2.cell(row=jr, column=1, value=f"Check {m.get('check_no')}" if ei == 0 else "").alignment = Alignment(horizontal="center", vertical="center")
                ws2.cell(row=jr, column=2, value=m.get("head") if ei == 0 else "").alignment = Alignment(horizontal="center", vertical="center")
                ws2.cell(row=jr, column=3, value=m.get("issue") if ei == 0 else "").alignment = Alignment(wrap_text=True, vertical="center")
                ws2.cell(row=jr, column=4, value=m.get("root_cause") if ei == 0 else "").alignment = Alignment(wrap_text=True, vertical="center")
                ws2.cell(row=jr, column=5, value=ent.get("side")).alignment = Alignment(horizontal="center", vertical="center")
                amt_txt = f"{ent.get('ledger')}  —  ₹{float(ent.get('amount') or 0):,.2f}" if float(ent.get("amount") or 0) > 0 else str(ent.get("ledger"))
                ws2.cell(row=jr, column=6, value=amt_txt).alignment = Alignment(wrap_text=True, vertical="center")
                for ci in range(1, 7):
                    ws2.cell(row=jr, column=ci).border = THIN_BORDER
                jr += 1
            ws2.merge_cells(start_row=jr, start_column=1, end_row=jr, end_column=6)
            narr = ws2.cell(row=jr, column=1, value=f"Narration: {m.get('narration', '')}")
            narr.fill = zebra
            narr.font = Font(italic=True, size=9.5, color="475569")
            for ci in range(1, 7):
                ws2.cell(row=jr, column=ci).border = THIN_BORDER
            jr += 1

    for i, w in enumerate([11, 14, 34, 38, 9, 44], start=1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    ws2.page_setup.orientation = ws2.ORIENTATION_LANDSCAPE
    ws2.page_setup.fitToWidth = 1
    ws2.page_setup.fitToHeight = 0
    ws2.sheet_properties.pageSetUpPr.fitToPage = True

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
