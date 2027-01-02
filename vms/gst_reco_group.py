"""Multi-Company GST 3-Way Reconciliation (TallyPrime vs GSTR-1 vs GSTR-3B) Auditor Engine & Store."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

HEADS = ("igst", "cgst", "sgst", "cess")
HEAD_LABELS = {"igst": "IGST", "cgst": "CGST", "sgst": "SGST", "cess": "Cess"}
TOLERANCE = 1.0  # Rounding tolerance in INR


def _f(val: Any) -> float:
    if val is None or val == "":
        return 0.0
    if isinstance(val, (int, float)):
        return round(float(val), 2)
    s = str(val).strip()
    if not s or s.lower() in {"-", "—", "–", "nil", "n/a", "na"}:
        return 0.0
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1]
    s = s.replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "").replace(" ", "").strip()
    try:
        n = float(s)
        return round(-n if neg else n, 2)
    except Exception:
        return 0.0


def _empty_tally() -> dict[str, Any]:
    return {
        "output_igst": 0.0,
        "output_cgst": 0.0,
        "output_sgst": 0.0,
        "output_cess": 0.0,
        "input_igst": 0.0,
        "input_cgst": 0.0,
        "input_sgst": 0.0,
        "input_cess": 0.0,
        "cash_paid_igst": 0.0,
        "cash_paid_cgst": 0.0,
        "cash_paid_sgst": 0.0,
        "cash_paid_cess": 0.0,
        "closing_igst": 0.0,
        "closing_cgst": 0.0,
        "closing_sgst": 0.0,
        "closing_cess": 0.0,
        "interest_in_indirect_exp": 0.0,
        "interest_in_gst_ledger": 0.0,
        "igst_cross_cgst_booked": 0.0,
        "igst_cross_sgst_booked": 0.0,
        "filename": "",
        "source_mode": "Manual",
    }


def _empty_gstr1() -> dict[str, Any]:
    return {
        "igst": 0.0,
        "cgst": 0.0,
        "sgst": 0.0,
        "cess": 0.0,
        "taxable_value": 0.0,
        "credit_notes_tax": 0.0,
        "filename": "",
        "source_mode": "Manual",
    }


def _empty_gstr3b() -> dict[str, Any]:
    return {
        "liab_igst": 0.0,
        "liab_cgst": 0.0,
        "liab_sgst": 0.0,
        "liab_cess": 0.0,
        "itc_igst": 0.0,
        "itc_cgst": 0.0,
        "itc_sgst": 0.0,
        "itc_cess": 0.0,
        "itc_rev_igst": 0.0,
        "itc_rev_cgst": 0.0,
        "itc_rev_sgst": 0.0,
        "itc_rev_cess": 0.0,
        "paid_itc_igst": 0.0,
        "paid_itc_cgst": 0.0,
        "paid_itc_sgst": 0.0,
        "paid_itc_cess": 0.0,
        "igst_used_for_cgst": 0.0,
        "igst_used_for_sgst": 0.0,
        "cash_igst": 0.0,
        "cash_cgst": 0.0,
        "cash_sgst": 0.0,
        "cash_cess": 0.0,
        "interest_fee": 0.0,
        "late_fee": 0.0,
        "portal_ecredit_igst": 0.0,
        "portal_ecredit_cgst": 0.0,
        "portal_ecredit_sgst": 0.0,
        "portal_ecredit_cess": 0.0,
        "filename": "",
        "source_mode": "Manual",
    }


def _merge_section(defaults: dict[str, Any], incoming: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(defaults)
    if not isinstance(incoming, dict):
        return out
    for k, dv in defaults.items():
        if k in incoming and incoming[k] is not None:
            if isinstance(dv, float):
                out[k] = _f(incoming[k])
            else:
                out[k] = str(incoming[k]).strip()
    return out


def run_gst_audit(record: dict[str, Any]) -> dict[str, Any]:
    """Run all 4 Statutory GST Audit Checks and generate Master Table + exact TallyPrime JV fixes."""
    tally = _merge_section(_empty_tally(), record.get("tally"))
    g1 = _merge_section(_empty_gstr1(), record.get("gstr1"))
    g3 = _merge_section(_empty_gstr3b(), record.get("gstr3b"))

    checks: list[dict[str, Any]] = []
    mistakes: list[dict[str, Any]] = []
    master_rows: list[dict[str, Any]] = []

    chk1_issues = 0
    chk2_issues = 0
    chk3_issues = 0
    chk4_issues = 0

    totals = {
        "gstr1_tax": 0.0,
        "gstr3b_liability": 0.0,
        "tally_output": 0.0,
        "gstr3b_itc": 0.0,
        "tally_input": 0.0,
        "cash_paid": 0.0,
        "tally_closing": 0.0,
        "expected_closing": 0.0,
        "unexplained_variance": 0.0,
    }

    for h in HEADS:
        hl = HEAD_LABELS[h]
        g1_tax = g1[h]
        g3_liab = g3[f"liab_{h}"]
        t_out = tally[f"output_{h}"]
        g3_itc_net = g3[f"itc_{h}"]
        t_inp = tally[f"input_{h}"]
        cash_61 = g3[f"cash_{h}"]
        t_close = tally[f"closing_{h}"]
        portal_cr = g3[f"portal_ecredit_{h}"]

        # Check 1: 3-Way Output Liability (Tally Output vs GSTR-1 vs GSTR-3B Table 3.1)
        d_out_g1 = round(t_out - g1_tax, 2)
        d_out_g3 = round(t_out - g3_liab, 2)
        d_g1_g3 = round(g1_tax - g3_liab, 2)
        if abs(d_out_g1) > TOLERANCE or abs(d_out_g3) > TOLERANCE or abs(d_g1_g3) > TOLERANCE:
            chk1_issues += 1
            ref_liab = g3_liab if g3_liab != 0 else g1_tax
            diff = round(ref_liab - t_out, 2)
            if abs(d_g1_g3) > TOLERANCE and abs(d_out_g1) <= TOLERANCE:
                cause = f"GSTR-1 ({g1_tax:,.2f}) vs GSTR-3B Table 3.1 ({g3_liab:,.2f}) reporting gap of ₹{abs(d_g1_g3):,.2f}."
                jv = []
            elif diff > 0:
                cause = f"Tally Output {hl} is short by ₹{diff:,.2f} vs filed return (likely unbilled revenue or missed outward invoice)."
                jv = [
                    {"side": "Dr", "ledger": "Sundry Debtors / Unbilled Revenue", "amount": round(diff, 2)},
                    {"side": "Cr", "ledger": f"Output {hl}", "amount": round(diff, 2)},
                ]
            else:
                amt = abs(diff)
                cause = f"Tally Output {hl} is excess by ₹{amt:,.2f} vs filed return (likely missed Credit Note or excess booking)."
                jv = [
                    {"side": "Dr", "ledger": f"Output {hl}", "amount": round(amt, 2)},
                    {"side": "Cr", "ledger": "Sales Return / Credit Note Adj.", "amount": round(amt, 2)},
                ]
            mistakes.append({
                "check_no": 1,
                "check_name": "3-Way Output Liability",
                "head": hl,
                "variance": round(diff if abs(diff) > TOLERANCE else d_g1_g3, 2),
                "issue": f"Output {hl} mismatch (GSTR-1: ₹{g1_tax:,.2f} | 3B: ₹{g3_liab:,.2f} | Tally: ₹{t_out:,.2f})",
                "root_cause": cause,
                "narration": f"Being Output {hl} liability reconciled with filed GSTR-1 / GSTR-3B Table 3.1.",
                "jv_entries": jv,
            })

        # Check 2: Input Credit Check (Tally Input vs GSTR-3B Table 4 Net ITC)
        d_itc = round(t_inp - g3_itc_net, 2)
        if abs(d_itc) > TOLERANCE:
            chk2_issues += 1
            if d_itc > 0:
                cause = f"Excess ITC {hl} of ₹{d_itc:,.2f} lying in Tally vs GSTR-3B Table 4 (possibly ineligible/reversed ITC or pending GSTR-2B match)."
                jv = [
                    {"side": "Dr", "ledger": f"ITC Reversed / Deferred {hl} (Current Asset)", "amount": round(d_itc, 2)},
                    {"side": "Cr", "ledger": f"Input {hl}", "amount": round(d_itc, 2)},
                ]
            else:
                amt = abs(d_itc)
                cause = f"Tally Input {hl} is short by ₹{amt:,.2f} vs GSTR-3B Table 4 claimed ITC (purchase invoice not booked in Tally)."
                jv = [
                    {"side": "Dr", "ledger": f"Input {hl}", "amount": round(amt, 2)},
                    {"side": "Cr", "ledger": "ITC Claimed Pending Invoice / Sundry Creditors", "amount": round(amt, 2)},
                ]
            mistakes.append({
                "check_no": 2,
                "check_name": "Input Credit (ITC) vs Table 4",
                "head": hl,
                "variance": d_itc,
                "issue": f"Input {hl} mismatch (3B Table 4: ₹{g3_itc_net:,.2f} | Tally: ₹{t_inp:,.2f})",
                "root_cause": cause,
                "narration": f"Being Input {hl} credit reconciled with GSTR-3B Table 4 Net ITC.",
                "jv_entries": jv,
            })

        # Check 3: Knock-off equation (Output - Input - Cash = expected closing ITC carry-forward)
        cross_in = g3["igst_used_for_cgst"] if h == "cgst" else (g3["igst_used_for_sgst"] if h == "sgst" else 0.0)
        cross_out = (g3["igst_used_for_cgst"] + g3["igst_used_for_sgst"]) if h == "igst" else 0.0
        net_position = round(t_out - t_inp - cash_61 - cross_in + cross_out, 2)
        # If net_position < 0 -> excess ITC (should match portal credit ledger as negative/Dr asset or positive carry-forward)
        expected_close = round(portal_cr if portal_cr != 0 else (max(0.0, -net_position)), 2)
        # Accept either signed convention (+Cr / -Dr) in Tally closing
        unexplained = round(t_close - expected_close, 2)
        if abs(t_close) > TOLERANCE and abs(t_close + expected_close) <= TOLERANCE:
            unexplained = 0.0
        elif net_position > TOLERANCE and abs(t_close) > TOLERANCE:
            chk3_issues += 1
            mistakes.append({
                "check_no": 3,
                "check_name": "Knock-Off & Zero-Balance",
                "head": hl,
                "variance": net_position,
                "issue": f"{hl} Knock-off incomplete: Output - Input - Cash = ₹{net_position:,.2f}",
                "root_cause": f"Month-end GST set-off Journal entry not fully passed for {hl} (or challan cash payment missing).",
                "narration": f"Being month-end GST {hl} liability knocked off against Input ITC & Bank Challan.",
                "jv_entries": [
                    {"side": "Dr", "ledger": f"Output {hl}", "amount": round(min(t_out, t_inp + cash_61), 2)},
                    {"side": "Cr", "ledger": f"Input {hl}", "amount": round(min(t_out, t_inp), 2)},
                    {"side": "Cr", "ledger": f"Electronic Cash Ledger / Bank ({hl})", "amount": round(cash_61, 2)},
                ] if cash_61 > 0 else [
                    {"side": "Dr", "ledger": f"Output {hl}", "amount": round(min(t_out, t_inp), 2)},
                    {"side": "Cr", "ledger": f"Input {hl}", "amount": round(min(t_out, t_inp), 2)},
                ],
            })

        # Check 4: Closing Balance Verification
        if abs(unexplained) > TOLERANCE:
            chk4_issues += 1
            if unexplained > 0:
                cause = f"Tally Closing {hl} (₹{t_close:,.2f}) exceeds expected ₹{expected_close:,.2f} (Portal E-Credit Ledger) by ₹{unexplained:,.2f}."
                jv = [
                    {"side": "Dr", "ledger": f"GST Set-Off / Reconciliation Adj. ({hl})", "amount": round(unexplained, 2)},
                    {"side": "Cr", "ledger": f"Duties & Taxes – {hl}", "amount": round(unexplained, 2)},
                ]
            else:
                amt = abs(unexplained)
                cause = f"Tally Closing {hl} (₹{t_close:,.2f}) is lower than expected ₹{expected_close:,.2f} (Portal E-Credit Ledger) by ₹{amt:,.2f}."
                jv = [
                    {"side": "Dr", "ledger": f"Duties & Taxes – {hl}", "amount": round(amt, 2)},
                    {"side": "Cr", "ledger": f"GST Set-Off / Reconciliation Adj. ({hl})", "amount": round(amt, 2)},
                ]
            mistakes.append({
                "check_no": 4,
                "check_name": "Closing Balance Verification",
                "head": hl,
                "variance": unexplained,
                "issue": f"Closing {hl} mismatch (Tally: ₹{t_close:,.2f} | Expected: ₹{expected_close:,.2f})",
                "root_cause": cause,
                "narration": f"Being Duties & Taxes closing {hl} balance reconciled with GST Portal Electronic Credit Ledger.",
                "jv_entries": jv,
            })

        row_ok = (
            abs(d_out_g1) <= TOLERANCE
            and abs(d_out_g3) <= TOLERANCE
            and abs(d_itc) <= TOLERANCE
            and abs(unexplained) <= TOLERANCE
        )
        master_rows.append({
            "head": hl,
            "gstr1_tax": g1_tax,
            "gstr3b_liability": g3_liab,
            "tally_output": t_out,
            "gstr3b_itc": g3_itc_net,
            "tally_input": t_inp,
            "cash_paid": cash_61,
            "tally_closing": t_close,
            "expected_closing": expected_close,
            "unexplained_variance": unexplained,
            "status": "OK" if row_ok else "Mismatch",
        })

        totals["gstr1_tax"] += g1_tax
        totals["gstr3b_liability"] += g3_liab
        totals["tally_output"] += t_out
        totals["gstr3b_itc"] += g3_itc_net
        totals["tally_input"] += t_inp
        totals["cash_paid"] += cash_61
        totals["tally_closing"] += t_close
        totals["expected_closing"] += expected_close
        totals["unexplained_variance"] += unexplained

    # Cross-utilization check (Check 3 extra)
    if abs(g3["igst_used_for_cgst"] - tally["igst_cross_cgst_booked"]) > TOLERANCE:
        chk3_issues += 1
        d = round(g3["igst_used_for_cgst"] - tally["igst_cross_cgst_booked"], 2)
        mistakes.append({
            "check_no": 3,
            "check_name": "IGST Cross-Utilization",
            "head": "IGST → CGST",
            "variance": d,
            "issue": f"IGST-to-CGST set-off mismatch (3B 6.1: ₹{g3['igst_used_for_cgst']:,.2f} | Tally: ₹{tally['igst_cross_cgst_booked']:,.2f})",
            "root_cause": "Cross-utilization Journal entry from Input IGST to Output CGST not recorded identically in Tally.",
            "narration": "Being Input IGST cross-utilized to discharge Output CGST liability as per GSTR-3B Table 6.1.",
            "jv_entries": [
                {"side": "Dr", "ledger": "Output CGST", "amount": round(abs(d), 2)},
                {"side": "Cr", "ledger": "Input IGST", "amount": round(abs(d), 2)},
            ] if d > 0 else [
                {"side": "Dr", "ledger": "Input IGST", "amount": round(abs(d), 2)},
                {"side": "Cr", "ledger": "Output CGST", "amount": round(abs(d), 2)},
            ],
        })

    if abs(g3["igst_used_for_sgst"] - tally["igst_cross_sgst_booked"]) > TOLERANCE:
        chk3_issues += 1
        d = round(g3["igst_used_for_sgst"] - tally["igst_cross_sgst_booked"], 2)
        mistakes.append({
            "check_no": 3,
            "check_name": "IGST Cross-Utilization",
            "head": "IGST → SGST",
            "variance": d,
            "issue": f"IGST-to-SGST set-off mismatch (3B 6.1: ₹{g3['igst_used_for_sgst']:,.2f} | Tally: ₹{tally['igst_cross_sgst_booked']:,.2f})",
            "root_cause": "Cross-utilization Journal entry from Input IGST to Output SGST not recorded identically in Tally.",
            "narration": "Being Input IGST cross-utilized to discharge Output SGST liability as per GSTR-3B Table 6.1.",
            "jv_entries": [
                {"side": "Dr", "ledger": "Output SGST", "amount": round(abs(d), 2)},
                {"side": "Cr", "ledger": "Input IGST", "amount": round(abs(d), 2)},
            ] if d > 0 else [
                {"side": "Dr", "ledger": "Input IGST", "amount": round(abs(d), 2)},
                {"side": "Cr", "ledger": "Output SGST", "amount": round(abs(d), 2)},
            ],
        })

    # Interest & Late Fee check (Check 3 extra)
    total_int_3b = round(g3["interest_fee"] + g3["late_fee"], 2)
    if tally["interest_in_gst_ledger"] > TOLERANCE:
        chk3_issues += 1
        amt = tally["interest_in_gst_ledger"]
        mistakes.append({
            "check_no": 3,
            "check_name": "Interest / Late Fee Classification",
            "head": "Interest / Late Fee",
            "variance": amt,
            "issue": f"₹{amt:,.2f} of GST Interest/Late Fee is mixed inside Duties & Taxes ledger.",
            "root_cause": "Interest & Late Fees paid via GSTR-3B must be booked under Indirect Expenses, NOT inside GST tax ledgers.",
            "narration": "Being GST Interest / Late Fee reclassified from Duties & Taxes to Indirect Expenses.",
            "jv_entries": [
                {"side": "Dr", "ledger": "GST Interest & Late Fees (Indirect Expenses)", "amount": round(amt, 2)},
                {"side": "Cr", "ledger": "Duties & Taxes (GST Tax Ledger)", "amount": round(amt, 2)},
            ],
        })
    elif total_int_3b > TOLERANCE and abs(tally["interest_in_indirect_exp"] - total_int_3b) > TOLERANCE:
        chk3_issues += 1
        diff_int = round(total_int_3b - tally["interest_in_indirect_exp"], 2)
        if diff_int > 0:
            mistakes.append({
                "check_no": 3,
                "check_name": "Interest / Late Fee Booking",
                "head": "Interest / Late Fee",
                "variance": diff_int,
                "issue": f"GST Interest/Late Fee under-booked (3B: ₹{total_int_3b:,.2f} | Indirect Exp: ₹{tally['interest_in_indirect_exp']:,.2f})",
                "root_cause": "Interest / Late Fee paid in GSTR-3B is not booked under Indirect Expenses in TallyPrime.",
                "narration": "Being GST Interest & Late Fee paid with GSTR-3B booked under Indirect Expenses.",
                "jv_entries": [
                    {"side": "Dr", "ledger": "GST Interest & Late Fees (Indirect Expenses)", "amount": round(diff_int, 2)},
                    {"side": "Cr", "ledger": "Electronic Cash Ledger / Bank", "amount": round(diff_int, 2)},
                ],
            })

    totals = {k: round(v, 2) for k, v in totals.items()}
    checks = [
        {"no": 1, "name": "3-Way Output Liability Check", "status": "PASS" if chk1_issues == 0 else "FAIL", "issues": chk1_issues},
        {"no": 2, "name": "Input Credit (ITC) vs GSTR-3B Table 4", "status": "PASS" if chk2_issues == 0 else "FAIL", "issues": chk2_issues},
        {"no": 3, "name": "Knock-Off, Cross-Util & Interest Check", "status": "PASS" if chk3_issues == 0 else "FAIL", "issues": chk3_issues},
        {"no": 4, "name": "Closing Balance Verification", "status": "PASS" if chk4_issues == 0 else "FAIL", "issues": chk4_issues},
    ]
    total_issues = chk1_issues + chk2_issues + chk3_issues + chk4_issues
    verdict = "Properly Booked (OK for Audit)" if total_issues == 0 else "Mistakes Found – Rectification Needed"

    return {
        "verdict": verdict,
        "is_ok": total_issues == 0,
        "total_issues": total_issues,
        "checks": checks,
        "master_table": master_rows,
        "totals": totals,
        "mistakes_and_fixes": mistakes,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
    }


def _parse_gst_json(data: dict[str, Any], doc_type: str) -> dict[str, Any]:
    """Parse official GST portal JSON exports for GSTR-1 and GSTR-3B."""
    if doc_type == "gstr1":
        out = _empty_gstr1()
        for sec in ("b2b", "b2cl", "b2cs", "exp"):
            node = data.get(sec)
            if not node:
                continue
            if isinstance(node, list):
                for item in node:
                    if isinstance(item, dict):
                        for inv in item.get("inv", [item]):
                            for it in inv.get("itms", [inv]):
                                det = it.get("itm_det", it) if isinstance(it, dict) else {}
                                out["taxable_value"] += _f(det.get("txval"))
                                out["igst"] += _f(det.get("iamt"))
                                out["cgst"] += _f(det.get("camt"))
                                out["sgst"] += _f(det.get("samt"))
                                out["cess"] += _f(det.get("csamt"))
        for k in ("igst", "cgst", "sgst", "cess", "taxable_value", "credit_notes_tax"):
            if k in data:
                out[k] = _f(data[k])
        return out

    if doc_type == "gstr3b":
        out = _empty_gstr3b()
        sup = data.get("sup_details", {})
        if isinstance(sup, dict):
            osup = sup.get("osup_det", {})
            if isinstance(osup, dict):
                out["liab_igst"] += _f(osup.get("iamt"))
                out["liab_cgst"] += _f(osup.get("camt"))
                out["liab_sgst"] += _f(osup.get("samt"))
                out["liab_cess"] += _f(osup.get("csamt"))
        itc_elg = data.get("itc_elg", {})
        if isinstance(itc_elg, dict):
            net = itc_elg.get("itc_net", {})
            if isinstance(net, dict):
                out["itc_igst"] = _f(net.get("iamt"))
                out["itc_cgst"] = _f(net.get("camt"))
                out["itc_sgst"] = _f(net.get("samt"))
                out["itc_cess"] = _f(net.get("csamt"))
        tx_pmt = data.get("tx_pmt", {})
        if isinstance(tx_pmt, dict):
            for p in tx_pmt.get("tx_py", []):
                if not isinstance(p, dict):
                    continue
                if "igst" in p and isinstance(p["igst"], dict):
                    out["cash_igst"] += _f(p["igst"].get("tx"))
                    out["interest_fee"] += _f(p["igst"].get("intr"))
                    out["late_fee"] += _f(p["igst"].get("fee"))
                if "cgst" in p and isinstance(p["cgst"], dict):
                    out["cash_cgst"] += _f(p["cgst"].get("tx"))
                    out["interest_fee"] += _f(p["cgst"].get("intr"))
                    out["late_fee"] += _f(p["cgst"].get("fee"))
                if "sgst" in p and isinstance(p["sgst"], dict):
                    out["cash_sgst"] += _f(p["sgst"].get("tx"))
                    out["interest_fee"] += _f(p["sgst"].get("intr"))
                    out["late_fee"] += _f(p["sgst"].get("fee"))
                if "cess" in p and isinstance(p["cess"], dict):
                    out["cash_cess"] += _f(p["cess"].get("tx"))
        return out

    return _merge_section(_empty_tally(), data)


def _extract_rows_from_spreadsheet(file_bytes: bytes, filename: str) -> list[list[Any]]:
    low = (filename or "").lower()
    if low.endswith((".xlsx", ".xlsm")):
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
        rows: list[list[Any]] = []
        for sn in wb.sheetnames:
            rows.extend([list(r) for r in wb[sn].iter_rows(values_only=True)])
        return rows
    if low.endswith(".xls"):
        import xlrd
        wb = xlrd.open_workbook(file_contents=file_bytes)
        rows = []
        for si in range(wb.nsheets):
            sh = wb.sheet_by_index(si)
            rows.extend([[sh.cell_value(r, c) for c in range(sh.ncols)] for r in range(sh.nrows)])
        return rows
    if low.endswith(".csv"):
        return [r for r in csv.reader(io.StringIO(file_bytes.decode("utf-8-sig", errors="replace")))]
    return []


def _parse_spreadsheet_heuristics(rows: list[list[Any]], doc_type: str) -> dict[str, Any]:
    """Scan spreadsheet rows heuristically for GST tax head figures."""
    text_lines = []
    for r in rows:
        parts = [str(c).strip() for c in r if c is not None and str(c).strip() != ""]
        if parts:
            text_lines.append(" | ".join(parts))

    def _find_num_in_row(row_vals: list[Any], idx_pref: int = -1) -> float:
        nums = []
        for c in row_vals:
            v = _f(c)
            if v != 0.0:
                nums.append(v)
        if not nums:
            return 0.0
        return nums[idx_pref] if -len(nums) <= idx_pref < len(nums) else nums[-1]

    if doc_type == "tally":
        out = _empty_tally()
        for r in rows:
            line = " ".join(str(c or "") for c in r).lower()
            for h in HEADS:
                if f"output {h}" in line or f"{h} output" in line:
                    out[f"output_{h}"] += abs(_find_num_in_row(r))
                elif f"input {h}" in line or f"{h} input" in line:
                    out[f"input_{h}"] += abs(_find_num_in_row(r))
                elif "cash" in line and h in line:
                    out[f"cash_paid_{h}"] += abs(_find_num_in_row(r))
                elif "closing" in line and h in line:
                    out[f"closing_{h}"] = _find_num_in_row(r)
            if ("interest" in line or "late fee" in line) and "indirect" in line:
                out["interest_in_indirect_exp"] += abs(_find_num_in_row(r))
            elif "interest" in line or "late fee" in line:
                out["interest_in_gst_ledger"] += abs(_find_num_in_row(r))
        return out

    if doc_type == "gstr1":
        out = _empty_gstr1()
        for r in rows:
            line = " ".join(str(c or "") for c in r).lower()
            for h in HEADS:
                if h in line and ("total" in line or "summary" in line or "liability" in line or "tax" in line or line.strip().startswith(h)):
                    v = _find_num_in_row(r)
                    if v != 0 and out[h] == 0:
                        out[h] = abs(v)
        return out

    out = _empty_gstr3b()
    for r in rows:
        line = " ".join(str(c or "") for c in r).lower()
        if "3.1" in line or "outward taxable" in line:
            for h in HEADS:
                if h in line:
                    out[f"liab_{h}"] = abs(_find_num_in_row(r))
        elif "net itc" in line or "itc available" in line:
            for h in HEADS:
                if h in line:
                    out[f"itc_{h}"] = abs(_find_num_in_row(r))
        elif "interest" in line:
            out["interest_fee"] = max(out["interest_fee"], abs(_find_num_in_row(r)))
        elif "late fee" in line:
            out["late_fee"] = max(out["late_fee"], abs(_find_num_in_row(r)))
    return out


def _ai_extract_gst(file_bytes: bytes, filename: str, doc_type: str) -> tuple[dict[str, Any] | None, str]:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    if not api_key:
        return None, "Offline"

    if doc_type == "tally":
        schema_desc = json.dumps(_empty_tally())
        label = "TallyPrime GST Ledgers / Duties & Taxes Summary"
    elif doc_type == "gstr1":
        schema_desc = json.dumps(_empty_gstr1())
        label = "Filed GSTR-1 Outward Supplies Tax Summary"
    else:
        schema_desc = json.dumps(_empty_gstr3b())
        label = "Filed GSTR-3B Return (Table 3.1 Liability, Table 4 Net ITC, Table 6.1 Paid via ITC/Cash, Interest/Late Fee, Closing E-Credit Ledger)"

    prompt = (
        f"You are a Statutory GST Auditor. Extract exact INR tax figures from this {label}.\n"
        f"Return ONLY valid JSON matching these exact keys (numeric values only, 0 if absent):\n{schema_desc}"
    )

    low = (filename or "").lower()
    mime = "application/pdf" if low.endswith(".pdf") else (
        "image/png" if low.endswith(".png") else (
            "image/webp" if low.endswith(".webp") else "image/jpeg"
        )
    )
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        if low.endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
            contents = [types.Part.from_bytes(data=file_bytes, mime_type=mime), prompt]
        else:
            rows = _extract_rows_from_spreadsheet(file_bytes, filename)
            snippet = "\n".join(" | ".join(str(c or "") for c in r) for r in rows[:220])
            contents = [prompt + "\n\nDATA:\n" + snippet[:24000]]

        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=contents,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
        )
        txt = (resp.text or "").strip()
        if txt.startswith("```"):
            txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.I)
            txt = re.sub(r"\s*```$", "", txt)
        parsed = json.loads(txt.strip())
        if isinstance(parsed, dict):
            return parsed, "AI (Gemini)"
    except Exception:
        return None, "Offline Fallback"
    return None, "Offline"


def parse_gst_document(file_bytes: bytes, filename: str, doc_type: str) -> tuple[dict[str, Any], str]:
    """Parse Tally, GSTR-1, or GSTR-3B file (.json, .xlsx, .xls, .csv, .pdf, image) with AI fallback."""
    if doc_type not in {"tally", "gstr1", "gstr3b"}:
        raise ValueError("doc_type must be one of: tally, gstr1, gstr3b")

    low = (filename or "").lower()
    defaults = _empty_tally() if doc_type == "tally" else (_empty_gstr1() if doc_type == "gstr1" else _empty_gstr3b())

    if low.endswith(".json"):
        raw_obj = json.loads(file_bytes.decode("utf-8-sig", errors="replace"))
        parsed = _parse_gst_json(raw_obj, doc_type)
        merged = _merge_section(defaults, parsed)
        merged["filename"] = filename
        merged["source_mode"] = "Portal JSON"
        return merged, "Portal JSON"

    # Try AI extraction first for PDFs / images, or fallback when spreadsheet heuristics are empty
    if low.endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
        ai_obj, mode = _ai_extract_gst(file_bytes, filename, doc_type)
        if ai_obj:
            merged = _merge_section(defaults, ai_obj)
            merged["filename"] = filename
            merged["source_mode"] = mode
            return merged, mode
        merged = dict(defaults)
        merged["filename"] = filename
        merged["source_mode"] = "Scan Saved (Review Manually)"
        return merged, "Manual Entry Needed"

    rows = _extract_rows_from_spreadsheet(file_bytes, filename)
    heur = _parse_spreadsheet_heuristics(rows, doc_type)
    has_nonzero = any(isinstance(v, float) and v != 0.0 for v in heur.values())
    if has_nonzero:
        merged = _merge_section(defaults, heur)
        merged["filename"] = filename
        merged["source_mode"] = "Excel/CSV Auto-Parse"
        return merged, "Excel/CSV Auto-Parse"

    ai_obj, mode = _ai_extract_gst(file_bytes, filename, doc_type)
    if ai_obj:
        merged = _merge_section(defaults, ai_obj)
        merged["filename"] = filename
        merged["source_mode"] = mode
        return merged, mode

    merged = dict(defaults)
    merged["filename"] = filename
    merged["source_mode"] = "Review Manually"
    return merged, "Review Manually"


class GstRecoGroupStore:
    """Atomic JSON store for multi-company GST 3-way reconciliation audit records."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.records: list[dict[str, Any]] = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, list) else []
        except Exception:
            return []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.records, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def list_all(self, extra_companies: list[str] | None = None) -> dict[str, Any]:
        seen: dict[str, str] = {}
        for c in (extra_companies or []) + [r.get("company_name", "") for r in self.records]:
            cl = re.sub(r"\s+", " ", str(c or "").strip())
            if cl and cl.lower() not in seen:
                seen[cl.lower()] = cl
        recs = sorted(self.records, key=lambda x: (x.get("period") or "", x.get("company_name") or ""), reverse=True)
        return {
            "records": recs,
            "companies": sorted(seen.values(), key=lambda s: s.lower()),
        }

    def get(self, reco_id: str) -> dict[str, Any] | None:
        for r in self.records:
            if r.get("reco_id") == reco_id:
                return r
        return None

    def upsert(self, payload: dict[str, Any]) -> dict[str, Any]:
        company = str(payload.get("company_name") or "").strip()
        period = str(payload.get("period") or "").strip()
        if not company:
            raise ValueError("Company Name is required.")
        if not period:
            raise ValueError("Return Period (e.g. 2026-12 or FY 2026-27) is required.")

        rec_id = str(payload.get("reco_id") or "").strip()
        norm_key = f"{company.lower()}|{period.lower()}"
        existing_idx: int | None = None
        for i, r in enumerate(self.records):
            if (rec_id and r.get("reco_id") == rec_id) or (
                f"{(r.get('company_name') or '').lower()}|{(r.get('period') or '').lower()}" == norm_key
            ):
                existing_idx = i
                break

        rec = {
            "reco_id": self.records[existing_idx]["reco_id"] if existing_idx is not None else uuid.uuid4().hex[:10],
            "company_name": company,
            "gstin": str(payload.get("gstin") or "").strip().upper(),
            "period": period,
            "tally": _merge_section(_empty_tally(), payload.get("tally")),
            "gstr1": _merge_section(_empty_gstr1(), payload.get("gstr1")),
            "gstr3b": _merge_section(_empty_gstr3b(), payload.get("gstr3b")),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        rec["audit_report"] = run_gst_audit(rec)

        if existing_idx is not None:
            self.records[existing_idx] = rec
        else:
            self.records.append(rec)
        self._save()
        return rec

    def delete(self, reco_id: str) -> bool:
        before = len(self.records)
        self.records = [r for r in self.records if r.get("reco_id") != reco_id]
        if len(self.records) < before:
            self._save()
            return True
        return False
