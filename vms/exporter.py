"""Excel export generator for VMS Sundry Creditors reconciliation."""

from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from vms.reconciler import (
    STATUS_AMOUNT_MISMATCH,
    STATUS_MATCHED,
    STATUS_MISSING_IN_ASSETMAX,
    STATUS_MISSING_IN_SAFEXPRESS,
)

# Header styles matching SafeXpress (blue/slate) and Assetmax (yellow highlight)
SX_TOP_FILL = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
SX_SUB_FILL = PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid")
AM_YELLOW_FILL = PatternFill(start_color="FDE047", end_color="FDE047", fill_type="solid")
AM_YELLOW_SUB_FILL = PatternFill(start_color="FEF08A", end_color="FEF08A", fill_type="solid")
VS_FILL = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")

HEADER_DARK_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
HEADER_WHITE_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
HEADER_DARK_FONT = Font(name="Calibri", size=11, bold=True, color="0F172A")
TOP_COMPANY_FONT_WHITE = Font(name="Calibri", size=12, bold=True, color="FFFFFF")
TOP_COMPANY_FONT_DARK = Font(name="Calibri", size=12, bold=True, color="0F172A")

INDIAN_NUM_FMT = '#,##,##0.00;[Red](#,##,##0.00);"-"'

THIN_BORDER = Border(
    left=Side(style="thin", color="94A3B8"),
    right=Side(style="thin", color="94A3B8"),
    top=Side(style="thin", color="94A3B8"),
    bottom=Side(style="thin", color="94A3B8"),
)

TOTAL_BORDER = Border(
    left=Side(style="thin", color="334155"),
    right=Side(style="thin", color="334155"),
    top=Side(style="thin", color="334155"),
    bottom=Side(style="double", color="334155"),
)


def _style_table_header(ws: Any, row_idx: int, col_count: int) -> None:
    for c_idx in range(1, col_count + 1):
        c = ws.cell(row=row_idx, column=c_idx)
        c.fill = HEADER_DARK_FILL
        c.font = HEADER_WHITE_FONT
        c.border = THIN_BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def export_reconciliation_excel(result_dict: dict[str, Any]) -> bytes:
    """Generate the consolidated Sundry Creditors comparison workbook (.xlsx)."""
    wb = Workbook()

    # ------------------------------------------------------------------
    # Sheet 1: Comparison (Exact Reference Two-Level Header Structure)
    # ------------------------------------------------------------------
    ws = wb.active
    ws.title = "Comparison"

    # Row 1: Merged Company Headings
    ws.merge_cells("A1:E1")
    ws.merge_cells("F1:G1")
    ws["A1"] = "SafeXpress"
    ws["F1"] = "Assetmax"

    for col_idx in range(1, 6):
        c = ws.cell(row=1, column=col_idx)
        c.fill = SX_TOP_FILL
        c.font = TOP_COMPANY_FONT_WHITE
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER

    for col_idx in range(6, 8):
        c = ws.cell(row=1, column=col_idx)
        c.fill = AM_YELLOW_FILL
        c.font = TOP_COMPANY_FONT_DARK
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER
    ws.row_dimensions[1].height = 26

    # Row 2: Column Headings
    col_headers = [
        "Sr. No.",
        "VENDOR NUMBER",
        "VENDOR_NAME",
        "Total Amount as on date",
        "VS",
        "VENDOR_NAME",
        "Total Amount as on date",
    ]
    ws.append(col_headers)
    for col_idx in range(1, 8):
        c = ws.cell(row=2, column=col_idx)
        c.font = HEADER_DARK_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = THIN_BORDER
        if col_idx <= 4:
            c.fill = SX_SUB_FILL
        elif col_idx == 5:
            c.fill = VS_FILL
        else:
            c.fill = AM_YELLOW_SUB_FILL
    ws.row_dimensions[2].height = 28

    rows = result_dict.get("rows", [])
    for r_data in rows:
        sx_name = r_data.get("safexpress_vendor_name") or ""
        am_name = r_data.get("assetmax_vendor_name") or ""
        vs_marker = "VS" if (sx_name and am_name) else ""

        ws.append(
            [
                r_data.get("serial_number"),
                r_data.get("vendor_number") or "",
                sx_name,
                r_data.get("safexpress_amount"),
                vs_marker,
                am_name,
                r_data.get("assetmax_amount"),
            ]
        )
        r_idx = ws.max_row
        status = r_data.get("match_status", "")

        row_fill = None
        if status == STATUS_AMOUNT_MISMATCH:
            row_fill = PatternFill(start_color="FFFBEB", end_color="FFFBEB", fill_type="solid")
        elif status == STATUS_MISSING_IN_SAFEXPRESS:
            row_fill = PatternFill(start_color="FEF2F2", end_color="FEF2F2", fill_type="solid")
        elif status == STATUS_MISSING_IN_ASSETMAX:
            row_fill = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")

        for c_idx in range(1, 8):
            c = ws.cell(row=r_idx, column=c_idx)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=10, color="0F172A")
            if row_fill is not None:
                c.fill = row_fill
            if c_idx in (1, 5):
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in (4, 7):
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center")

    last_data_row = max(2, ws.max_row)

    # Grand Total row
    summary = result_dict.get("summary", {})
    total_row_idx = ws.max_row + 1
    ws.cell(row=total_row_idx, column=3, value="Total").font = Font(
        name="Calibri", size=11, bold=True
    )
    sx_tot = ws.cell(
        row=total_row_idx,
        column=4,
        value=f"=SUM(D3:D{last_data_row})" if rows else 0.0,
    )
    am_tot = ws.cell(
        row=total_row_idx,
        column=7,
        value=f"=SUM(G3:G{last_data_row})" if rows else 0.0,
    )
    for c_idx in range(1, 8):
        c = ws.cell(row=total_row_idx, column=c_idx)
        c.border = TOTAL_BORDER
        c.fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    for c in (sx_tot, am_tot):
        c.font = Font(name="Calibri", size=11, bold=True)
        c.number_format = INDIAN_NUM_FMT
        c.alignment = Alignment(horizontal="right", vertical="center")

    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:G{last_data_row}"

    col_widths = [9, 18, 38, 24, 6, 38, 24]
    for idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    # ------------------------------------------------------------------
    # Sheet 1B: Reconciliation (Exact Screenshot-Based 7-Column Format)
    # ------------------------------------------------------------------
    ws_rec = wb.create_sheet(title="Reconciliation")
    rec_headers = [
        "VENDOR NO.",
        "VENDOR_NAME",
        "SFX Balance",
        "AMWPL Balance",
        "Difference",
        "Remarks",
        "Remarks1",
    ]
    ws_rec.append(rec_headers)
    _style_table_header(ws_rec, 1, len(rec_headers))
    ws_rec.row_dimensions[1].height = 26

    for r_data in rows:
        v_name = r_data.get("safexpress_vendor_name") or r_data.get("assetmax_vendor_name") or ""
        remarks = r_data.get("remarks") or r_data.get("match_status") or ""
        remarks1 = r_data.get("remarks1") or "; ".join(r_data.get("review_reasons") or [])
        if r_data.get("manually_updated"):
            remarks1 = f"[Manually Updated] {remarks1}".strip()

        ws_rec.append(
            [
                r_data.get("vendor_number") or "",
                v_name,
                r_data.get("safexpress_amount"),
                r_data.get("assetmax_amount"),
                r_data.get("difference"),
                remarks,
                remarks1,
            ]
        )
        rr = ws_rec.max_row
        for c_idx in range(1, 8):
            c = ws_rec.cell(row=rr, column=c_idx)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=10, color="0F172A")
            if c_idx in (3, 4, 5):
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif c_idx == 6:
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=(c_idx == 7))

    rec_last = max(1, ws_rec.max_row)
    rec_tot_row = ws_rec.max_row + 1
    ws_rec.cell(row=rec_tot_row, column=2, value="Total").font = Font(name="Calibri", size=11, bold=True)
    for col_idx, col_ltr in [(3, "C"), (4, "D"), (5, "E")]:
        c = ws_rec.cell(
            row=rec_tot_row,
            column=col_idx,
            value=f"=SUM({col_ltr}2:{col_ltr}{rec_last})" if rows else 0.0,
        )
        c.font = Font(name="Calibri", size=11, bold=True)
        c.number_format = INDIAN_NUM_FMT
        c.alignment = Alignment(horizontal="right", vertical="center")
    for c_idx in range(1, 8):
        c = ws_rec.cell(row=rec_tot_row, column=c_idx)
        c.border = TOTAL_BORDER
        c.fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

    ws_rec.freeze_panes = "A2"
    ws_rec.auto_filter.ref = f"A1:G{rec_last}"
    for idx, width in enumerate([16, 36, 20, 20, 18, 24, 46], start=1):
        ws_rec.column_dimensions[get_column_letter(idx)].width = width

    # ------------------------------------------------------------------
    # Sheet 2: Reconciliation Summary
    # ------------------------------------------------------------------
    ws_sum = wb.create_sheet(title="Reconciliation Summary")
    ws_sum.append(["Sundry Creditors Reconciliation Summary (SafeXpress vs Assetmax)"])
    ws_sum["A1"].font = Font(name="Calibri", size=14, bold=True, color="0F172A")
    ws_sum.append([])

    ws_sum.append(["Category", "Record Count", "SafeXpress Total", "Assetmax Total", "Net Difference"])
    _style_table_header(ws_sum, ws_sum.max_row, 5)

    by_status = summary.get("by_status", {})
    for status in [
        STATUS_MATCHED,
        STATUS_AMOUNT_MISMATCH,
        STATUS_MISSING_IN_SAFEXPRESS,
        STATUS_MISSING_IN_ASSETMAX,
    ]:
        info = by_status.get(status, {})
        sx_t = info.get("safexpress_total", 0.0)
        am_t = info.get("assetmax_total", 0.0)
        ws_sum.append([status, info.get("count", 0), sx_t, am_t, round(sx_t - am_t, 2)])
        r = ws_sum.max_row
        for c_idx in range(1, 6):
            c = ws_sum.cell(row=r, column=c_idx)
            c.border = THIN_BORDER
            if c_idx == 2:
                c.alignment = Alignment(horizontal="center")
            elif c_idx >= 3:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right")

    ws_sum.append(
        [
            "Grand Total (Extracted)",
            summary.get("total_rows", 0),
            summary.get("safexpress_total_amount", 0.0),
            summary.get("assetmax_total_amount", 0.0),
            summary.get("net_difference", 0.0),
        ]
    )
    gr = ws_sum.max_row
    for c_idx in range(1, 6):
        c = ws_sum.cell(row=gr, column=c_idx)
        c.font = Font(name="Calibri", size=11, bold=True)
        c.border = TOTAL_BORDER
        c.fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        if c_idx == 2:
            c.alignment = Alignment(horizontal="center")
        elif c_idx >= 3:
            c.number_format = INDIAN_NUM_FMT
            c.alignment = Alignment(horizontal="right")

    # Validation against Tally Grand Totals
    ws_sum.append([])
    ws_sum.append(["Tally Grand Total Validation"])
    ws_sum.cell(row=ws_sum.max_row, column=1).font = Font(name="Calibri", size=12, bold=True)
    ws_sum.append(["Company", "Extracted Total", "Tally Reported Grand Total", "Discrepancy"])
    _style_table_header(ws_sum, ws_sum.max_row, 4)

    val = summary.get("validation", {})
    for label, ext_val, rep_val, diff_val in [
        (
            "SafeXpress",
            summary.get("safexpress_total_amount", 0.0),
            val.get("safexpress_reported_grand_total"),
            val.get("safexpress_grand_total_diff"),
        ),
        (
            "Assetmax",
            summary.get("assetmax_total_amount", 0.0),
            val.get("assetmax_reported_grand_total"),
            val.get("assetmax_grand_total_diff"),
        ),
    ]:
        ws_sum.append(
            [
                label,
                ext_val,
                rep_val if rep_val is not None else "Not found in report",
                diff_val if diff_val is not None else "—",
            ]
        )
        vr = ws_sum.max_row
        for c_idx in range(1, 5):
            c = ws_sum.cell(row=vr, column=c_idx)
            c.border = THIN_BORDER
            if c_idx >= 2 and isinstance(c.value, (int, float)):
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right")

    ws_sum.append([])
    ws_sum.append(["Flagged for Manual Verification", summary.get("needs_review_count", 0)])
    ws_sum.cell(row=ws_sum.max_row, column=1).font = Font(
        name="Calibri", size=11, bold=True, color="B45309"
    )

    ws_sum.append([])
    ws_sum.append(["Source Interpretation & Reconciliation Assumptions"])
    ws_sum.cell(row=ws_sum.max_row, column=1).font = Font(name="Calibri", size=12, bold=True)
    for idx, item in enumerate(result_dict.get("assumptions", []), start=1):
        ws_sum.append([f"{idx}. {item}"])
        ws_sum.cell(row=ws_sum.max_row, column=1).alignment = Alignment(wrap_text=True)

    for idx, width in enumerate([34, 18, 24, 24, 22], start=1):
        ws_sum.column_dimensions[get_column_letter(idx)].width = width

    # ------------------------------------------------------------------
    # Sheet 3: Unmatched SafeXpress
    # ------------------------------------------------------------------
    ws_sx = wb.create_sheet(title="Unmatched SafeXpress")
    ws_sx.append(["Sr. No.", "VENDOR NUMBER", "VENDOR_NAME", "Total Amount as on date", "Manual Verification / Notes"])
    _style_table_header(ws_sx, 1, 5)
    sx_unmatched = [r for r in rows if r.get("match_status") == STATUS_MISSING_IN_ASSETMAX]
    for idx, r_data in enumerate(sx_unmatched, start=1):
        ws_sx.append(
            [
                idx,
                r_data.get("vendor_number") or "",
                r_data.get("safexpress_vendor_name") or "",
                r_data.get("safexpress_amount"),
                "; ".join(r_data.get("review_reasons") or []),
            ]
        )
        rr = ws_sx.max_row
        for c_idx in range(1, 6):
            c = ws_sx.cell(row=rr, column=c_idx)
            c.border = THIN_BORDER
            if c_idx == 1:
                c.alignment = Alignment(horizontal="center")
            elif c_idx == 4:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right")
    for idx, width in enumerate([9, 18, 38, 24, 48], start=1):
        ws_sx.column_dimensions[get_column_letter(idx)].width = width

    # ------------------------------------------------------------------
    # Sheet 4: Unmatched Assetmax
    # ------------------------------------------------------------------
    ws_am = wb.create_sheet(title="Unmatched Assetmax")
    ws_am.append(["Sr. No.", "VENDOR_NAME", "Total Amount as on date", "Manual Verification / Notes"])
    _style_table_header(ws_am, 1, 4)
    am_unmatched = [r for r in rows if r.get("match_status") == STATUS_MISSING_IN_SAFEXPRESS]
    for idx, r_data in enumerate(am_unmatched, start=1):
        ws_am.append(
            [
                idx,
                r_data.get("assetmax_vendor_name") or "",
                r_data.get("assetmax_amount"),
                "; ".join(r_data.get("review_reasons") or []),
            ]
        )
        rr = ws_am.max_row
        for c_idx in range(1, 5):
            c = ws_am.cell(row=rr, column=c_idx)
            c.border = THIN_BORDER
            if c_idx == 1:
                c.alignment = Alignment(horizontal="center")
            elif c_idx == 3:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right")
    for idx, width in enumerate([9, 38, 24, 48], start=1):
        ws_am.column_dimensions[get_column_letter(idx)].width = width

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def split_assetmax_sections(records: list[Any]) -> dict[str, Any]:
    """Split valid vendor records into Non-Zero and Zero closing balance sections using exact numeric values."""
    non_zero: list[dict[str, Any]] = []
    zero: list[dict[str, Any]] = []

    for rec in records:
        v_name = getattr(rec, "vendor_name", None) if not isinstance(rec, dict) else rec.get("vendor_name")
        amt = getattr(rec, "amount", None) if not isinstance(rec, dict) else rec.get("amount")
        if not v_name or amt is None:
            continue
        if amt == 0.0:
            zero.append(
                {
                    "serial_number": len(zero) + 1,
                    "vendor_name": v_name,
                    "amount": 0.0,
                }
            )
        else:
            non_zero.append(
                {
                    "serial_number": len(non_zero) + 1,
                    "vendor_name": v_name,
                    "amount": amt,
                }
            )

    non_zero_total = round(sum(r["amount"] for r in non_zero), 2)
    return {
        "non_zero": non_zero,
        "non_zero_count": len(non_zero),
        "non_zero_total": non_zero_total,
        "zero": zero,
        "zero_count": len(zero),
        "zero_total": 0.0,
        "total_valid_count": len(non_zero) + len(zero),
        "total_valid_amount": non_zero_total,
    }


def _populate_amwpl_sheet(ws: Any, items: list[dict[str, Any]]) -> None:
    headers = ["Serial No", "VENDOR_NAME", "", "AMWPL Balance"]
    ws.append(headers)
    for col_idx in range(1, 5):
        c = ws.cell(row=1, column=col_idx)
        c.fill = HEADER_DARK_FILL
        c.font = HEADER_WHITE_FONT
        c.border = THIN_BORDER
        c.alignment = Alignment(
            horizontal="center" if col_idx in (1, 3) else ("right" if col_idx == 4 else "left"),
            vertical="center",
        )
    ws.row_dimensions[1].height = 26

    for item in items:
        ws.append([item["serial_number"], item["vendor_name"], "", item["amount"]])
        r_idx = ws.max_row
        for col_idx in range(1, 5):
            c = ws.cell(row=r_idx, column=col_idx)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=10, color="0F172A")
            if col_idx == 1:
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx == 4:
                c.number_format = '#,##,##0.00;[Red]-#,##,##0.00;"0.00"'
                c.alignment = Alignment(horizontal="right", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center")

    last_row = max(1, ws.max_row)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:D{last_row}"
    for col_idx, width in enumerate([12, 42, 6, 22], start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def export_assetmax_amwpl_excel(records: list[Any], skipped_summary_rows: list[str] | None = None) -> bytes:
    """Generate standardized Tally Auto-Conversion workbook with 3 worksheets:
      1. AMWPL Non-Zero Balance
      2. AMWPL Zero Balance
      3. Summary
    """
    sections = split_assetmax_sections(records)
    wb = Workbook()

    ws_nz = wb.active
    ws_nz.title = "AMWPL Non-Zero Balance"
    _populate_amwpl_sheet(ws_nz, sections["non_zero"])

    ws_z = wb.create_sheet(title="AMWPL Zero Balance")
    _populate_amwpl_sheet(ws_z, sections["zero"])

    ws_sum = wb.create_sheet(title="Summary")
    ws_sum.append(["Assetmax Tally Auto-Conversion Summary (AMWPL Balance)"])
    ws_sum["A1"].font = Font(name="Calibri", size=14, bold=True, color="0F172A")
    ws_sum.append([])
    ws_sum.append(["Section", "Vendor Count", "Total AMWPL Balance"])
    _style_table_header(ws_sum, ws_sum.max_row, 3)

    for label, cnt, tot in [
        ("AMWPL Non-Zero Balance", sections["non_zero_count"], sections["non_zero_total"]),
        ("AMWPL Zero Balance", sections["zero_count"], sections["zero_total"]),
        ("Total Valid Vendor Ledgers", sections["total_valid_count"], sections["total_valid_amount"]),
    ]:
        ws_sum.append([label, cnt, tot])
        r = ws_sum.max_row
        for c_idx in range(1, 4):
            c = ws_sum.cell(row=r, column=c_idx)
            c.border = TOTAL_BORDER if label.startswith("Total") else THIN_BORDER
            if label.startswith("Total"):
                c.font = Font(name="Calibri", size=11, bold=True)
                c.fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
            if c_idx == 2:
                c.alignment = Alignment(horizontal="center")
            elif c_idx == 3:
                c.number_format = '#,##,##0.00;[Red]-#,##,##0.00;"0.00"'
                c.alignment = Alignment(horizontal="right")

    if skipped_summary_rows:
        ws_sum.append([])
        ws_sum.append(["Excluded Tally Headings / Grand Total Rows"])
        ws_sum.cell(row=ws_sum.max_row, column=1).font = Font(name="Calibri", size=11, bold=True)
        for item in skipped_summary_rows:
            ws_sum.append([item])

    for col_idx, width in enumerate([34, 18, 24], start=1):
        ws_sum.column_dimensions[get_column_letter(col_idx)].width = width

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def export_sfx_supplier_ledger_excel(ledger_data: dict[str, Any]) -> bytes:
    """Export a clean, readable SafeXpress Supplier Ledger Excel (.xlsx) with flat rows and totals."""
    wb = Workbook()
    ws = wb.active
    ws.title = "SFX Supplier Ledger"

    meta = ledger_data.get("meta", {})
    lines = ledger_data.get("lines", [])

    ws.append(["SafeXpress — Readable Supplier Ledger Report"])
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="0F172A")
    ws.append(
        [
            "Supplier Name:",
            meta.get("supplier_name") or ledger_data.get("vendor_name", ""),
            "Vendor Number:",
            meta.get("vendor_number") or "",
            "Period:",
            f"{meta.get('from_date', '')} to {meta.get('to_date', '')}".strip(" to"),
        ]
    )
    ws.append(
        [
            "Total Dr:",
            ledger_data.get("total_dr", 0.0),
            "Total Cr:",
            ledger_data.get("total_cr", 0.0),
            "Closing Balance:",
            ledger_data.get("closing_balance", ledger_data.get("total", 0.0)),
        ]
    )
    for col_i in (2, 4, 6):
        c = ws.cell(row=3, column=col_i)
        c.number_format = INDIAN_NUM_FMT
        c.font = Font(name="Calibri", size=11, bold=True)
    ws.append([])

    headers = [
        "Sr. No.",
        "Accounting Date",
        "Invoice Type",
        "Invoice Num",
        "Invoice Date",
        "Invoice Status",
        "Action",
        "Description",
        "Vendor Site",
        "Check Number",
        "Dr Val",
        "Cr Val",
        "Balance",
    ]
    ws.append(headers)
    hdr_row = ws.max_row
    _style_table_header(ws, hdr_row, len(headers))
    ws.row_dimensions[hdr_row].height = 26

    for idx, ln in enumerate(lines, start=1):
        ws.append(
            [
                idx,
                ln.get("accounting_date", ""),
                ln.get("invoice_type", ""),
                ln.get("invoice_number", ""),
                ln.get("invoice_date", ""),
                ln.get("invoice_status", ""),
                ln.get("action", ""),
                ln.get("description", ""),
                ln.get("vendor_site", ""),
                ln.get("check_number", ""),
                ln.get("dr_val"),
                ln.get("cr_val"),
                ln.get("balance_amount"),
            ]
        )
        rr = ws.max_row
        for c_idx in range(1, len(headers) + 1):
            c = ws.cell(row=rr, column=c_idx)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=10, color="0F172A")
            if c_idx == 1:
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx >= 11:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=(c_idx == 8))

    last_row = max(hdr_row, ws.max_row)
    ws.freeze_panes = f"A{hdr_row + 1}"
    ws.auto_filter.ref = f"A{hdr_row}:M{last_row}"

    widths = [8, 15, 14, 24, 14, 15, 14, 42, 12, 16, 16, 16, 18]
    for col_idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = w

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_safexpress_sfx_excel(records: list[Any], skipped_summary_rows: list[str] | None = None) -> bytes:
    """Generate standardized SafeXpress Auto-Conversion workbook in the same format as Assetmax:
      1. SFX Non-Zero Balance
      2. SFX Zero Balance
      3. Summary
    """
    non_zero: list[dict[str, Any]] = []
    zero: list[dict[str, Any]] = []

    for rec in records:
        v_num = getattr(rec, "vendor_number", None) if not isinstance(rec, dict) else rec.get("vendor_number")
        v_name = getattr(rec, "vendor_name", None) if not isinstance(rec, dict) else rec.get("vendor_name")
        amt = getattr(rec, "amount", None) if not isinstance(rec, dict) else rec.get("amount")
        if not v_name or amt is None:
            continue
        item = {
            "vendor_number": v_num or "",
            "vendor_name": v_name,
            "amount": amt,
        }
        if amt == 0.0:
            item["serial_number"] = len(zero) + 1
            zero.append(item)
        else:
            item["serial_number"] = len(non_zero) + 1
            non_zero.append(item)

    def _populate_sfx_sheet(ws: Any, items: list[dict[str, Any]]) -> None:
        headers = ["Serial No", "VENDOR NUMBER", "VENDOR_NAME", "", "SFX Balance"]
        ws.append(headers)
        for col_idx in range(1, 6):
            c = ws.cell(row=1, column=col_idx)
            c.fill = HEADER_DARK_FILL
            c.font = HEADER_WHITE_FONT
            c.border = THIN_BORDER
            c.alignment = Alignment(
                horizontal="center" if col_idx in (1, 4) else ("right" if col_idx == 5 else "left"),
                vertical="center",
            )
        ws.row_dimensions[1].height = 26

        for item in items:
            ws.append([item["serial_number"], item["vendor_number"], item["vendor_name"], "", item["amount"]])
            r_idx = ws.max_row
            for col_idx in range(1, 6):
                c = ws.cell(row=r_idx, column=col_idx)
                c.border = THIN_BORDER
                c.font = Font(name="Calibri", size=10, color="0F172A")
                if col_idx == 1:
                    c.alignment = Alignment(horizontal="center", vertical="center")
                elif col_idx == 5:
                    c.number_format = '#,##,##0.00;[Red]-#,##,##0.00;"0.00"'
                    c.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    c.alignment = Alignment(horizontal="left", vertical="center")

        last_row = max(1, ws.max_row)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:E{last_row}"
        for col_idx, width in enumerate([12, 18, 40, 6, 22], start=1):
            ws.column_dimensions[get_column_letter(col_idx)].width = width

    wb = Workbook()
    ws_nz = wb.active
    ws_nz.title = "SFX Non-Zero Balance"
    _populate_sfx_sheet(ws_nz, non_zero)

    ws_z = wb.create_sheet(title="SFX Zero Balance")
    _populate_sfx_sheet(ws_z, zero)

    ws_sum = wb.create_sheet(title="Summary")
    ws_sum.append(["SafeXpress Oracle Auto-Conversion Summary (SFX Balance)"])
    ws_sum["A1"].font = Font(name="Calibri", size=14, bold=True, color="0F172A")
    ws_sum.append([])
    ws_sum.append(["Section", "Vendor Count", "Total SFX Balance"])
    _style_table_header(ws_sum, ws_sum.max_row, 3)

    nz_total = round(sum(r["amount"] for r in non_zero), 2)
    for label, cnt, tot in [
        ("SFX Non-Zero Balance", len(non_zero), nz_total),
        ("SFX Zero Balance", len(zero), 0.0),
        ("Total Valid SafeXpress Vendors", len(non_zero) + len(zero), nz_total),
    ]:
        ws_sum.append([label, cnt, tot])
        r = ws_sum.max_row
        for c_idx in range(1, 4):
            c = ws_sum.cell(row=r, column=c_idx)
            c.border = TOTAL_BORDER if label.startswith("Total") else THIN_BORDER
            if label.startswith("Total"):
                c.font = Font(name="Calibri", size=11, bold=True)
                c.fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
            if c_idx == 2:
                c.alignment = Alignment(horizontal="center")
            elif c_idx == 3:
                c.number_format = '#,##,##0.00;[Red]-#,##,##0.00;"0.00"'
                c.alignment = Alignment(horizontal="right")

    if skipped_summary_rows:
        ws_sum.append([])
        ws_sum.append(["Excluded Summary Rows"])
        ws_sum.cell(row=ws_sum.max_row, column=1).font = Font(name="Calibri", size=11, bold=True)
        for item in skipped_summary_rows:
            ws_sum.append([item])

    for col_idx, width in enumerate([34, 18, 24], start=1):
        ws_sum.column_dimensions[get_column_letter(col_idx)].width = width

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def export_sfx_supplier_ledger_excel(ledger_data: dict[str, Any]) -> bytes:
    """Export a clean, readable SafeXpress Supplier Ledger Excel (.xlsx) with flat rows and totals."""
    wb = Workbook()
    ws = wb.active
    ws.title = "SFX Supplier Ledger"

    meta = ledger_data.get("meta", {})
    lines = ledger_data.get("lines", [])

    ws.append(["SafeXpress — Readable Supplier Ledger Report"])
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="0F172A")
    ws.append(
        [
            "Supplier Name:",
            meta.get("supplier_name") or ledger_data.get("vendor_name", ""),
            "Vendor Number:",
            meta.get("vendor_number") or "",
            "Period:",
            f"{meta.get('from_date', '')} to {meta.get('to_date', '')}".strip(" to"),
        ]
    )
    ws.append(
        [
            "Total Dr:",
            ledger_data.get("total_dr", 0.0),
            "Total Cr:",
            ledger_data.get("total_cr", 0.0),
            "Closing Balance:",
            ledger_data.get("closing_balance", ledger_data.get("total", 0.0)),
        ]
    )
    for col_i in (2, 4, 6):
        c = ws.cell(row=3, column=col_i)
        c.number_format = INDIAN_NUM_FMT
        c.font = Font(name="Calibri", size=11, bold=True)
    ws.append([])

    headers = [
        "Sr. No.",
        "Accounting Date",
        "Invoice Type",
        "Invoice Num",
        "Invoice Date",
        "Invoice Status",
        "Action",
        "Description",
        "Vendor Site",
        "Check Number",
        "Dr Val",
        "Cr Val",
        "Balance",
    ]
    ws.append(headers)
    hdr_row = ws.max_row
    _style_table_header(ws, hdr_row, len(headers))
    ws.row_dimensions[hdr_row].height = 26

    for idx, ln in enumerate(lines, start=1):
        ws.append(
            [
                idx,
                ln.get("accounting_date", ""),
                ln.get("invoice_type", ""),
                ln.get("invoice_number", ""),
                ln.get("invoice_date", ""),
                ln.get("invoice_status", ""),
                ln.get("action", ""),
                ln.get("description", ""),
                ln.get("vendor_site", ""),
                ln.get("check_number", ""),
                ln.get("dr_val"),
                ln.get("cr_val"),
                ln.get("balance_amount"),
            ]
        )
        rr = ws.max_row
        for c_idx in range(1, len(headers) + 1):
            c = ws.cell(row=rr, column=c_idx)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=10, color="0F172A")
            if c_idx == 1:
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx >= 11:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=(c_idx == 8))

    last_row = max(hdr_row, ws.max_row)
    ws.freeze_panes = f"A{hdr_row + 1}"
    ws.auto_filter.ref = f"A{hdr_row}:M{last_row}"

    widths = [8, 15, 14, 24, 14, 15, 14, 42, 12, 16, 16, 16, 18]
    for col_idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = w

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_payment_master_excel(bank_data: dict[str, Any]) -> bytes:
    """Export Payment Master Bank Ledger vouchers (e.g. Axis Bank Ltd ( Corporate Office )) to Excel."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Payment Master"

    ledger_name = bank_data.get("ledger_name") or "Axis Bank Ltd ( Corporate Office )"
    company = bank_data.get("company_name") or "TallyPrime Live"
    vouchers = bank_data.get("vouchers") or []

    ws["A1"] = f"PAYMENT MASTER — {ledger_name}"
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="1E3A8A")
    ws["A2"] = f"Company: {company} | Period: {bank_data.get('from_date') or 'All'} to {bank_data.get('to_date') or 'All'}"
    ws["A2"].font = Font(name="Calibri", size=10, color="475569")
    op_str = f"Opening Balance: {bank_data['opening_balance']:,.2f} | " if bank_data.get("opening_balance") is not None else ""
    ws["A3"] = (
        f"{op_str}"
        f"Total Debit (Receipts): {bank_data.get('total_debit', 0):,.2f} | "
        f"Total Credit (Payments): {bank_data.get('total_credit', 0):,.2f} | "
        f"Closing Balance: {bank_data.get('closing_balance', 0):,.2f}"
    )
    ws["A3"].font = Font(name="Calibri", size=10, bold=True, color="0F172A")

    hdr_row = 5
    headers = ["Sr. No.", "Date", "Voucher Type", "Vch No. / Site", "Particulars / Vendor", "Debit (Receipt)", "Credit (Payment)"]
    for c_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=hdr_row, column=c_idx, value=h)
        cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        cell.alignment = Alignment(horizontal="center" if c_idx == 1 else ("right" if c_idx >= 6 else "left"), vertical="center")
        cell.border = THIN_BORDER

    for idx, v in enumerate(vouchers, start=1):
        rr = hdr_row + idx
        ws.cell(row=rr, column=1, value=idx)
        ws.cell(row=rr, column=2, value=v.get("date") or "")
        ws.cell(row=rr, column=3, value=v.get("voucher_type") or "")
        ws.cell(row=rr, column=4, value=v.get("voucher_no") or "")
        ws.cell(row=rr, column=5, value=v.get("particulars") or "")
        ws.cell(row=rr, column=6, value=float(v["debit"]) if v.get("debit") is not None else 0.0)
        ws.cell(row=rr, column=7, value=float(v["credit"]) if v.get("credit") is not None else 0.0)
        for c_idx in range(1, 8):
            c = ws.cell(row=rr, column=c_idx)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=10, color="0F172A")
            if c_idx == 1:
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx >= 6:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center")

    last_row = max(hdr_row, ws.max_row)
    ws.freeze_panes = f"A{hdr_row + 1}"
    ws.auto_filter.ref = f"A{hdr_row}:G{last_row}"
    for col_idx, w in enumerate([10, 15, 16, 22, 42, 20, 20], start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = w

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _cf_month_key(date_str: str) -> str:
    import re as _re

    s = (date_str or "").strip()
    m = _re.match(r"^\d{1,2}[-/\s]([A-Za-z]{3})[-/\s](\d{2,4})$", s)
    if m:
        yr = f"20{m.group(2)}" if len(m.group(2)) == 2 else m.group(2)
        return f"{m.group(1).title()}-{yr}"
    m = _re.match(r"^(\d{4})-(\d{2})-\d{2}$", s)
    if m:
        months = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        mo = int(m.group(2))
        return f"{months[mo] if 1 <= mo <= 12 else m.group(2)}-{m.group(1)}"
    return "Unspecified"


def export_cashflow_excel(cf_data: dict[str, Any]) -> bytes:
    """Export Cashflow Report with 4 worksheets: Transactions, Monthwise, Vendorwise, Statewise."""
    wb = Workbook()
    vouchers = cf_data.get("vouchers") or []

    def _style_sheet(ws, headers, rows, num_cols, widths):
        for c_idx, h in enumerate(headers, start=1):
            c = ws.cell(row=1, column=c_idx, value=h)
            c.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            c.fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
            c.alignment = Alignment(horizontal="center" if c_idx == 1 else ("right" if c_idx in num_cols else "left"), vertical="center")
            c.border = THIN_BORDER
        for r_idx, r in enumerate(rows, start=2):
            for c_idx, val in enumerate(r, start=1):
                c = ws.cell(row=r_idx, column=c_idx, value=val)
                c.border = THIN_BORDER
                c.font = Font(name="Calibri", size=10, color="0F172A")
                if c_idx == 1:
                    c.alignment = Alignment(horizontal="center", vertical="center")
                elif c_idx in num_cols:
                    c.number_format = INDIAN_NUM_FMT
                    c.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    c.alignment = Alignment(horizontal="left", vertical="center")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, ws.max_row)}"
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w

    # 1. Transactions
    ws_tx = wb.active
    ws_tx.title = "Transactions"
    tx_rows = [
        [
            i,
            v.get("date") or "",
            _cf_month_key(v.get("date") or ""),
            v.get("source_ledger") or "",
            v.get("voucher_type") or "",
            v.get("particulars") or "",
            v.get("state") or "Unspecified",
            float(v.get("debit") or 0.0),
            float(v.get("credit") or 0.0),
        ]
        for i, v in enumerate(vouchers, start=1)
    ]
    _style_sheet(
        ws_tx,
        ["Sr. No.", "Date", "Month", "Source Ledger", "Voucher Type", "Vendor / Particulars", "State", "Debit (Inflow)", "Credit (Outflow)"],
        tx_rows,
        {8, 9},
        [8, 14, 12, 30, 15, 36, 16, 18, 18],
    )

    # 2. Monthwise
    by_month: dict[str, dict[str, Any]] = {}
    for v in vouchers:
        mk = _cf_month_key(v.get("date") or "")
        b = by_month.setdefault(mk, {"count": 0, "bank": 0.0, "tds_c": 0.0, "tds_q": 0.0, "dr": 0.0, "cr": 0.0})
        b["count"] += 1
        src = (v.get("source_ledger") or "").lower()
        cr = float(v.get("credit") or 0.0)
        dr = float(v.get("debit") or 0.0)
        b["dr"] += dr
        b["cr"] += cr
        if "194q" in src:
            b["tds_q"] += cr - dr
        elif "contractor" in src or "tds" in src:
            b["tds_c"] += cr - dr
        else:
            b["bank"] += cr - dr
    ws_m = wb.create_sheet("Monthwise")
    m_rows = [
        [i, mk, b["count"], round(b["bank"], 2), round(b["tds_c"], 2), round(b["tds_q"], 2), round(b["dr"], 2), round(b["cr"], 2), round(b["dr"] - b["cr"], 2)]
        for i, (mk, b) in enumerate(by_month.items(), start=1)
    ]
    _style_sheet(
        ws_m,
        ["Sr. No.", "Month", "Vouchers", "Axis Bank Net", "TDS Contractor", "TDS 194Q@0.10%", "Total Debit", "Total Credit", "Net Cashflow"],
        m_rows,
        {4, 5, 6, 7, 8, 9},
        [8, 14, 11, 18, 18, 18, 18, 18, 18],
    )

    # 3. Vendorwise
    by_vendor: dict[str, dict[str, Any]] = {}
    for v in vouchers:
        vn = (v.get("particulars") or "Unspecified").strip() or "Unspecified"
        b = by_vendor.setdefault(vn, {"state": v.get("state") or "Unspecified", "count": 0, "bank": 0.0, "tds_c": 0.0, "tds_q": 0.0, "dr": 0.0, "cr": 0.0})
        b["count"] += 1
        src = (v.get("source_ledger") or "").lower()
        cr = float(v.get("credit") or 0.0)
        dr = float(v.get("debit") or 0.0)
        b["dr"] += dr
        b["cr"] += cr
        if "194q" in src:
            b["tds_q"] += cr - dr
        elif "contractor" in src or "tds" in src:
            b["tds_c"] += cr - dr
        else:
            b["bank"] += cr - dr
    ws_v = wb.create_sheet("Vendorwise")
    v_rows = [
        [i, vn, round(b["bank"], 2), round(b["tds_c"], 2), round(b["tds_q"], 2), round(b["dr"], 2), round(b["cr"], 2)]
        for i, (vn, b) in enumerate(sorted(by_vendor.items(), key=lambda x: x[1]["cr"], reverse=True), start=1)
    ]
    _style_sheet(
        ws_v,
        ["Sr. No.", "Vendor / Particulars", "Axis Bank Net", "TDS Contractor", "TDS 194Q@0.10%", "Total Debit", "Total Credit"],
        v_rows,
        {3, 4, 5, 6, 7},
        [8, 40, 18, 18, 18, 18, 18],
    )

    # 4. Statewise
    by_state: dict[str, dict[str, Any]] = {}
    for v in vouchers:
        st = (v.get("state") or "Unspecified").strip() or "Unspecified"
        b = by_state.setdefault(st, {"bank": 0.0, "tds_c": 0.0, "tds_q": 0.0, "dr": 0.0, "cr": 0.0})
        src = (v.get("source_ledger") or "").lower()
        cr = float(v.get("credit") or 0.0)
        dr = float(v.get("debit") or 0.0)
        b["dr"] += dr
        b["cr"] += cr
        if "194q" in src:
            b["tds_q"] += cr - dr
        elif "contractor" in src or "tds" in src:
            b["tds_c"] += cr - dr
        else:
            b["bank"] += cr - dr
    ws_s = wb.create_sheet("Statewise")
    s_rows = [
        [i, st, round(b["bank"], 2), round(b["tds_c"], 2), round(b["tds_q"], 2), round(b["dr"], 2), round(b["cr"], 2), round(b["dr"] - b["cr"], 2)]
        for i, (st, b) in enumerate(sorted(by_state.items(), key=lambda x: x[1]["cr"], reverse=True), start=1)
    ]
    _style_sheet(
        ws_s,
        ["Sr. No.", "State", "Axis Bank Net", "TDS Contractor", "TDS 194Q@0.10%", "Total Debit", "Total Credit", "Net Cashflow"],
        s_rows,
        {3, 4, 5, 6, 7, 8},
        [8, 22, 18, 18, 18, 18, 18, 18],
    )

    # 5. Vendorwise + Monthly & 6. Statewise + Monthly (State -> City Pivot)
    month_order = list(by_month.keys())
    ws_vm = wb.create_sheet("Vendorwise + Monthly")
    vm_data: dict[str, dict[str, float]] = {}
    for v in vouchers:
        vn = (v.get("particulars") or "Unspecified").strip() or "Unspecified"
        mk = _cf_month_key(v.get("date") or "")
        amt = float(v.get("credit") or 0.0)
        vm_data.setdefault(vn, {})[mk] = vm_data.get(vn, {}).get(mk, 0.0) + amt
    vm_headers = ["Sr. No.", "Vendor / Particulars"] + month_order + ["Grand Total"]
    vm_rows = []
    for idx, (vn, mmap) in enumerate(sorted(vm_data.items(), key=lambda kv: sum(kv[1].values()), reverse=True), start=1):
        row = [idx, vn] + [round(mmap.get(mk, 0.0), 2) for mk in month_order] + [round(sum(mmap.values()), 2)]
        vm_rows.append(row)
    _style_sheet(
        ws_vm,
        vm_headers,
        vm_rows,
        set(range(3, len(vm_headers) + 1)),
        [8, 38] + [16] * (len(month_order) + 1),
    )

    ws_sm = wb.create_sheet("Statewise + Monthly")
    sm_headers = ["State", "City"] + month_order + ["Grand Total"]
    _style_sheet(ws_sm, sm_headers, [], set(range(3, len(sm_headers) + 1)), [22, 22] + [16] * (len(month_order) + 1))
    state_city_map: dict[str, dict[str, dict[str, float]]] = {}
    for v in vouchers:
        st = (v.get("state") or "Unspecified").strip() or "Unspecified"
        ct = (v.get("city") or v.get("voucher_no") or "General").strip() or "General"
        mk = _cf_month_key(v.get("date") or "")
        amt = float(v.get("credit") or 0.0)
        state_city_map.setdefault(st, {}).setdefault(ct, {})[mk] = state_city_map.get(st, {}).get(ct, {}).get(mk, 0.0) + amt

    sub_fill = PatternFill(start_color="64748B", end_color="64748B", fill_type="solid")
    sub_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    r_ptr = 2
    col_grand: dict[str, float] = {mk: 0.0 for mk in month_order}
    for st in sorted(state_city_map.keys()):
        cities = state_city_map[st]
        st_tot = {mk: 0.0 for mk in month_order}
        for c_idx, ct in enumerate(sorted(cities.keys())):
            cmap = cities[ct]
            ct_sum = sum(cmap.values())
            vals = [st if c_idx == 0 else "", ct] + [round(cmap.get(mk, 0.0), 2) if abs(cmap.get(mk, 0.0)) > 0.005 else None for mk in month_order] + [round(ct_sum, 2)]
            for k, val in enumerate(vals, start=1):
                cell = ws_sm.cell(row=r_ptr, column=k, value=val)
                cell.border = THIN_BORDER
                cell.font = Font(name="Calibri", size=10, color="0F172A")
                if k >= 3:
                    cell.number_format = INDIAN_NUM_FMT
                    cell.alignment = Alignment(horizontal="right", vertical="center")
            for mk in month_order:
                st_tot[mk] += cmap.get(mk, 0.0)
                col_grand[mk] += cmap.get(mk, 0.0)
            r_ptr += 1
        sub_vals = [f"{st} Total", ""] + [round(st_tot[mk], 2) if abs(st_tot[mk]) > 0.005 else None for mk in month_order] + [round(sum(st_tot.values()), 2)]
        for k, val in enumerate(sub_vals, start=1):
            cell = ws_sm.cell(row=r_ptr, column=k, value=val)
            cell.fill = sub_fill
            cell.font = sub_font
            cell.border = THIN_BORDER
            if k >= 3:
                cell.number_format = INDIAN_NUM_FMT
                cell.alignment = Alignment(horizontal="right", vertical="center")
        r_ptr += 1

    gt_vals = ["Grand Total", ""] + [round(col_grand[mk], 2) for mk in month_order] + [round(sum(col_grand.values()), 2)]
    for k, val in enumerate(gt_vals, start=1):
        cell = ws_sm.cell(row=r_ptr, column=k, value=val)
        cell.font = Font(name="Calibri", size=11, bold=True, color="0F172A")
        cell.fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
        cell.border = THIN_BORDER
        if k >= 3:
            cell.number_format = INDIAN_NUM_FMT
            cell.alignment = Alignment(horizontal="right", vertical="center")

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_sundry_creditors_excel(
    reconcile_rows: list[dict[str, Any]],
    assetmax_sections: dict[str, Any],
    vendor_master_list: list[dict[str, Any]],
) -> bytes:
    """Export all Sundry Creditors Report sections into a presentation-ready multi-sheet Excel workbook."""
    wb = Workbook()

    def _fill_sheet(ws, headers, data_rows, num_cols, widths):
        for c_idx, h in enumerate(headers, start=1):
            c = ws.cell(row=1, column=c_idx, value=h)
            c.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            c.fill = PatternFill(start_color="0F5132", end_color="0F5132", fill_type="solid")
            c.alignment = Alignment(horizontal="center" if c_idx == 1 else ("right" if c_idx in num_cols else "left"), vertical="center")
            c.border = THIN_BORDER
        for r_idx, row in enumerate(data_rows, start=2):
            for c_idx, val in enumerate(row, start=1):
                c = ws.cell(row=r_idx, column=c_idx, value=val)
                c.border = THIN_BORDER
                c.font = Font(name="Calibri", size=10, color="0F172A")
                if c_idx == 1:
                    c.alignment = Alignment(horizontal="center", vertical="center")
                elif c_idx in num_cols:
                    c.number_format = INDIAN_NUM_FMT
                    c.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    c.alignment = Alignment(horizontal="left", vertical="center")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, ws.max_row)}"
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w

    # 1. Vendor Master & Contacts
    ws_vm = wb.active
    ws_vm.title = "Vendor Master & Contacts"
    vm_rows = [
        [
            i,
            m.get("vendor_number") or "",
            m.get("vendor_name") or "",
            m.get("contact_person") or "",
            m.get("contact_no") or "",
            m.get("email_id") or "",
            m.get("gstin") or "",
            m.get("updated_at") or "",
        ]
        for i, m in enumerate(vendor_master_list, start=1)
    ]
    _fill_sheet(
        ws_vm,
        ["Sr. No.", "Vendor Number", "SafeXpress Vendor Name", "Contact Person", "Contact No.", "Email ID", "GSTIN", "Last Updated"],
        vm_rows,
        set(),
        [8, 16, 36, 22, 16, 28, 18, 22],
    )

    # 2. Non-Zero Closing Balance
    ws_nz = wb.create_sheet("Non-Zero Closing Balance")
    nz = assetmax_sections.get("nonzero") or []
    _fill_sheet(
        ws_nz,
        ["Serial No", "VENDOR_NAME", "AMWPL Balance"],
        [[i, x.get("vendor_name") or "", float(x.get("balance") or 0.0)] for i, x in enumerate(nz, start=1)],
        {3},
        [10, 42, 20],
    )

    # 3. Exact & Approx (±50)
    ws_ap = wb.create_sheet("Exact & Approx (+-50)")
    approx_rows = [
        r for r in reconcile_rows
        if r.get("safexpress_amount") is not None and r.get("assetmax_amount") is not None
        and r.get("difference") is not None and abs(float(r.get("difference"))) <= 50
    ]
    _fill_sheet(
        ws_ap,
        ["Sr. No.", "VENDOR_NAME", "SFX Balance", "AMWPL Balance", "Difference", "Type"],
        [
            [
                i,
                r.get("safexpress_vendor_name") or r.get("assetmax_vendor_name") or "",
                float(r.get("safexpress_amount") or 0.0),
                float(r.get("assetmax_amount") or 0.0),
                float(r.get("difference") or 0.0),
                "Exact Match" if abs(float(r.get("difference") or 0.0)) <= 0.005 else "Approx (±50)",
            ]
            for i, r in enumerate(approx_rows, start=1)
        ],
        {3, 4, 5},
        [8, 38, 18, 18, 16, 16],
    )

    # 4. Both Sides Zero
    ws_bz = wb.create_sheet("Both Sides Zero")
    bz_rows = [
        r for r in reconcile_rows
        if abs(float(r.get("safexpress_amount") or 0.0)) < 0.005 and abs(float(r.get("assetmax_amount") or 0.0)) < 0.005
    ]
    _fill_sheet(
        ws_bz,
        ["Sr. No.", "VENDOR NO.", "VENDOR_NAME", "SFX Balance", "AMWPL Balance", "Difference", "Remarks"],
        [
            [
                i,
                r.get("vendor_number") or "",
                r.get("safexpress_vendor_name") or r.get("assetmax_vendor_name") or "",
                float(r.get("safexpress_amount") or 0.0),
                float(r.get("assetmax_amount") or 0.0),
                0.0,
                r.get("remarks") or "Zero Balance",
            ]
            for i, r in enumerate(bz_rows, start=1)
        ],
        {4, 5, 6},
        [8, 14, 38, 16, 16, 16, 20],
    )

    # 5. Unmatched SafeXpress & 6. Unmatched Assetmax
    ws_usx = wb.create_sheet("Unmatched SafeXpress")
    usx = [r for r in reconcile_rows if r.get("safexpress_amount") is not None and r.get("assetmax_amount") is None]
    _fill_sheet(
        ws_usx,
        ["Sr. No.", "Vendor No.", "Vendor Name", "Amount"],
        [[i, r.get("vendor_number") or "", r.get("safexpress_vendor_name") or "", float(r.get("safexpress_amount") or 0.0)] for i, r in enumerate(usx, start=1)],
        {4},
        [8, 16, 40, 18],
    )

    ws_uam = wb.create_sheet("Unmatched Assetmax")
    uam = [r for r in reconcile_rows if r.get("assetmax_amount") is not None and r.get("safexpress_amount") is None]
    _fill_sheet(
        ws_uam,
        ["Sr. No.", "Vendor Name", "Amount"],
        [[i, r.get("assetmax_vendor_name") or "", float(r.get("assetmax_amount") or 0.0)] for i, r in enumerate(uam, start=1)],
        {3},
        [8, 42, 18],
    )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_vendor_statements_excel(statements: list[dict[str, Any]]) -> bytes:
    """Export Vendor Statements directory and balances as a formatted Excel workbook."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Vendor Statements"
    headers = ["Sr. No.", "Vendor Name", "File Format", "Source File", "Lines", "Total Debit", "Total Credit", "Closing Balance", "Uploaded At"]
    for c_idx, h in enumerate(headers, start=1):
        c = ws.cell(row=1, column=c_idx, value=h)
        c.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        c.fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        c.alignment = Alignment(horizontal="center" if c_idx in {1, 5} else ("right" if c_idx in {6, 7, 8} else "left"), vertical="center")
        c.border = THIN_BORDER
    for r_idx, st in enumerate(statements, start=2):
        vals = [
            r_idx - 1,
            st.get("vendor_name") or "",
            st.get("file_format") or "",
            st.get("filename") or "",
            int(st.get("line_count") or len(st.get("lines") or [])),
            float(st.get("total_debit") or 0.0),
            float(st.get("total_credit") or 0.0),
            float(st.get("closing_balance") or 0.0),
            st.get("uploaded_at") or "",
        ]
        for c_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=r_idx, column=c_idx, value=val)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=10, color="0F172A")
            if c_idx in {1, 5}:
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in {6, 7, 8}:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:I{max(1, ws.max_row)}"
    for i, w in enumerate([8, 34, 18, 28, 10, 18, 18, 18, 22], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_gstin_followup_excel(data: dict[str, Any]) -> bytes:
    """Generate a presentation-ready GSTIN mismatch / return filing follow-up workbook (.xlsx)."""
    from datetime import datetime

    wb = Workbook()
    ws = wb.active
    ws.title = "GST Follow-Up Notice"
    ws.views.sheetView[0].showGridLines = True

    gstin = (data.get("gstin") or "").strip().upper()
    suppliers = data.get("suppliers") or []
    supplier_name = ", ".join(suppliers) if suppliers else "Supplier"
    contacts = data.get("vendor_master_contacts") or []
    primary = contacts[0] if contacts else {}
    today_str = datetime.now().strftime("%d-%b-%Y")

    teal_fill = PatternFill(start_color="065F46", end_color="065F46", fill_type="solid")
    sub_fill = PatternFill(start_color="E0F2FE", end_color="E0F2FE", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    total_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    note_fill = PatternFill(start_color="FEF9C3", end_color="FEF9C3", fill_type="solid")
    label_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

    import re as _re

    # Row 1: Title Banner
    ws.merge_cells("A1:F1")
    ws["A1"] = "GST RETURN FILING & GSTR-2B MISMATCH FOLLOW-UP NOTICE"
    ws["A1"].fill = SX_TOP_FILL
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    # Rows 3-5: Single Clean Vendor Details Block (no duplicates, no contact details)
    clean_return_status = _re.sub(r"\s*\(\d+\s*doc\(s\)\)", "", (data.get("return_status") or "—")).strip()
    meta_rows = [
        ("Supplier Name", supplier_name, "Report Date", today_str),
        ("GSTIN", gstin or "—", "Registered State", f"{data.get('state_name') or '—'} ({data.get('state_code') or '—'})"),
        ("PAN / Entity Type", f"{data.get('pan') or '—'} ({data.get('entity_type') or '—'})", "Return Status (GSTR-2B)", clean_return_status),
    ]
    for idx, (l1, v1, l2, v2) in enumerate(meta_rows, start=3):
        ws.merge_cells(start_row=idx, start_column=1, end_row=idx, end_column=2)
        ws.merge_cells(start_row=idx, start_column=5, end_row=idx, end_column=6)
        c_l1 = ws.cell(row=idx, column=1, value=l1)
        c_v1 = ws.cell(row=idx, column=3, value=v1)
        c_l2 = ws.cell(row=idx, column=4, value=l2)
        c_v2 = ws.cell(row=idx, column=5, value=v2)
        for lc in (c_l1, c_l2):
            lc.fill = label_fill
            lc.font = Font(name="Calibri", size=10, bold=True, color="334155")
            lc.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        c_v1.font = Font(name="Calibri", size=10, bold=(idx == 3), color="0F172A")
        c_v1.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
        is_status_alert = idx == 5 and (data.get("not_filed_count", 0) > 0)
        c_v2.font = Font(name="Calibri", size=10, bold=(idx == 5), color="B91C1C" if is_status_alert else "0F172A")
        c_v2.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
        for col_i in range(1, 7):
            ws.cell(row=idx, column=col_i).border = THIN_BORDER
        ws.row_dimensions[idx].height = 24

    # Row 7: Invoice Table Header
    hdr_row = 7
    headers = ["Sr.", "Invoice No.", "Date", "GSTR-2B Category", "Taxable (₹)", "GST (₹)"]
    for c_idx, h in enumerate(headers, start=1):
        c = ws.cell(row=hdr_row, column=c_idx, value=h)
        c.fill = teal_fill
        c.font = HEADER_WHITE_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = THIN_BORDER
    ws.row_dimensions[hdr_row].height = 26

    docs = data.get("docs") or []
    start_row = hdr_row + 1
    for i, doc in enumerate(docs, start=1):
        rr = hdr_row + i
        fill = zebra_fill if i % 2 == 0 else None
        vals = [
            i,
            doc.get("invoice_no") or "—",
            doc.get("invoice_date") or "—",
            doc.get("sub_category") or doc.get("category") or "—",
            float(doc.get("taxable_value") or 0.0),
            float(doc.get("gst_amt") or 0.0),
        ]
        for c_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=rr, column=c_idx, value=val)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=10, color="0F172A")
            if fill:
                c.fill = fill
            if c_idx == 1:
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in {2, 3}:
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            elif c_idx == 4:
                c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            else:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
        ws.row_dimensions[rr].height = 22

    # Total Row
    tot_row = start_row + len(docs)
    if not docs:
        ws.merge_cells(start_row=tot_row, start_column=1, end_row=tot_row, end_column=6)
        c = ws.cell(row=tot_row, column=1, value="No mismatch / pending invoices found for this GSTIN.")
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.font = Font(name="Calibri", size=10, italic=True, color="64748B")
        for c_idx in range(1, 7):
            ws.cell(row=tot_row, column=c_idx).border = THIN_BORDER
    else:
        ws.merge_cells(start_row=tot_row, start_column=1, end_row=tot_row, end_column=4)
        lbl = ws.cell(row=tot_row, column=1, value=f"TOTAL ({len(docs)} Invoice(s))")
        lbl.font = Font(name="Calibri", size=10.5, bold=True, color="0F172A")
        lbl.alignment = Alignment(horizontal="right", vertical="center")
        c_tax = ws.cell(row=tot_row, column=5, value=f"=SUM(E{start_row}:E{tot_row - 1})")
        c_gst = ws.cell(row=tot_row, column=6, value=f"=SUM(F{start_row}:F{tot_row - 1})")
        for cc in (c_tax, c_gst):
            cc.font = Font(name="Calibri", size=10.5, bold=True, color="0F172A")
            cc.number_format = INDIAN_NUM_FMT
            cc.alignment = Alignment(horizontal="right", vertical="center")
        for c_idx in range(1, 7):
            cell = ws.cell(row=tot_row, column=c_idx)
            cell.fill = total_fill
            cell.border = TOTAL_BORDER
        ws.row_dimensions[tot_row].height = 24

    # Follow-up Action Note
    note_row = tot_row + 2
    ws.merge_cells(start_row=note_row, start_column=1, end_row=note_row, end_column=6)
    nc = ws.cell(
        row=note_row,
        column=1,
        value="Action Requested: Kindly file / rectify the above invoice(s) in your GSTR-1 return at the earliest so that the Input Tax Credit (ITC) reflects in our GSTR-2B, and share the filing confirmation.",
    )
    nc.fill = note_fill
    nc.font = Font(name="Calibri", size=10, bold=False, color="713F12")
    nc.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
    for c_idx in range(1, 7):
        ws.cell(row=note_row, column=c_idx).border = THIN_BORDER
    ws.row_dimensions[note_row].height = 34

    for i, w in enumerate([7, 22, 16, 36, 18, 18], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_cashflow_presentation_excel(cf_data: dict[str, Any], tab: str = "vendor-monthly") -> bytes:
    """Export a single Cashflow popup view as a modern executive presentation Excel workbook with chart."""
    from datetime import datetime
    from openpyxl import load_workbook
    from openpyxl.chart import BarChart, Reference

    tab_map = {
        "pagewise": ("Transactions", "Pagewise Transactions", "Cashflow_Transactions"),
        "monthwise": ("Monthwise", "Monthwise Cashflow Summary", "Cashflow_Monthwise"),
        "vendorwise": ("Vendorwise", "Vendorwise Cashflow Summary", "Cashflow_Vendorwise"),
        "statewise": ("Statewise", "Statewise Cashflow Summary", "Cashflow_Statewise"),
        "vendor-monthly": ("Vendorwise + Monthly", "Vendorwise + Monthly Pivot", "Cashflow_Vendorwise_Monthly_Pivot"),
        "state-monthly": ("Statewise + Monthly", "Statewise + Monthly (State → City Pivot)", "Cashflow_Statewise_Monthly_Pivot"),
    }
    src_sheet_name, title_label, _ = tab_map.get(tab, tab_map["vendor-monthly"])

    # Build base workbook and read rows from the target sheet
    base_bytes = export_cashflow_excel(cf_data)
    base_wb = load_workbook(io.BytesIO(base_bytes))
    src_ws = base_wb[src_sheet_name] if src_sheet_name in base_wb.sheetnames else base_wb.active

    all_rows = [list(r) for r in src_ws.iter_rows(values_only=True)]
    headers = all_rows[0] if all_rows else []
    data_rows = all_rows[1:] if len(all_rows) > 1 else []
    col_count = max(1, len(headers))

    wb = Workbook()
    ws = wb.active
    ws.title = src_sheet_name[:31]
    ws.views.sheetView[0].showGridLines = True

    teal_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
    sub_fill = PatternFill(start_color="E0F2FE", end_color="E0F2FE", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    subtotal_fill = PatternFill(start_color="475569", end_color="475569", fill_type="solid")
    total_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")

    # Row 1: Executive Title Banner
    last_col_letter = get_column_letter(col_count)
    ws.merge_cells(f"A1:{last_col_letter}1")
    ws["A1"] = f"CASHFLOW REPORT — {title_label.upper()}"
    ws["A1"].fill = SX_TOP_FILL
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    # Row 2: Subtitle
    from_dt = cf_data.get("from_date") or "All"
    to_dt = cf_data.get("to_date") or "All"
    today_str = datetime.now().strftime("%d-%b-%Y")
    ws.merge_cells(f"A2:{last_col_letter}2")
    ws["A2"] = f"Period: {from_dt} to {to_dt}   |   Records: {len(data_rows)}   |   Generated: {today_str}"
    ws["A2"].fill = sub_fill
    ws["A2"].font = Font(name="Calibri", size=10.5, bold=True, color="0F172A")
    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 20

    # Row 4: Table Headers
    hdr_row = 4
    for c_idx, h in enumerate(headers, start=1):
        c = ws.cell(row=hdr_row, column=c_idx, value=h)
        c.fill = teal_fill
        c.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = THIN_BORDER
    ws.row_dimensions[hdr_row].height = 26

    # Data rows
    first_data_row = hdr_row + 1
    for i, r_vals in enumerate(data_rows):
        rr = first_data_row + i
        first_txt = str(r_vals[0] or "")
        is_subtotal = tab == "state-monthly" and first_txt.endswith(" Total") and first_txt != "Grand Total"
        is_grand = tab == "state-monthly" and first_txt == "Grand Total"
        for c_idx, val in enumerate(r_vals, start=1):
            c = ws.cell(row=rr, column=c_idx, value=val)
            c.border = TOTAL_BORDER if is_grand else THIN_BORDER
            if is_grand:
                c.fill = total_fill
                c.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
            elif is_subtotal:
                c.fill = subtotal_fill
                c.font = Font(name="Calibri", size=9.5, bold=True, color="FFFFFF")
            else:
                if i % 2 == 1:
                    c.fill = zebra_fill
                c.font = Font(name="Calibri", size=9.5, color="0F172A")

            if isinstance(val, (int, float)) and c_idx >= (3 if tab in {"vendor-monthly", "state-monthly", "monthwise", "vendorwise", "statewise"} else 6):
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif c_idx == 1 and str(headers[0] or "").lower().startswith("sr"):
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws.row_dimensions[rr].height = 19

    # Grand Total row with SUM formulas for non-state-monthly views
    last_data_row = first_data_row + len(data_rows) - 1
    if data_rows and tab != "state-monthly":
        tot_row = last_data_row + 1
        numeric_start = 3 if tab in {"monthwise", "vendorwise", "statewise", "vendor-monthly"} else 6
        if numeric_start > 1:
            ws.merge_cells(start_row=tot_row, start_column=1, end_row=tot_row, end_column=numeric_start - 1)
        lbl = ws.cell(row=tot_row, column=1, value="GRAND TOTAL")
        lbl.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
        lbl.alignment = Alignment(horizontal="right", vertical="center")
        for c_idx in range(numeric_start, col_count + 1):
            col_l = get_column_letter(c_idx)
            cell = ws.cell(row=tot_row, column=c_idx, value=f"=SUM({col_l}{first_data_row}:{col_l}{last_data_row})")
            cell.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
            cell.number_format = INDIAN_NUM_FMT
            cell.alignment = Alignment(horizontal="right", vertical="center")
        for c_idx in range(1, col_count + 1):
            c = ws.cell(row=tot_row, column=c_idx)
            c.fill = total_fill
            c.border = TOTAL_BORDER
        ws.row_dimensions[tot_row].height = 22
        chart_anchor_row = tot_row + 2
    else:
        chart_anchor_row = last_data_row + 2

    # Modern Bar Chart for Executive Presentation
    if data_rows and tab in {"monthwise", "vendorwise", "statewise", "vendor-monthly"}:
        chart = BarChart()
        chart.type = "col"
        chart.style = 10
        chart.title = f"{title_label} (Top {min(12, len(data_rows))})"
        chart.y_axis.title = "Amount (₹)"
        chart.height = 10.5
        chart.width = 24
        chart.legend = None
        chart_end_row = first_data_row + min(12, len(data_rows)) - 1
        val_col = col_count if tab == "vendor-monthly" else (7 if tab in {"monthwise", "vendorwise", "statewise"} else col_count)
        if tab == "monthwise":
            val_col = 7  # Total Credit
        elif tab in {"vendorwise", "statewise"}:
            val_col = 7  # Total Credit
        data_ref = Reference(ws, min_col=val_col, min_row=hdr_row, max_row=chart_end_row)
        cats_ref = Reference(ws, min_col=2, min_row=first_data_row, max_row=chart_end_row)
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        ws.add_chart(chart, f"A{chart_anchor_row}")

    # Auto-fit column widths
    for c_idx in range(1, col_count + 1):
        h_text = str(headers[c_idx - 1] or "")
        if c_idx == 1 and h_text.lower().startswith("sr"):
            ws.column_dimensions[get_column_letter(c_idx)].width = 7
        elif c_idx == 2 and tab in {"vendorwise", "vendor-monthly"}:
            ws.column_dimensions[get_column_letter(c_idx)].width = 34
        elif tab == "state-monthly" and c_idx in {1, 2}:
            ws.column_dimensions[get_column_letter(c_idx)].width = 22
        else:
            ws.column_dimensions[get_column_letter(c_idx)].width = max(13, min(20, len(h_text) + 4))

    ws.freeze_panes = f"C{first_data_row}" if col_count >= 3 else f"A{first_data_row}"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_consolidated_presentation_excel(
    reconcile_rows: list[dict[str, Any]] | None = None,
    cashflow_data: dict[str, Any] | None = None,
    gst_data: dict[str, Any] | None = None,
    gst_followups: dict[str, Any] | None = None,
    vendor_master_list: list[dict[str, Any]] | None = None,
    statements_count: int = 0,
) -> bytes:
    """Generate a single modern boardroom-ready Consolidated Executive Presentation Excel workbook."""
    import re as _re
    from datetime import datetime
    from openpyxl.chart import BarChart, Reference

    wb = Workbook()
    today_str = datetime.now().strftime("%d-%b-%Y %I:%M %p")
    reconcile_rows = reconcile_rows or []
    sx_rows = [r for r in reconcile_rows if (r.get("safexpress_vendor_name") or "").strip()]
    vendor_master_list = vendor_master_list or []
    gst_rows = (gst_data or {}).get("rows") or []
    gst_followups = gst_followups or {}

    navy_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    indigo_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    teal_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
    sub_fill = PatternFill(start_color="E0F2FE", end_color="E0F2FE", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    total_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    kpi_blue = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")
    kpi_green = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
    kpi_amber = PatternFill(start_color="FFFBEB", end_color="FFFBEB", fill_type="solid")
    kpi_red = PatternFill(start_color="FEF2F2", end_color="FEF2F2", fill_type="solid")
    matched_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    disputed_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")

    sfx_total = round(sum(float(r.get("safexpress_amount") or 0.0) for r in sx_rows), 2)
    am_total = round(sum(float(r.get("assetmax_amount") or 0.0) for r in sx_rows), 2)
    diff_total = round(sfx_total - am_total, 2)
    matched_cnt = sum(1 for r in sx_rows if (r.get("remarks") or "").strip().lower() == "matched" or abs(float(r.get("difference") or 0.0)) < 0.01)
    disputed_cnt = len(sx_rows) - matched_cnt

    cf_vouchers = (cashflow_data or {}).get("vouchers") or []
    cf_total_cr = round(sum(float(v.get("credit") or 0.0) for v in cf_vouchers), 2)
    gst_total_amt = round(
        sum(float(r.get("igst_amt") or 0.0) + float(r.get("cgst_amt") or 0.0) + float(r.get("sgst_amt") or 0.0) for r in gst_rows),
        2,
    )

    # Sheet 1: Executive Summary Dashboard
    ws = wb.active
    ws.title = "Executive Summary"
    ws.views.sheetView[0].showGridLines = False

    ws.merge_cells("A1:H1")
    ws["A1"] = "VENDOR MANAGEMENT SYSTEM (VMS) — CONSOLIDATED EXECUTIVE PRESENTATION"
    ws["A1"].fill = navy_fill
    ws["A1"].font = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 36

    ws.merge_cells("A2:H2")
    ws["A2"] = f"SafeXpress Oracle vs Assetmax TallyPrime   |   Cashflow & GST Mismatch Overview   |   Generated: {today_str}"
    ws["A2"].fill = sub_fill
    ws["A2"].font = Font(name="Calibri", size=10.5, bold=True, color="0F172A")
    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 22

    def _kpi_card(r_top: int, c_start: int, c_end: int, label: str, value: Any, sub: str, fill: Any, num_fmt: str | None = None, val_color: str = "0F172A") -> None:
        ws.merge_cells(start_row=r_top, start_column=c_start, end_row=r_top, end_column=c_end)
        ws.merge_cells(start_row=r_top + 1, start_column=c_start, end_row=r_top + 1, end_column=c_end)
        ws.merge_cells(start_row=r_top + 2, start_column=c_start, end_row=r_top + 2, end_column=c_end)
        cl = ws.cell(row=r_top, column=c_start, value=label.upper())
        cl.font = Font(name="Calibri", size=9.5, bold=True, color="475569")
        cl.alignment = Alignment(horizontal="center", vertical="center")
        cv = ws.cell(row=r_top + 1, column=c_start, value=value)
        cv.font = Font(name="Calibri", size=15, bold=True, color=val_color)
        cv.alignment = Alignment(horizontal="center", vertical="center")
        if num_fmt:
            cv.number_format = num_fmt
        cs = ws.cell(row=r_top + 2, column=c_start, value=sub)
        cs.font = Font(name="Calibri", size=9, italic=True, color="64748B")
        cs.alignment = Alignment(horizontal="center", vertical="center")
        for rr in range(r_top, r_top + 3):
            for cc in range(c_start, c_end + 1):
                cell = ws.cell(row=rr, column=cc)
                cell.fill = fill
                cell.border = THIN_BORDER

    ws.row_dimensions[4].height = 18
    ws.row_dimensions[5].height = 28
    ws.row_dimensions[6].height = 16
    _kpi_card(4, 1, 2, "SafeXpress Outstanding", sfx_total, f"{len(sx_rows)} SafeXpress Vendor(s)", kpi_blue, INDIAN_NUM_FMT, "1E3A8A")
    _kpi_card(4, 3, 4, "Assetmax Outstanding", am_total, "TallyPrime Closing Balance", kpi_green, INDIAN_NUM_FMT, "065F46")
    _kpi_card(4, 5, 6, "Net Difference", diff_total, "SFX Balance − AMWPL Balance", kpi_amber, INDIAN_NUM_FMT, "92400E")
    _kpi_card(4, 7, 8, "Matched / Disputed", f"{matched_cnt} / {disputed_cnt}", "By SafeXpress Vendor Count", kpi_blue, None, "0F172A")

    ws.row_dimensions[8].height = 18
    ws.row_dimensions[9].height = 28
    ws.row_dimensions[10].height = 16
    _kpi_card(8, 1, 2, "Cashflow Total Outflow", cf_total_cr, f"{len(cf_vouchers)} Voucher(s)", kpi_green, INDIAN_NUM_FMT, "065F46")
    _kpi_card(8, 3, 4, "GST Mismatch (Total GST)", gst_total_amt, f"{len(gst_rows)} Mismatch Doc(s)", kpi_red, INDIAN_NUM_FMT, "991B1B")
    _kpi_card(8, 5, 6, "Vendor Master Contacts", len(vendor_master_list), "Saved Contacts & GSTINs", kpi_blue, None, "1E3A8A")
    _kpi_card(8, 7, 8, "Vendor Statements", statements_count, "Uploaded PDF / Excel Files", kpi_amber, None, "92400E")

    ws.merge_cells("A12:D12")
    ws["A12"] = "RECONCILIATION STATUS BREAKDOWN (SAFEXPRESS SCOPED)"
    ws["A12"].fill = teal_fill
    ws["A12"].font = Font(name="Calibri", size=10.5, bold=True, color="FFFFFF")
    ws["A12"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[12].height = 24

    for ci, h in enumerate(["Status / Remarks", "Vendors", "SFX Balance (₹)", "AMWPL Balance (₹)"], start=1):
        c = ws.cell(row=13, column=ci, value=h)
        c.fill = indigo_fill
        c.font = HEADER_WHITE_FONT
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER

    status_buckets: dict[str, list[float]] = {}
    for r in sx_rows:
        st = (r.get("remarks") or r.get("match_status") or "Other").strip() or "Other"
        b = status_buckets.setdefault(st, [0, 0.0, 0.0])
        b[0] += 1
        b[1] += float(r.get("safexpress_amount") or 0.0)
        b[2] += float(r.get("assetmax_amount") or 0.0)

    rr = 14
    for st, (cnt, s_amt, a_amt) in sorted(status_buckets.items(), key=lambda x: x[1][1], reverse=True):
        ws.cell(row=rr, column=1, value=st).alignment = Alignment(horizontal="left", vertical="center")
        ws.cell(row=rr, column=2, value=cnt).alignment = Alignment(horizontal="center", vertical="center")
        cs = ws.cell(row=rr, column=3, value=round(s_amt, 2))
        ca = ws.cell(row=rr, column=4, value=round(a_amt, 2))
        cs.number_format = INDIAN_NUM_FMT
        ca.number_format = INDIAN_NUM_FMT
        cs.alignment = Alignment(horizontal="right", vertical="center")
        ca.alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 5):
            cell = ws.cell(row=rr, column=ci)
            cell.border = THIN_BORDER
            cell.font = Font(name="Calibri", size=10, color="0F172A")
            if rr % 2 == 1:
                cell.fill = zebra_fill
        rr += 1

    if status_buckets:
        ch = BarChart()
        ch.type = "col"
        ch.style = 10
        ch.title = "SafeXpress vs Assetmax by Status (₹)"
        ch.y_axis.title = "Amount (₹)"
        ch.height = 10.5
        ch.width = 18
        data_ref = Reference(ws, min_col=3, max_col=4, min_row=13, max_row=rr - 1)
        cats_ref = Reference(ws, min_col=1, min_row=14, max_row=rr - 1)
        ch.add_data(data_ref, titles_from_data=True)
        ch.set_categories(cats_ref)
        ws.add_chart(ch, "E12")

    for i, w in enumerate([26, 12, 19, 19, 16, 16, 16, 16], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1

    # Sheet 2: SafeXpress Reconciliation
    ws_rec = wb.create_sheet("SafeXpress Reconciliation")
    ws_rec.views.sheetView[0].showGridLines = True
    ws_rec.merge_cells("A1:G1")
    ws_rec["A1"] = "SAFEXPRESS ORACLE vs ASSETMAX TALLYPRIME — RECONCILIATION REPORT"
    ws_rec["A1"].fill = indigo_fill
    ws_rec["A1"].font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
    ws_rec["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws_rec.row_dimensions[1].height = 28

    rec_headers = ["Vendor No.", "Vendor Name", "SFX Balance (₹)", "AMWPL Balance (₹)", "Difference (₹)", "Remarks", "Narration / Remarks1"]
    for ci, h in enumerate(rec_headers, start=1):
        c = ws_rec.cell(row=3, column=ci, value=h)
        c.fill = teal_fill
        c.font = HEADER_WHITE_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = THIN_BORDER
    ws_rec.row_dimensions[3].height = 24

    date_pref = _re.compile(r"^\[\d{8}\]\s*")
    for i, r in enumerate(sx_rows, start=4):
        raw_rem1 = str(r.get("remarks1") or "")
        clean_rem1 = date_pref.sub("", raw_rem1).strip()
        rem = (r.get("remarks") or r.get("match_status") or "").strip()
        vals = [
            r.get("vendor_number") or "",
            r.get("safexpress_vendor_name") or r.get("assetmax_vendor_name") or "",
            round(float(r.get("safexpress_amount") or 0.0), 2),
            round(float(r.get("assetmax_amount") or 0.0), 2),
            round(float(r.get("difference") or 0.0), 2),
            rem,
            clean_rem1,
        ]
        for ci, val in enumerate(vals, start=1):
            c = ws_rec.cell(row=i, column=ci, value=val)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=9.5, color="0F172A")
            if ci in {3, 4, 5}:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif ci == 6:
                c.alignment = Alignment(horizontal="center", vertical="center")
                c.fill = matched_fill if rem.lower() == "matched" else disputed_fill
                c.font = Font(name="Calibri", size=9.5, bold=True, color="065F46" if rem.lower() == "matched" else "92400E")
            elif ci == 1:
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            if ci != 6 and i % 2 == 1:
                c.fill = zebra_fill
        ws_rec.row_dimensions[i].height = 20

    if sx_rows:
        tr = 4 + len(sx_rows)
        ws_rec.merge_cells(start_row=tr, start_column=1, end_row=tr, end_column=2)
        ws_rec.cell(row=tr, column=1, value=f"GRAND TOTAL ({len(sx_rows)} Vendors)").alignment = Alignment(horizontal="right", vertical="center")
        ws_rec.cell(row=tr, column=3, value=f"=SUM(C4:C{tr - 1})").number_format = INDIAN_NUM_FMT
        ws_rec.cell(row=tr, column=4, value=f"=SUM(D4:D{tr - 1})").number_format = INDIAN_NUM_FMT
        ws_rec.cell(row=tr, column=5, value=f"=SUM(E4:E{tr - 1})").number_format = INDIAN_NUM_FMT
        for ci in range(1, 8):
            cell = ws_rec.cell(row=tr, column=ci)
            cell.fill = total_fill
            cell.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
            cell.border = TOTAL_BORDER
            if ci in {3, 4, 5}:
                cell.alignment = Alignment(horizontal="right", vertical="center")
        ws_rec.row_dimensions[tr].height = 23

    ws_rec.freeze_panes = "A4"
    ws_rec.auto_filter.ref = f"A3:G{max(3, ws_rec.max_row)}"
    for i, w in enumerate([12, 36, 18, 18, 18, 16, 40], start=1):
        ws_rec.column_dimensions[get_column_letter(i)].width = w
    ws_rec.page_setup.orientation = ws_rec.ORIENTATION_LANDSCAPE
    ws_rec.sheet_properties.pageSetUpPr.fitToPage = True
    ws_rec.page_setup.fitToWidth = 1
    ws_rec.page_setup.fitToHeight = 0

    # Sheet 3: GST Mismatch Summary (if uploaded)
    if gst_rows:
        ws_gst = wb.create_sheet("GST Mismatch Summary")
        ws_gst.views.sheetView[0].showGridLines = True
        ws_gst.merge_cells("A1:H1")
        ws_gst["A1"] = "VENDOR-WISE GST MISMATCH SUMMARY & FOLLOW-UP"
        ws_gst["A1"].fill = indigo_fill
        ws_gst["A1"].font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
        ws_gst["A1"].alignment = Alignment(horizontal="center", vertical="center")
        ws_gst.row_dimensions[1].height = 28

        g_hdrs = ["Sr.", "Supplier Name", "GSTIN", "Docs", "Taxable (₹)", "Total GST (₹)", "Follow-up Status", "Follow-up Remarks"]
        for ci, h in enumerate(g_hdrs, start=1):
            c = ws_gst.cell(row=3, column=ci, value=h)
            c.fill = teal_fill
            c.font = HEADER_WHITE_FONT
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = THIN_BORDER

        grouped: dict[str, dict[str, Any]] = {}
        for r in gst_rows:
            sn = (r.get("supplier_name") or "Unknown").strip()
            gg = (r.get("supplier_gstin") or "").strip().upper()
            k = f"{sn.lower()}|{gg}"
            b = grouped.setdefault(k, {"name": sn, "gstin": gg, "cnt": 0, "tax": 0.0, "gst": 0.0})
            b["cnt"] += 1
            b["tax"] += float(r.get("taxable_value") or 0.0)
            b["gst"] += float(r.get("igst_amt") or 0.0) + float(r.get("cgst_amt") or 0.0) + float(r.get("sgst_amt") or 0.0)

        gi = 4
        for idx, (k, b) in enumerate(sorted(grouped.items(), key=lambda x: x[1]["gst"], reverse=True), start=1):
            fu = gst_followups.get(k) or {}
            vals = [idx, b["name"], b["gstin"], b["cnt"], round(b["tax"], 2), round(b["gst"], 2), fu.get("status") or "Pending Follow-up", fu.get("remarks") or ""]
            for ci, val in enumerate(vals, start=1):
                c = ws_gst.cell(row=gi, column=ci, value=val)
                c.border = THIN_BORDER
                c.font = Font(name="Calibri", size=9.5, color="0F172A")
                if ci in {5, 6}:
                    c.number_format = INDIAN_NUM_FMT
                    c.alignment = Alignment(horizontal="right", vertical="center")
                elif ci in {1, 4, 7}:
                    c.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                if gi % 2 == 1:
                    c.fill = zebra_fill
            gi += 1

        ws_gst.merge_cells(start_row=gi, start_column=1, end_row=gi, end_column=3)
        ws_gst.cell(row=gi, column=1, value="GRAND TOTAL").alignment = Alignment(horizontal="right", vertical="center")
        ws_gst.cell(row=gi, column=4, value=f"=SUM(D4:D{gi - 1})").alignment = Alignment(horizontal="center", vertical="center")
        ws_gst.cell(row=gi, column=5, value=f"=SUM(E4:E{gi - 1})").number_format = INDIAN_NUM_FMT
        ws_gst.cell(row=gi, column=6, value=f"=SUM(F4:F{gi - 1})").number_format = INDIAN_NUM_FMT
        for ci in range(1, 9):
            c = ws_gst.cell(row=gi, column=ci)
            c.fill = total_fill
            c.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
            c.border = TOTAL_BORDER
        ws_gst.freeze_panes = "A4"
        for i, w in enumerate([6, 32, 19, 8, 17, 17, 22, 34], start=1):
            ws_gst.column_dimensions[get_column_letter(i)].width = w
        ws_gst.page_setup.orientation = ws_gst.ORIENTATION_LANDSCAPE
        ws_gst.sheet_properties.pageSetUpPr.fitToPage = True
        ws_gst.page_setup.fitToWidth = 1
        ws_gst.page_setup.fitToHeight = 0

    # Sheet 4: Cashflow Monthwise (if fetched)
    if cf_vouchers:
        from copy import copy as _copy
        from openpyxl import load_workbook as _lwb
        cf_bytes = export_cashflow_presentation_excel(cashflow_data, tab="monthwise")
        cf_wb = _lwb(io.BytesIO(cf_bytes))
        src_ws = cf_wb.active
        ws_cf = wb.create_sheet("Cashflow Monthwise")
        for r_i, row in enumerate(src_ws.iter_rows(values_only=False), start=1):
            for c_i, sc in enumerate(row, start=1):
                dc = ws_cf.cell(row=r_i, column=c_i, value=sc.value)
                if sc.has_style:
                    dc.font = _copy(sc.font)
                    dc.fill = _copy(sc.fill)
                    dc.border = _copy(sc.border)
                    dc.alignment = _copy(sc.alignment)
                    dc.number_format = sc.number_format
        for col_l, dim in src_ws.column_dimensions.items():
            ws_cf.column_dimensions[col_l].width = dim.width
        ws_cf.page_setup.orientation = ws_cf.ORIENTATION_LANDSCAPE
        ws_cf.sheet_properties.pageSetUpPr.fitToPage = True
        ws_cf.page_setup.fitToWidth = 1
        ws_cf.page_setup.fitToHeight = 0

    # Sheet 5: Vendor Master & Contacts
    if vendor_master_list:
        ws_vm = wb.create_sheet("Vendor Master & Contacts")
        ws_vm.views.sheetView[0].showGridLines = True
        vm_hdrs = ["Sr.", "Vendor No.", "Vendor Name", "Contact Person", "Contact No.", "Email ID", "GSTIN", "Concern Person", "Concern Mobile", "Concern Email"]
        for ci, h in enumerate(vm_hdrs, start=1):
            c = ws_vm.cell(row=1, column=ci, value=h)
            c.fill = teal_fill
            c.font = HEADER_WHITE_FONT
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = THIN_BORDER
        for idx, m in enumerate(vendor_master_list, start=1):
            vals = [
                idx,
                m.get("vendor_number") or "",
                m.get("vendor_name") or "",
                m.get("contact_person") or "",
                m.get("contact_no") or "",
                m.get("email_id") or "",
                m.get("gstin") or "",
                m.get("concern_person") or "",
                m.get("concern_mobile") or "",
                m.get("concern_email") or "",
            ]
            for ci, val in enumerate(vals, start=1):
                c = ws_vm.cell(row=idx + 1, column=ci, value=val)
                c.border = THIN_BORDER
                c.font = Font(name="Calibri", size=9.5, color="0F172A")
                if idx % 2 == 0:
                    c.fill = zebra_fill
        ws_vm.freeze_panes = "A2"
        ws_vm.auto_filter.ref = f"A1:J{max(1, ws_vm.max_row)}"
        for i, w in enumerate([6, 12, 34, 20, 15, 28, 19, 20, 15, 26], start=1):
            ws_vm.column_dimensions[get_column_letter(i)].width = w

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_cashflow_combined_presentation_excel(cf_data: dict[str, Any]) -> bytes:
    """Export ONE combined modern FY 2026-27 Cashflow Presentation Excel workbook with:
    - Executive Dashboard (KPI cards + Monthwise & Top Vendors charts)
    - Pagewise Transactions, Monthwise, Vendorwise, Statewise
    - Vendorwise + Monthly & Statewise + Monthly (single-sheet State -> City pivot)
    - Separate Monthly Vendor sheets for each active month in FY 2026-27
    """
    from copy import copy as _copy
    from datetime import datetime
    from openpyxl import load_workbook
    from openpyxl.chart import BarChart, Reference

    vouchers = cf_data.get("vouchers") or []
    wb = Workbook()
    today_str = datetime.now().strftime("%d-%b-%Y %I:%M %p")
    from_dt = cf_data.get("from_date") or "2026-04-01"
    to_dt = cf_data.get("to_date") or "2027-03-31"

    navy_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    indigo_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    teal_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
    sub_fill = PatternFill(start_color="E0F2FE", end_color="E0F2FE", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    total_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    kpi_blue = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")
    kpi_green = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
    kpi_amber = PatternFill(start_color="FFFBEB", end_color="FFFBEB", fill_type="solid")
    kpi_red = PatternFill(start_color="FEF2F2", end_color="FEF2F2", fill_type="solid")

    # Compute KPI totals
    axis_net = 0.0
    tds_c = 0.0
    tds_q = 0.0
    tds_p = 0.0
    tot_dr = 0.0
    tot_cr = 0.0
    vendors_set: set[str] = set()
    states_set: set[str] = set()
    monthly_vendors: dict[str, dict[str, dict[str, float]]] = {}

    for v in vouchers:
        src = (v.get("source_ledger") or "").lower()
        dr = float(v.get("debit") or 0.0)
        cr = float(v.get("credit") or 0.0)
        tot_dr += dr
        tot_cr += cr
        vn = (v.get("particulars") or "Unspecified").strip() or "Unspecified"
        st = (v.get("state") or "Unspecified").strip() or "Unspecified"
        vendors_set.add(vn)
        states_set.add(st)
        mk = _cf_month_key(v.get("date") or "")
        bucket = monthly_vendors.setdefault(mk, {}).setdefault(
            vn, {"bank": 0.0, "tds_c": 0.0, "tds_q": 0.0, "tds_p": 0.0, "dr": 0.0, "cr": 0.0}
        )
        bucket["dr"] += dr
        bucket["cr"] += cr
        if "194q" in src:
            tds_q += cr - dr
            bucket["tds_q"] += cr - dr
        elif "professional" in src:
            tds_p += cr - dr
            bucket["tds_p"] += cr - dr
        elif "contractor" in src or "tds" in src:
            tds_c += cr - dr
            bucket["tds_c"] += cr - dr
        else:
            axis_net += cr - dr
            bucket["bank"] += cr - dr

    # 1. Executive Dashboard Sheet
    ws_dash = wb.active
    ws_dash.title = "Dashboard"
    ws_dash.views.sheetView[0].showGridLines = False

    ws_dash.merge_cells("A1:H1")
    ws_dash["A1"] = "CASHFLOW REPORT — FY 2026-27 EXECUTIVE PRESENTATION DASHBOARD"
    ws_dash["A1"].fill = navy_fill
    ws_dash["A1"].font = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
    ws_dash["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws_dash.row_dimensions[1].height = 36

    ws_dash.merge_cells("A2:H2")
    ws_dash["A2"] = f"Period: {from_dt} to {to_dt}   |   Total Vouchers: {len(vouchers)}   |   Vendors: {len(vendors_set)}   |   States: {len(states_set)}   |   Generated: {today_str}"
    ws_dash["A2"].fill = sub_fill
    ws_dash["A2"].font = Font(name="Calibri", size=10.5, bold=True, color="0F172A")
    ws_dash["A2"].alignment = Alignment(horizontal="center", vertical="center")
    ws_dash.row_dimensions[2].height = 22

    def _dash_card(r_top: int, c_s: int, c_e: int, label: str, val: Any, sub: str, fill: Any, fmt: str | None = None, vcol: str = "0F172A") -> None:
        ws_dash.merge_cells(start_row=r_top, start_column=c_s, end_row=r_top, end_column=c_e)
        ws_dash.merge_cells(start_row=r_top + 1, start_column=c_s, end_row=r_top + 1, end_column=c_e)
        ws_dash.merge_cells(start_row=r_top + 2, start_column=c_s, end_row=r_top + 2, end_column=c_e)
        cl = ws_dash.cell(row=r_top, column=c_s, value=label.upper())
        cl.font = Font(name="Calibri", size=9, bold=True, color="475569")
        cl.alignment = Alignment(horizontal="center", vertical="center")
        cv = ws_dash.cell(row=r_top + 1, column=c_s, value=val)
        cv.font = Font(name="Calibri", size=14.5, bold=True, color=vcol)
        cv.alignment = Alignment(horizontal="center", vertical="center")
        if fmt:
            cv.number_format = fmt
        cs = ws_dash.cell(row=r_top + 2, column=c_s, value=sub)
        cs.font = Font(name="Calibri", size=8.5, italic=True, color="64748B")
        cs.alignment = Alignment(horizontal="center", vertical="center")
        for rr in range(r_top, r_top + 3):
            for cc in range(c_s, c_e + 1):
                cell = ws_dash.cell(row=rr, column=cc)
                cell.fill = fill
                cell.border = THIN_BORDER

    ws_dash.row_dimensions[4].height = 17
    ws_dash.row_dimensions[5].height = 27
    ws_dash.row_dimensions[6].height = 15
    _dash_card(4, 1, 2, "Axis Bank Net", round(axis_net, 2), "Bank Outflow (Net)", kpi_blue, INDIAN_NUM_FMT, "1E3A8A")
    _dash_card(4, 3, 4, "TDS on Contractor", round(tds_c, 2), "TDS Deducted", kpi_amber, INDIAN_NUM_FMT, "92400E")
    _dash_card(4, 5, 6, "TDS U/s 194Q@0.10%", round(tds_q, 2), "Purchase TDS", kpi_green, INDIAN_NUM_FMT, "065F46")
    _dash_card(4, 7, 8, "TDS Professional", round(tds_p, 2), "Professional TDS", kpi_amber, INDIAN_NUM_FMT, "92400E")

    ws_dash.row_dimensions[8].height = 17
    ws_dash.row_dimensions[9].height = 27
    ws_dash.row_dimensions[10].height = 15
    _dash_card(8, 1, 2, "Combined Outflow (Cr)", round(tot_cr, 2), f"{len(vouchers)} Total Voucher(s)", kpi_red, INDIAN_NUM_FMT, "991B1B")
    _dash_card(8, 3, 4, "Combined Inflow (Dr)", round(tot_dr, 2), "Total Receipts / Refunds", kpi_green, INDIAN_NUM_FMT, "065F46")
    _dash_card(8, 5, 6, "Total Vendors", len(vendors_set), "Active Payees in FY", kpi_blue, None, "1E3A8A")
    _dash_card(8, 7, 8, "Total States", len(states_set), "States Covered in FY", kpi_green, None, "065F46")

    # Copy all 6 base sheets from export_cashflow_excel()
    base_wb = load_workbook(io.BytesIO(export_cashflow_excel(cf_data)))
    for s_name in base_wb.sheetnames:
        src_ws = base_wb[s_name]
        dst_ws = wb.create_sheet(title=s_name[:31])
        dst_ws.views.sheetView[0].showGridLines = True
        for r_i, row in enumerate(src_ws.iter_rows(values_only=False), start=1):
            for c_i, sc in enumerate(row, start=1):
                dc = dst_ws.cell(row=r_i, column=c_i, value=sc.value)
                if sc.has_style:
                    dc.font = _copy(sc.font)
                    dc.fill = _copy(sc.fill)
                    dc.border = _copy(sc.border)
                    dc.alignment = _copy(sc.alignment)
                    dc.number_format = sc.number_format
        for col_l, dim in src_ws.column_dimensions.items():
            dst_ws.column_dimensions[col_l].width = dim.width
        dst_ws.freeze_panes = "A2"
        if src_ws.max_row >= 1 and src_ws.max_column >= 1:
            dst_ws.auto_filter.ref = f"A1:{get_column_letter(src_ws.max_column)}{src_ws.max_row}"
        dst_ws.page_setup.orientation = dst_ws.ORIENTATION_LANDSCAPE
        dst_ws.page_setup.paperSize = dst_ws.PAPERSIZE_A4
        dst_ws.sheet_properties.pageSetUpPr.fitToPage = True
        dst_ws.page_setup.fitToWidth = 1
        dst_ws.page_setup.fitToHeight = 0

    # --- LIVE FORMULA LINKING: Link ALL summary sheets directly to Transactions ---
    tx_last = max(2, len(vouchers) + 1)
    # Add City / Site helper column (J) on Transactions so Statewise + Monthly links via exact SUMIFS
    if "Transactions" in wb.sheetnames:
        ws_tx = wb["Transactions"]
        ch = ws_tx.cell(row=1, column=10, value="City / Site")
        ch.fill = HEADER_DARK_FILL
        ch.font = HEADER_WHITE_FONT
        ch.border = THIN_BORDER
        ch.alignment = Alignment(horizontal="center", vertical="center")
        for idx_v, v in enumerate(vouchers, start=2):
            ct = (v.get("city") or v.get("voucher_no") or "General").strip() or "General"
            cc = ws_tx.cell(row=idx_v, column=10, value=ct)
            cc.border = THIN_BORDER
            cc.font = Font(name="Calibri", size=10, color="0F172A")
        ws_tx.column_dimensions["J"].width = 20
        ws_tx.auto_filter.ref = f"A1:J{tx_last}"

    tx_mo = f"Transactions!$C$2:$C${tx_last}"
    tx_src = f"Transactions!$D$2:$D${tx_last}"
    tx_vn = f"Transactions!$F$2:$F${tx_last}"
    tx_st = f"Transactions!$G$2:$G${tx_last}"
    tx_dr = f"Transactions!$H$2:$H${tx_last}"
    tx_cr = f"Transactions!$I$2:$I${tx_last}"
    tx_ct = f"Transactions!$J$2:$J${tx_last}"

    # Link Monthwise formulas
    if "Monthwise" in wb.sheetnames:
        ws_m = wb["Monthwise"]
        for r in range(2, ws_m.max_row + 1):
            ws_m.cell(row=r, column=3, value=f'=COUNTIF({tx_mo},B{r})')
            ws_m.cell(row=r, column=4, value=f'=SUMIFS({tx_cr},{tx_mo},B{r},{tx_src},"*Axis*")-SUMIFS({tx_dr},{tx_mo},B{r},{tx_src},"*Axis*")')
            ws_m.cell(row=r, column=5, value=f'=SUMIFS({tx_cr},{tx_mo},B{r},{tx_src},"*Contractor*")-SUMIFS({tx_dr},{tx_mo},B{r},{tx_src},"*Contractor*")')
            ws_m.cell(row=r, column=6, value=f'=SUMIFS({tx_cr},{tx_mo},B{r},{tx_src},"*194Q*")-SUMIFS({tx_dr},{tx_mo},B{r},{tx_src},"*194Q*")')
            ws_m.cell(row=r, column=7, value=f'=SUMIF({tx_mo},B{r},{tx_dr})')
            ws_m.cell(row=r, column=8, value=f'=SUMIF({tx_mo},B{r},{tx_cr})')
            ws_m.cell(row=r, column=9, value=f'=G{r}-H{r}')

    # Link Vendorwise formulas
    if "Vendorwise" in wb.sheetnames:
        ws_v = wb["Vendorwise"]
        for r in range(2, ws_v.max_row + 1):
            ws_v.cell(row=r, column=3, value=f'=SUMIFS({tx_cr},{tx_vn},B{r},{tx_src},"*Axis*")-SUMIFS({tx_dr},{tx_vn},B{r},{tx_src},"*Axis*")')
            ws_v.cell(row=r, column=4, value=f'=SUMIFS({tx_cr},{tx_vn},B{r},{tx_src},"*Contractor*")-SUMIFS({tx_dr},{tx_vn},B{r},{tx_src},"*Contractor*")')
            ws_v.cell(row=r, column=5, value=f'=SUMIFS({tx_cr},{tx_vn},B{r},{tx_src},"*194Q*")-SUMIFS({tx_dr},{tx_vn},B{r},{tx_src},"*194Q*")')
            ws_v.cell(row=r, column=6, value=f'=SUMIF({tx_vn},B{r},{tx_dr})')
            ws_v.cell(row=r, column=7, value=f'=SUMIF({tx_vn},B{r},{tx_cr})')

    # Link Statewise formulas
    if "Statewise" in wb.sheetnames:
        ws_s = wb["Statewise"]
        for r in range(2, ws_s.max_row + 1):
            ws_s.cell(row=r, column=3, value=f'=SUMIFS({tx_cr},{tx_st},B{r},{tx_src},"*Axis*")-SUMIFS({tx_dr},{tx_st},B{r},{tx_src},"*Axis*")')
            ws_s.cell(row=r, column=4, value=f'=SUMIFS({tx_cr},{tx_st},B{r},{tx_src},"*Contractor*")-SUMIFS({tx_dr},{tx_st},B{r},{tx_src},"*Contractor*")')
            ws_s.cell(row=r, column=5, value=f'=SUMIFS({tx_cr},{tx_st},B{r},{tx_src},"*194Q*")-SUMIFS({tx_dr},{tx_st},B{r},{tx_src},"*194Q*")')
            ws_s.cell(row=r, column=6, value=f'=SUMIF({tx_st},B{r},{tx_dr})')
            ws_s.cell(row=r, column=7, value=f'=SUMIF({tx_st},B{r},{tx_cr})')
            ws_s.cell(row=r, column=8, value=f'=F{r}-G{r}')

    # Link Vendorwise + Monthly Pivot formulas
    if "Vendorwise + Monthly" in wb.sheetnames:
        ws_vm = wb["Vendorwise + Monthly"]
        last_col_vm = ws_vm.max_column
        last_m_letter = get_column_letter(last_col_vm - 1) if last_col_vm >= 4 else "C"
        for r in range(2, ws_vm.max_row + 1):
            for c_i in range(3, last_col_vm):
                cl = get_column_letter(c_i)
                ws_vm.cell(row=r, column=c_i, value=f'=SUMIFS({tx_cr},{tx_vn},$B{r},{tx_mo},{cl}$1)')
            ws_vm.cell(row=r, column=last_col_vm, value=f'=SUM(C{r}:{last_m_letter}{r})')

    # Link Statewise + Monthly (State -> City Pivot) formulas
    if "Statewise + Monthly" in wb.sheetnames:
        ws_sm = wb["Statewise + Monthly"]
        last_col_sm = ws_sm.max_column
        last_m_letter = get_column_letter(last_col_sm - 1) if last_col_sm >= 4 else "C"
        cur_state = ""
        block_start = 2
        subtotal_rows: list[int] = []
        for r in range(2, ws_sm.max_row + 1):
            a_val = str(ws_sm.cell(row=r, column=1).value or "").strip()
            b_val = str(ws_sm.cell(row=r, column=2).value or "").strip()
            if a_val == "Grand Total":
                for c_i in range(3, last_col_sm):
                    cl = get_column_letter(c_i)
                    if subtotal_rows:
                        refs = ",".join(f"{cl}{sr}" for sr in subtotal_rows)
                        ws_sm.cell(row=r, column=c_i, value=f"=SUM({refs})")
                ws_sm.cell(row=r, column=last_col_sm, value=f"=SUM(C{r}:{last_m_letter}{r})")
            elif a_val.endswith(" Total"):
                for c_i in range(3, last_col_sm):
                    cl = get_column_letter(c_i)
                    ws_sm.cell(row=r, column=c_i, value=f"=SUM({cl}{block_start}:{cl}{r - 1})")
                ws_sm.cell(row=r, column=last_col_sm, value=f"=SUM(C{r}:{last_m_letter}{r})")
                subtotal_rows.append(r)
                block_start = r + 1
            else:
                if a_val:
                    cur_state = a_val
                safe_st = cur_state.replace('"', '""')
                for c_i in range(3, last_col_sm):
                    cl = get_column_letter(c_i)
                    ws_sm.cell(row=r, column=c_i, value=f'=SUMIFS({tx_cr},{tx_st},"{safe_st}",{tx_ct},$B{r},{tx_mo},{cl}$1)')
                ws_sm.cell(row=r, column=last_col_sm, value=f"=SUM(C{r}:{last_m_letter}{r})")

    # Link Dashboard KPI cells directly to Transactions / Vendorwise / Statewise!
    ws_dash.cell(row=5, column=1, value=f'=SUMIFS({tx_cr},{tx_src},"*Axis*")-SUMIFS({tx_dr},{tx_src},"*Axis*")')
    ws_dash.cell(row=5, column=3, value=f'=SUMIFS({tx_cr},{tx_src},"*Contractor*")-SUMIFS({tx_dr},{tx_src},"*Contractor*")')
    ws_dash.cell(row=5, column=5, value=f'=SUMIFS({tx_cr},{tx_src},"*194Q*")-SUMIFS({tx_dr},{tx_src},"*194Q*")')
    ws_dash.cell(row=5, column=7, value=f'=SUMIFS({tx_cr},{tx_src},"*Professional*")-SUMIFS({tx_dr},{tx_src},"*Professional*")')
    ws_dash.cell(row=9, column=1, value=f'=SUM({tx_cr})')
    ws_dash.cell(row=9, column=3, value=f'=SUM({tx_dr})')
    if "Vendorwise" in wb.sheetnames and wb["Vendorwise"].max_row >= 2:
        ws_dash.cell(row=9, column=5, value=f'=COUNTA(Vendorwise!$B$2:$B${wb["Vendorwise"].max_row})')
    if "Statewise" in wb.sheetnames and wb["Statewise"].max_row >= 2:
        ws_dash.cell(row=9, column=7, value=f'=COUNTA(Statewise!$B$2:$B${wb["Statewise"].max_row})')

    # Add embedded charts on Dashboard referencing Monthwise & Vendorwise sheets
    if "Monthwise" in wb.sheetnames and wb["Monthwise"].max_row >= 2:
        ws_m = wb["Monthwise"]
        ch_m = BarChart()
        ch_m.type = "col"
        ch_m.style = 10
        ch_m.title = "Monthwise Outflow (FY 2026-27)"
        ch_m.y_axis.title = "Amount (₹)"
        ch_m.legend = None
        ch_m.height = 10.5
        ch_m.width = 16.5
        d_ref = Reference(ws_m, min_col=7, min_row=1, max_row=ws_m.max_row)
        c_ref = Reference(ws_m, min_col=2, min_row=2, max_row=ws_m.max_row)
        ch_m.add_data(d_ref, titles_from_data=True)
        ch_m.set_categories(c_ref)
        ws_dash.add_chart(ch_m, "A12")

    if "Vendorwise" in wb.sheetnames and wb["Vendorwise"].max_row >= 2:
        ws_v = wb["Vendorwise"]
        ch_v = BarChart()
        ch_v.type = "col"
        ch_v.style = 11
        ch_v.title = "Top 10 Vendors by Outflow (₹)"
        ch_v.y_axis.title = "Amount (₹)"
        ch_v.legend = None
        ch_v.height = 10.5
        ch_v.width = 16.5
        top_end = min(ws_v.max_row, 11)
        d_ref2 = Reference(ws_v, min_col=7, min_row=1, max_row=top_end)
        c_ref2 = Reference(ws_v, min_col=2, min_row=2, max_row=top_end)
        ch_v.add_data(d_ref2, titles_from_data=True)
        ch_v.set_categories(c_ref2)
        ws_dash.add_chart(ch_v, "E12")

    for i, w in enumerate([19, 19, 19, 19, 19, 19, 19, 19], start=1):
        ws_dash.column_dimensions[get_column_letter(i)].width = w
    ws_dash.page_setup.orientation = ws_dash.ORIENTATION_LANDSCAPE
    ws_dash.page_setup.paperSize = ws_dash.PAPERSIZE_A4
    ws_dash.sheet_properties.pageSetUpPr.fitToPage = True
    ws_dash.page_setup.fitToWidth = 1
    ws_dash.page_setup.fitToHeight = 1

    # Separate Monthly Vendor sheets by FY 2026-27
    def _month_sort_key(label: str) -> tuple[int, int]:
        try:
            dt = datetime.strptime(label, "%b-%Y")
            return (dt.year, dt.month)
        except Exception:
            return (9999, 99)

    for mk in sorted(monthly_vendors.keys(), key=_month_sort_key):
        if not mk or mk == "Unspecified":
            continue
        sheet_title = mk[:31]
        if sheet_title in wb.sheetnames:
            continue
        ws_mo = wb.create_sheet(title=sheet_title)
        ws_mo.views.sheetView[0].showGridLines = True
        ws_mo.merge_cells("A1:I1")
        ws_mo["A1"] = f"MONTHLY VENDORWISE CASHFLOW — {mk.upper()} (FY 2026-27)"
        ws_mo["A1"].fill = indigo_fill
        ws_mo["A1"].font = Font(name="Calibri", size=12.5, bold=True, color="FFFFFF")
        ws_mo["A1"].alignment = Alignment(horizontal="center", vertical="center")
        ws_mo.row_dimensions[1].height = 26

        m_hdrs = [
            "Sr.", "Vendor / Particulars", "Axis Bank Net (₹)", "TDS Contractor (₹)",
            "TDS 194Q (₹)", "TDS Professional (₹)", "Total Debit (₹)", "Total Credit (₹)", "Net Cashflow (₹)",
        ]
        for ci, h in enumerate(m_hdrs, start=1):
            c = ws_mo.cell(row=3, column=ci, value=h)
            c.fill = teal_fill
            c.font = HEADER_WHITE_FONT
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = THIN_BORDER
        ws_mo.row_dimensions[3].height = 24

        v_items = sorted(monthly_vendors[mk].items(), key=lambda x: x[1]["cr"], reverse=True)
        safe_mk = mk.replace('"', '""')
        for idx, (vn, b) in enumerate(v_items, start=1):
            rr = 3 + idx
            vals = [
                idx,
                vn,
                f'=SUMIFS({tx_cr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr},{tx_src},"*Axis*")-SUMIFS({tx_dr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr},{tx_src},"*Axis*")',
                f'=SUMIFS({tx_cr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr},{tx_src},"*Contractor*")-SUMIFS({tx_dr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr},{tx_src},"*Contractor*")',
                f'=SUMIFS({tx_cr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr},{tx_src},"*194Q*")-SUMIFS({tx_dr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr},{tx_src},"*194Q*")',
                f'=SUMIFS({tx_cr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr},{tx_src},"*Professional*")-SUMIFS({tx_dr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr},{tx_src},"*Professional*")',
                f'=SUMIFS({tx_dr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr})',
                f'=SUMIFS({tx_cr},{tx_mo},"{safe_mk}",{tx_vn},$B{rr})',
                f'=G{rr}-H{rr}',
            ]
            for ci, val in enumerate(vals, start=1):
                c = ws_mo.cell(row=rr, column=ci, value=val)
                c.border = THIN_BORDER
                c.font = Font(name="Calibri", size=9.5, color="0F172A")
                if ci >= 3:
                    c.number_format = INDIAN_NUM_FMT
                    c.alignment = Alignment(horizontal="right", vertical="center")
                elif ci == 1:
                    c.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                if idx % 2 == 0:
                    c.fill = zebra_fill
            ws_mo.row_dimensions[rr].height = 19

        if v_items:
            tr = 4 + len(v_items)
            ws_mo.merge_cells(start_row=tr, start_column=1, end_row=tr, end_column=2)
            ws_mo.cell(row=tr, column=1, value=f"GRAND TOTAL ({mk})").alignment = Alignment(horizontal="right", vertical="center")
            for ci in range(3, 10):
                cl = get_column_letter(ci)
                c = ws_mo.cell(row=tr, column=ci, value=f"=SUM({cl}4:{cl}{tr - 1})")
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            for ci in range(1, 10):
                c = ws_mo.cell(row=tr, column=ci)
                c.fill = total_fill
                c.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
                c.border = TOTAL_BORDER
            ws_mo.row_dimensions[tr].height = 22

        ws_mo.freeze_panes = "A4"
        ws_mo.auto_filter.ref = f"A3:I{max(3, ws_mo.max_row)}"
        for i, w in enumerate([6, 36, 17, 17, 15, 16, 16, 17, 17], start=1):
            ws_mo.column_dimensions[get_column_letter(i)].width = w
        ws_mo.page_setup.orientation = ws_mo.ORIENTATION_LANDSCAPE
        ws_mo.page_setup.paperSize = ws_mo.PAPERSIZE_A4
        ws_mo.sheet_properties.pageSetUpPr.fitToPage = True
        ws_mo.page_setup.fitToWidth = 1
        ws_mo.page_setup.fitToHeight = 0

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_fixed_deposits_excel(fd_data: dict[str, Any]) -> bytes:
    """Export Multi-Company Fixed Deposit (FD) Management report as presentation Excel (.xlsx)."""
    from datetime import datetime

    wb = Workbook()
    fds = fd_data.get("fds") or []
    today_str = datetime.now().strftime("%d-%b-%Y")

    indigo_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    teal_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
    sub_fill = PatternFill(start_color="E0F2FE", end_color="E0F2FE", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    total_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    soon_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    matured_fill = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")

    # Sheet 1: Company Summary
    ws_sum = wb.active
    ws_sum.title = "Company Summary"
    ws_sum.merge_cells("A1:F1")
    ws_sum["A1"] = "FIXED DEPOSIT (FD) MANAGEMENT — COMPANY SUMMARY"
    ws_sum["A1"].fill = indigo_fill
    ws_sum["A1"].font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    ws_sum["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws_sum.row_dimensions[1].height = 30

    ws_sum.merge_cells("A2:F2")
    ws_sum["A2"] = f"Multi-Company Portfolio Overview   |   Report Date: {today_str}"
    ws_sum["A2"].fill = sub_fill
    ws_sum["A2"].font = Font(name="Calibri", size=10.5, bold=True, color="0F172A")
    ws_sum["A2"].alignment = Alignment(horizontal="center", vertical="center")

    s_hdrs = ["Sr.", "Company Name", "FD Count", "Total Principal (₹)", "Expected Interest (₹)", "Maturity Value (₹)"]
    for ci, h in enumerate(s_hdrs, start=1):
        c = ws_sum.cell(row=4, column=ci, value=h)
        c.fill = teal_fill
        c.font = HEADER_WHITE_FONT
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER

    by_co: dict[str, dict[str, float]] = {}
    for x in fds:
        if x.get("computed_status") == "Closed / Redeemed":
            continue
        co = (x.get("company_name") or "Unspecified").strip()
        b = by_co.setdefault(co, {"cnt": 0, "p": 0.0, "i": 0.0, "m": 0.0})
        b["cnt"] += 1
        b["p"] += float(x.get("principal_amount") or 0.0)
        b["i"] += float(x.get("interest_earned") or 0.0)
        b["m"] += float(x.get("maturity_amount") or 0.0)

    rr = 5
    for idx, (co, b) in enumerate(sorted(by_co.items()), start=1):
        vals = [idx, co, int(b["cnt"]), round(b["p"], 2), round(b["i"], 2), round(b["m"], 2)]
        for ci, val in enumerate(vals, start=1):
            c = ws_sum.cell(row=rr, column=ci, value=val)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=10, color="0F172A")
            if ci in {1, 3}:
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif ci >= 4:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            if idx % 2 == 0:
                c.fill = zebra_fill
        rr += 1

    if by_co:
        ws_sum.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=2)
        ws_sum.cell(row=rr, column=1, value="GRAND TOTAL").alignment = Alignment(horizontal="right", vertical="center")
        ws_sum.cell(row=rr, column=3, value=f"=SUM(C5:C{rr - 1})").alignment = Alignment(horizontal="center", vertical="center")
        for ci in (4, 5, 6):
            cl = get_column_letter(ci)
            c = ws_sum.cell(row=rr, column=ci, value=f"=SUM({cl}5:{cl}{rr - 1})")
            c.number_format = INDIAN_NUM_FMT
            c.alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 7):
            c = ws_sum.cell(row=rr, column=ci)
            c.fill = total_fill
            c.font = Font(name="Calibri", size=10.5, bold=True, color="0F172A")
            c.border = TOTAL_BORDER

    for i, w in enumerate([7, 32, 12, 20, 20, 20], start=1):
        ws_sum.column_dimensions[get_column_letter(i)].width = w
    ws_sum.page_setup.orientation = ws_sum.ORIENTATION_LANDSCAPE
    ws_sum.sheet_properties.pageSetUpPr.fitToPage = True
    ws_sum.page_setup.fitToWidth = 1
    ws_sum.page_setup.fitToHeight = 0

    # Sheet 2: All Fixed Deposits
    ws = wb.create_sheet("All Fixed Deposits")
    hdrs = [
        "Sr.", "Company Name", "Bank Name", "Branch", "FD Number", "Type",
        "Start Date", "Maturity Date", "Days Left", "Principal (₹)",
        "Rate (%)", "Maturity Value (₹)", "Interest (₹)", "TDS (₹)", "Status", "Lien / Remarks",
    ]
    for ci, h in enumerate(hdrs, start=1):
        c = ws.cell(row=1, column=ci, value=h)
        c.fill = indigo_fill
        c.font = HEADER_WHITE_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = THIN_BORDER
    ws.row_dimensions[1].height = 24

    for idx, x in enumerate(fds, start=1):
        r = idx + 1
        st = x.get("computed_status") or "Active"
        vals = [
            idx, x.get("company_name") or "", x.get("bank_name") or "", x.get("branch") or "",
            x.get("fd_number") or "", x.get("fd_type") or "", x.get("start_date") or "",
            x.get("maturity_date") or "", x.get("days_left"),
            round(float(x.get("principal_amount") or 0.0), 2),
            round(float(x.get("interest_rate") or 0.0), 2),
            round(float(x.get("maturity_amount") or 0.0), 2),
            round(float(x.get("interest_earned") or 0.0), 2),
            round(float(x.get("tds_deducted") or 0.0), 2),
            st,
            " | ".join(p for p in [x.get("lien_or_purpose"), x.get("remarks")] if p),
        ]
        for ci, val in enumerate(vals, start=1):
            c = ws.cell(row=r, column=ci, value=val)
            c.border = THIN_BORDER
            c.font = Font(name="Calibri", size=9.5, color="0F172A")
            if ci in {1, 6, 7, 8, 9, 15}:
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif ci in {10, 12, 13, 14}:
                c.number_format = INDIAN_NUM_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif ci == 11:
                c.number_format = "0.00"
                c.alignment = Alignment(horizontal="center", vertical="center")
            if ci == 15:
                if st == "Maturing Soon":
                    c.fill = soon_fill
                elif st == "Matured":
                    c.fill = matured_fill
                elif st == "Active":
                    c.fill = total_fill
            elif idx % 2 == 0:
                c.fill = zebra_fill

    if fds:
        tr = len(fds) + 2
        ws.merge_cells(start_row=tr, start_column=1, end_row=tr, end_column=9)
        ws.cell(row=tr, column=1, value="GRAND TOTAL").alignment = Alignment(horizontal="right", vertical="center")
        for ci in (10, 12, 13, 14):
            cl = get_column_letter(ci)
            c = ws.cell(row=tr, column=ci, value=f"=SUM({cl}2:{cl}{tr - 1})")
            c.number_format = INDIAN_NUM_FMT
            c.alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 17):
            c = ws.cell(row=tr, column=ci)
            c.fill = total_fill
            c.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
            c.border = TOTAL_BORDER

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:P{max(1, ws.max_row)}"
    for i, w in enumerate([6, 24, 20, 16, 16, 13, 12, 12, 10, 16, 9, 17, 15, 13, 14, 28], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
