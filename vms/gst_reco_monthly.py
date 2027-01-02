"""Persistent Monthly FY GST-RECO Matrix (Book & Portal: GSTR-3B vs GSTR-1) store and Excel exporter."""

from __future__ import annotations

import io
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

MONTHS = [
    "April", "May", "June", "July", "August", "September",
    "October", "November", "December", "January", "February", "March",
]
FIELDS = ("b3_taxable", "b3_cgst", "b3_sgst", "b3_igst", "b1_taxable", "b1_cgst", "b1_sgst", "b1_igst")
INPUT_FIELDS = ("p3_cgst", "p3_sgst", "p3_igst", "bk_cgst", "bk_sgst", "bk_igst")
INDIAN_FMT = "#,##,##0.00"


def _f(val: Any) -> float:
    if val is None or val == "":
        return 0.0
    if isinstance(val, (int, float)):
        return round(float(val), 2)
    s = str(val).strip()
    if not s or s.lower() in {"-", "—", "–", "nil"}:
        return 0.0
    s = s.replace(",", "").replace("₹", "").replace(" ", "").strip()
    try:
        return round(float(s), 2)
    except Exception:
        return 0.0


def _empty_month_row(month: str) -> dict[str, Any]:
    row: dict[str, Any] = {"month": month}
    for k in FIELDS:
        row[k] = 0.0
    return row


def _normalize_rows(raw_rows: Any) -> list[dict[str, Any]]:
    by_mo: dict[str, dict[str, Any]] = {}
    if isinstance(raw_rows, list):
        for r in raw_rows:
            if not isinstance(r, dict):
                continue
            m = str(r.get("month") or "").strip().lower()
            if m:
                by_mo[m] = r
    out: list[dict[str, Any]] = []
    for mo in MONTHS:
        src = by_mo.get(mo.lower())
        row = _empty_month_row(mo)
        if src:
            for k in FIELDS:
                row[k] = _f(src.get(k))
        out.append(row)
    return out


def _normalize_input_rows(raw_rows: Any) -> list[dict[str, Any]]:
    by_mo: dict[str, dict[str, Any]] = {}
    if isinstance(raw_rows, list):
        for r in raw_rows:
            if not isinstance(r, dict):
                continue
            m = str(r.get("month") or "").strip().lower()
            if m:
                by_mo[m] = r
    out: list[dict[str, Any]] = []
    for mo in MONTHS:
        src = by_mo.get(mo.lower())
        row: dict[str, Any] = {"month": mo}
        for k in INPUT_FIELDS:
            row[k] = _f(src.get(k)) if src else 0.0
        out.append(row)
    return out


def _normalize_itc_invoices(raw_list: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(raw_list, list):
        return out
    for r in raw_list:
        if not isinstance(r, dict):
            continue
        out.append({
            "inv_date": str(r.get("inv_date") or "").strip(),
            "inv_no": str(r.get("inv_no") or "").strip(),
            "supplier_name": str(r.get("supplier_name") or "").strip(),
            "gstin": str(r.get("gstin") or "").strip().upper(),
            "taxable": _f(r.get("taxable")),
            "cgst": _f(r.get("cgst")),
            "sgst": _f(r.get("sgst")),
            "igst": _f(r.get("igst")),
            "month": str(r.get("month") or "").strip(),
            "remarks": str(r.get("remarks") or "").strip(),
        })
    return out


class GstRecoMonthlyStore:
    """Atomic JSON store for company-FY monthly GST-RECO matrices."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.items: dict[str, dict[str, Any]] = self._load()

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except Exception:
            return {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def _key(company: str, fy: str) -> str:
        c = re.sub(r"\s+", " ", str(company or "").strip()).lower()
        y = re.sub(r"\s+", "", str(fy or "").strip()).lower()
        return f"{c}|{y}"

    def list_companies_and_keys(self, extra_companies: list[str] | None = None) -> dict[str, Any]:
        seen: dict[str, str] = {}
        for c in (extra_companies or []) + [v.get("company_name", "") for v in self.items.values()]:
            cl = re.sub(r"\s+", " ", str(c or "").strip())
            if cl and cl.lower() not in seen:
                seen[cl.lower()] = cl
        saved_meta = [
            {
                "key": k,
                "company_name": v.get("company_name", ""),
                "fy": v.get("fy", ""),
                "updated_at": v.get("updated_at", ""),
            }
            for k, v in self.items.items()
        ]
        saved_meta.sort(key=lambda x: (x["fy"], x["company_name"]), reverse=True)
        return {
            "companies": sorted(seen.values(), key=lambda s: s.lower()),
            "saved": saved_meta,
        }

    def get(self, company: str, fy: str) -> dict[str, Any]:
        k = self._key(company, fy)
        rec = self.items.get(k)
        if rec:
            return {
                "company_name": rec.get("company_name", company),
                "fy": rec.get("fy", fy),
                "gstin": rec.get("gstin", ""),
                "book_rows": _normalize_rows(rec.get("book_rows")),
                "portal_rows": _normalize_rows(rec.get("portal_rows")),
                "input_rows": _normalize_input_rows(rec.get("input_rows")),
                "itc_invoices": _normalize_itc_invoices(rec.get("itc_invoices")),
                "updated_at": rec.get("updated_at", ""),
                "exists": True,
            }
        return {
            "company_name": company.strip(),
            "fy": fy.strip(),
            "gstin": "",
            "book_rows": _normalize_rows([]),
            "portal_rows": _normalize_rows([]),
            "input_rows": _normalize_input_rows([]),
            "itc_invoices": [],
            "updated_at": "",
            "exists": False,
        }

    def upsert(self, payload: dict[str, Any]) -> dict[str, Any]:
        company = re.sub(r"\s+", " ", str(payload.get("company_name") or "").strip())
        fy = str(payload.get("fy") or "").strip()
        if not company:
            raise ValueError("Company Name is required.")
        if not fy:
            raise ValueError("Financial Year (FY) is required.")
        k = self._key(company, fy)
        existing = self.items.get(k) or {}
        rec = {
            "company_name": company,
            "fy": fy,
            "gstin": str(payload.get("gstin") or existing.get("gstin") or "").strip().upper(),
            "book_rows": _normalize_rows(payload["book_rows"]) if "book_rows" in payload else _normalize_rows(existing.get("book_rows")),
            "portal_rows": _normalize_rows(payload["portal_rows"]) if "portal_rows" in payload else _normalize_rows(existing.get("portal_rows")),
            "input_rows": _normalize_input_rows(payload["input_rows"]) if "input_rows" in payload else _normalize_input_rows(existing.get("input_rows")),
            "itc_invoices": _normalize_itc_invoices(payload["itc_invoices"]) if "itc_invoices" in payload else _normalize_itc_invoices(existing.get("itc_invoices")),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self.items[k] = rec
        self._save()
        return {**rec, "exists": True}

    def import_from_excel(self, file_bytes: bytes, filename: str, company: str = "", fy: str = "2026-27") -> dict[str, Any]:
        """Parse a GST-RECO Excel workbook (.xlsx/.xls/.csv) with OUTPUT, INPUT, and ITC Invoices sheets."""
        import csv as _csv
        low = (filename or "").lower()
        sheets: list[tuple[str, list[list[Any]]]] = []
        if low.endswith((".xlsx", ".xlsm")):
            from openpyxl import load_workbook as _lwb
            wb = _lwb(io.BytesIO(file_bytes), data_only=True)
            for sn in wb.sheetnames:
                sheets.append((sn, [list(r) for r in wb[sn].iter_rows(values_only=True)]))
        elif low.endswith(".xls"):
            import xlrd
            wb = xlrd.open_workbook(file_contents=file_bytes)
            for si in range(wb.nsheets):
                sh = wb.sheet_by_index(si)
                sheets.append((sh.name, [[sh.cell_value(r, c) for c in range(sh.ncols)] for r in range(sh.nrows)]))
        elif low.endswith(".csv"):
            sheets.append((Path(filename).stem, [r for r in _csv.reader(io.StringIO(file_bytes.decode("utf-8-sig", errors="replace")))]))
        elif low.endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
            sheets = []
        else:
            raise ValueError("Unsupported format. Please upload .xlsx, .xlsm, .xls, .csv, .pdf, or image.")

        mo_lookup = {m.lower(): i for i, m in enumerate(MONTHS)}
        book_rows = _normalize_rows([])
        portal_rows = _normalize_rows([])
        input_rows = _normalize_input_rows([])
        itc_invoices: list[dict[str, Any]] = []
        detected_co = company.strip()
        parsed_counts = {"output_book": 0, "output_portal": 0, "input": 0, "itc_invoices": 0}

        for sname, rows in sheets:
            sn_low = sname.strip().lower()
            # Try extracting company name from row 1 title like "GST-RECO (BLA Textiles)"
            if not detected_co and rows:
                tline = " ".join(str(c or "") for c in rows[0])
                m = re.search(r"GST[-\s]*RECO\s*\(([^)]+)\)", tline, re.I)
                if m:
                    detected_co = m.group(1).strip()

            if "output" in sn_low:
                section = "book"
                for r in rows:
                    joined = " ".join(str(c or "") for c in r).lower()
                    if "portal" in joined:
                        section = "portal"
                        continue
                    if "book" in joined and "gstr" in joined:
                        section = "book"
                        continue
                    first = str(r[0] or "").strip().lower() if r else ""
                    if first in mo_lookup:
                        idx = mo_lookup[first]
                        target = book_rows if section == "book" else portal_rows
                        vals = [_f(r[c]) if c < len(r) else 0.0 for c in range(1, 9)]
                        for fi, fk in enumerate(FIELDS):
                            target[idx][fk] = vals[fi]
                        if any(v != 0 for v in vals):
                            parsed_counts["output_book" if section == "book" else "output_portal"] += 1

            elif "input" in sn_low:
                for r in rows:
                    first = str(r[0] or "").strip().lower() if r else ""
                    if first in mo_lookup:
                        idx = mo_lookup[first]
                        vals = [_f(r[c]) if c < len(r) else 0.0 for c in range(1, 7)]
                        for fi, fk in enumerate(INPUT_FIELDS):
                            input_rows[idx][fk] = vals[fi]
                        if any(v != 0 for v in vals):
                            parsed_counts["input"] += 1

            elif "itc" in sn_low or "invoice" in sn_low:
                hdr_idx = None
                cols: dict[str, int] = {}
                for ri in range(min(10, len(rows))):
                    hv = [str(c or "").strip().lower() for c in rows[ri]]
                    hj = " | ".join(hv)
                    if ("supplier" in hj or "party" in hj) and ("gstin" in hj or "taxable" in hj or "cgst" in hj or "igst" in hj):
                        hdr_idx = ri
                        for ci, h in enumerate(hv):
                            if "month" in h: cols["month"] = ci
                            elif "date" in h: cols["inv_date"] = ci
                            elif "inv" in h and "no" in h: cols["inv_no"] = ci
                            elif "supplier" in h or "party" in h or "name" in h: cols["supplier_name"] = ci
                            elif "gstin" in h: cols["gstin"] = ci
                            elif "taxable" in h: cols["taxable"] = ci
                            elif "cgst" in h: cols["cgst"] = ci
                            elif "sgst" in h: cols["sgst"] = ci
                            elif "igst" in h: cols["igst"] = ci
                            elif "remark" in h: cols["remarks"] = ci
                        break
                if hdr_idx is not None:
                    for r in rows[hdr_idx + 1:]:
                        def _gv(k: str) -> str:
                            ci = cols.get(k)
                            return "" if ci is None or ci >= len(r) or r[ci] is None else str(r[ci]).strip()
                        sup = _gv("supplier_name")
                        if not sup or sup.lower() in {"total", "grand total"}:
                            continue
                        itc_invoices.append({
                            "month": _gv("month") or "April",
                            "inv_date": _gv("inv_date"),
                            "inv_no": _gv("inv_no"),
                            "supplier_name": sup,
                            "gstin": _gv("gstin").upper(),
                            "taxable": _f(_gv("taxable")),
                            "cgst": _f(_gv("cgst")),
                            "sgst": _f(_gv("sgst")),
                            "igst": _f(_gv("igst")),
                            "remarks": _gv("remarks"),
                        })
                        parsed_counts["itc_invoices"] += 1

        # If standard parsing found 0 figures (or PDF/Image uploaded), use Gemini AI to extract into exact structure
        if sum(parsed_counts.values()) == 0 or low.endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
            ai_res = self._ai_extract_monthly(file_bytes, filename, sheets)
            if ai_res:
                if ai_res.get("company_name") and not detected_co:
                    detected_co = str(ai_res["company_name"]).strip()
                if isinstance(ai_res.get("book_rows"), list) and ai_res["book_rows"]:
                    book_rows = _normalize_rows(ai_res["book_rows"])
                    parsed_counts["output_book"] = sum(1 for r in book_rows if any(r[k] for k in FIELDS))
                if isinstance(ai_res.get("portal_rows"), list) and ai_res["portal_rows"]:
                    portal_rows = _normalize_rows(ai_res["portal_rows"])
                    parsed_counts["output_portal"] = sum(1 for r in portal_rows if any(r[k] for k in FIELDS))
                if isinstance(ai_res.get("input_rows"), list) and ai_res["input_rows"]:
                    input_rows = _normalize_input_rows(ai_res["input_rows"])
                    parsed_counts["input"] = sum(1 for r in input_rows if any(r[k] for k in INPUT_FIELDS))
                if isinstance(ai_res.get("itc_invoices"), list) and ai_res["itc_invoices"]:
                    itc_invoices = _normalize_itc_invoices(ai_res["itc_invoices"])
                    parsed_counts["itc_invoices"] = len(itc_invoices)

        if not detected_co:
            detected_co = Path(filename).stem
        rec = self.upsert({
            "company_name": detected_co,
            "fy": fy or "2026-27",
            "book_rows": book_rows,
            "portal_rows": portal_rows,
            "input_rows": input_rows,
            "itc_invoices": itc_invoices,
        })
        return {"record": rec, "parsed_counts": parsed_counts}

    @staticmethod
    def _ai_extract_monthly(file_bytes: bytes, filename: str, sheets: list[tuple[str, list[list[Any]]]]) -> dict[str, Any] | None:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
        if not api_key:
            return None
        prompt = (
            "You are a Chartered Accountant / Statutory GST Auditor. Extract all GST-RECO figures from the provided file into JSON with EXACT keys:\n"
            "{\n"
            '  "company_name": string,\n'
            '  "book_rows": [{"month":"April".."March","b3_taxable":0,"b3_cgst":0,"b3_sgst":0,"b3_igst":0,"b1_taxable":0,"b1_cgst":0,"b1_sgst":0,"b1_igst":0}],\n'
            '  "portal_rows": [{"month":"April".."March","b3_taxable":0,"b3_cgst":0,"b3_sgst":0,"b3_igst":0,"b1_taxable":0,"b1_cgst":0,"b1_sgst":0,"b1_igst":0}],\n'
            '  "input_rows": [{"month":"April".."March","p3_cgst":0,"p3_sgst":0,"p3_igst":0,"bk_cgst":0,"bk_sgst":0,"bk_igst":0}],\n'
            '  "itc_invoices": [{"month":"April","inv_date":"YYYY-MM-DD","inv_no":"","supplier_name":"","gstin":"","taxable":0,"cgst":0,"sgst":0,"igst":0,"remarks":""}]\n'
            "}\nReturn ONLY valid JSON, numeric amounts without commas."
        )
        low = (filename or "").lower()
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=api_key)
            if low.endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
                mime = "application/pdf" if low.endswith(".pdf") else ("image/png" if low.endswith(".png") else "image/jpeg")
                contents = [types.Part.from_bytes(data=file_bytes, mime_type=mime), prompt]
            else:
                text_dump = []
                for sn, rows in sheets[:8]:
                    text_dump.append(f"=== SHEET: {sn} ===")
                    for r in rows[:120]:
                        text_dump.append(" | ".join(str(c or "") for c in r))
                contents = [prompt + "\n\nDATA:\n" + "\n".join(text_dump)[:28000]]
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
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None


def export_gst_reco_monthly_excel(rec: dict[str, Any]) -> bytes:
    """Export Monthly GST-RECO matrix matching Book & Portal GSTR-3B vs GSTR-1 layout with live formulas."""
    wb = Workbook()
    ws = wb.active
    company = rec.get("company_name") or "Company"
    fy = rec.get("fy") or "2026-27"
    gstin = rec.get("gstin") or ""
    ws.title = "OUTPUT"

    thin = Side(style="thin", color="94A3B8")
    med = Side(style="medium", color="0F172A")
    border_thin = Border(left=thin, right=thin, top=thin, bottom=thin)
    border_tot = Border(left=thin, right=thin, top=med, bottom=med)

    navy = PatternFill("solid", fgColor="0F172A")
    blue_hdr = PatternFill("solid", fgColor="1E3A8A")
    teal_hdr = PatternFill("solid", fgColor="0F766E")
    amber_hdr = PatternFill("solid", fgColor="C2410C")
    red_hdr = PatternFill("solid", fgColor="B91C1C")
    sub_hdr = PatternFill("solid", fgColor="DBEAFE")
    tot_fill = PatternFill("solid", fgColor="EEF2FF")
    zebra = PatternFill("solid", fgColor="F8FAFC")

    # Title Row
    ws.merge_cells("A1:N1")
    title_txt = f"GST-RECO ({company}) — FY {fy}" + (f"   |   GSTIN: {gstin}" if gstin else "")
    ws["A1"] = title_txt
    ws["A1"].fill = navy
    ws["A1"].font = Font(name="Calibri", size=13.5, bold=True, color="FFFFFF")
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 28

    def _write_matrix(start_row: int, left_title: str, right_title: str, rows_data: list[dict[str, Any]], left_fill: PatternFill, right_fill: PatternFill) -> int:
        # Group header row
        ws.cell(row=start_row, column=1, value="").fill = navy
        ws.merge_cells(start_row=start_row, start_column=2, end_row=start_row, end_column=5)
        ws.cell(row=start_row, column=2, value=left_title).fill = left_fill
        ws.merge_cells(start_row=start_row, start_column=6, end_row=start_row, end_column=9)
        ws.cell(row=start_row, column=6, value=right_title).fill = right_fill
        ws.merge_cells(start_row=start_row, start_column=10, end_row=start_row, end_column=13)
        ws.cell(row=start_row, column=10, value="DIFFERENCE (3B − 1)").fill = amber_hdr
        ws.cell(row=start_row, column=14, value="TOTAL DIFF").fill = red_hdr
        for ci in range(1, 15):
            c = ws.cell(row=start_row, column=ci)
            c.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = border_thin
        ws.row_dimensions[start_row].height = 22

        # Sub-header row
        hdr_row = start_row + 1
        sub_labels = [
            "MONTH",
            "Taxable Value", "CGST", "SGST", "IGST",
            "Taxable Value", "CGST", "SGST", "IGST",
            "Taxable Value", "CGST", "SGST", "IGST",
            "TAX DIFF",
        ]
        for ci, lbl in enumerate(sub_labels, start=1):
            c = ws.cell(row=hdr_row, column=ci, value=lbl)
            c.fill = sub_hdr
            c.font = Font(name="Calibri", size=9.5, bold=True, color="0F172A")
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = border_thin
        ws.row_dimensions[hdr_row].height = 20

        # 12 month rows
        first_data = hdr_row + 1
        for i, mrow in enumerate(rows_data):
            rr = first_data + i
            ws.cell(row=rr, column=1, value=mrow.get("month", MONTHS[i]).upper()).font = Font(bold=True, size=9.5)
            ws.cell(row=rr, column=1).alignment = Alignment(horizontal="left", vertical="center")
            ws.cell(row=rr, column=2, value=float(mrow.get("b3_taxable") or 0))
            ws.cell(row=rr, column=3, value=float(mrow.get("b3_cgst") or 0))
            ws.cell(row=rr, column=4, value=float(mrow.get("b3_sgst") or 0))
            ws.cell(row=rr, column=5, value=float(mrow.get("b3_igst") or 0))
            ws.cell(row=rr, column=6, value=float(mrow.get("b1_taxable") or 0))
            ws.cell(row=rr, column=7, value=float(mrow.get("b1_cgst") or 0))
            ws.cell(row=rr, column=8, value=float(mrow.get("b1_sgst") or 0))
            ws.cell(row=rr, column=9, value=float(mrow.get("b1_igst") or 0))
            # Live Difference formulas
            ws.cell(row=rr, column=10, value=f"=B{rr}-F{rr}")
            ws.cell(row=rr, column=11, value=f"=C{rr}-G{rr}")
            ws.cell(row=rr, column=12, value=f"=D{rr}-H{rr}")
            ws.cell(row=rr, column=13, value=f"=E{rr}-I{rr}")
            # Live Row Total Tax Diff
            ws.cell(row=rr, column=14, value=f"=SUM(K{rr}:M{rr})")
            for ci in range(1, 15):
                c = ws.cell(row=rr, column=ci)
                c.border = border_thin
                if ci >= 2:
                    c.number_format = INDIAN_FMT
                    c.alignment = Alignment(horizontal="right", vertical="center")
                if i % 2 == 1:
                    c.fill = zebra
            ws.row_dimensions[rr].height = 18

        tot_r = first_data + len(rows_data)
        ws.cell(row=tot_r, column=1, value="TOTAL").alignment = Alignment(horizontal="left", vertical="center")
        for ci in range(2, 15):
            cl = get_column_letter(ci)
            c = ws.cell(row=tot_r, column=ci, value=f"=SUM({cl}{first_data}:{cl}{tot_r - 1})")
            c.number_format = INDIAN_FMT
            c.alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 15):
            c = ws.cell(row=tot_r, column=ci)
            c.fill = tot_fill
            c.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
            c.border = border_tot
        ws.row_dimensions[tot_r].height = 20
        return tot_r

    end1 = _write_matrix(
        start_row=3,
        left_title="OUTPUT AS PER BOOK — GSTR-3B",
        right_title="OUTPUT AS PER BOOK — GSTR-1",
        rows_data=_normalize_rows(rec.get("book_rows")),
        left_fill=blue_hdr,
        right_fill=teal_hdr,
    )
    _write_matrix(
        start_row=end1 + 2,
        left_title="OUTPUT AS PER GST PORTAL — GSTR-3B",
        right_title="OUTPUT AS PER GST PORTAL — GSTR-1",
        rows_data=_normalize_rows(rec.get("portal_rows")),
        left_fill=teal_hdr,
        right_fill=blue_hdr,
    )

    widths = [14, 15, 13, 13, 13, 15, 13, 13, 13, 14, 12, 12, 12, 14]
    for ci, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w
    ws.freeze_panes = "B5"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    # Sheet 2: INPUT (Portal GSTR-3B vs Books)
    ws_in = wb.create_sheet("INPUT")
    ws_in.merge_cells("A1:K1")
    ws_in["A1"] = f"GST-RECO ({company}) — INPUT ITC — FY {fy}"
    ws_in["A1"].fill = navy
    ws_in["A1"].font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
    ws_in["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_in.row_dimensions[1].height = 26

    ws_in.cell(row=3, column=1, value="").fill = navy
    ws_in.merge_cells("B3:D3")
    ws_in["B3"] = "INPUT AS PER GST PORTAL-3B"
    ws_in["B3"].fill = teal_hdr
    ws_in.merge_cells("E3:G3")
    ws_in["E3"] = "INPUT AS PER BOOKS (TALLY)"
    ws_in["E3"].fill = blue_hdr
    ws_in.merge_cells("H3:J3")
    ws_in["H3"] = "DIFFERENCE (PORTAL − BOOK)"
    ws_in["H3"].fill = amber_hdr
    ws_in["K3"] = "TOTAL DIFF"
    ws_in["K3"].fill = red_hdr
    for ci in range(1, 12):
        c = ws_in.cell(row=3, column=ci)
        c.font = Font(bold=True, color="FFFFFF", size=10)
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_thin
    in_hdrs = ["MONTH", "CGST", "SGST", "IGST", "CGST", "SGST", "IGST", "CGST", "SGST", "IGST", "TAX DIFF"]
    for ci, lbl in enumerate(in_hdrs, start=1):
        c = ws_in.cell(row=4, column=ci, value=lbl)
        c.fill = sub_hdr
        c.font = Font(bold=True, size=9.5, color="0F172A")
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_thin
    in_rows = _normalize_input_rows(rec.get("input_rows"))
    for i, mr in enumerate(in_rows):
        rr = 5 + i
        ws_in.cell(row=rr, column=1, value=mr["month"].upper()).font = Font(bold=True, size=9.5)
        ws_in.cell(row=rr, column=2, value=mr["p3_cgst"])
        ws_in.cell(row=rr, column=3, value=mr["p3_sgst"])
        ws_in.cell(row=rr, column=4, value=mr["p3_igst"])
        ws_in.cell(row=rr, column=5, value=mr["bk_cgst"])
        ws_in.cell(row=rr, column=6, value=mr["bk_sgst"])
        ws_in.cell(row=rr, column=7, value=mr["bk_igst"])
        ws_in.cell(row=rr, column=8, value=f"=B{rr}-E{rr}")
        ws_in.cell(row=rr, column=9, value=f"=C{rr}-F{rr}")
        ws_in.cell(row=rr, column=10, value=f"=D{rr}-G{rr}")
        ws_in.cell(row=rr, column=11, value=f"=SUM(H{rr}:J{rr})")
        for ci in range(1, 12):
            c = ws_in.cell(row=rr, column=ci)
            c.border = border_thin
            if ci >= 2:
                c.number_format = INDIAN_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            if i % 2 == 1:
                c.fill = zebra
    ws_in.cell(row=17, column=1, value="TOTAL").font = Font(bold=True)
    for ci in range(2, 12):
        cl = get_column_letter(ci)
        c = ws_in.cell(row=17, column=ci, value=f"=SUM({cl}5:{cl}16)")
        c.number_format = INDIAN_FMT
        c.alignment = Alignment(horizontal="right", vertical="center")
    for ci in range(1, 12):
        c = ws_in.cell(row=17, column=ci)
        c.fill = tot_fill
        c.font = Font(bold=True, size=10)
        c.border = border_tot
    for ci, w in enumerate([14, 14, 14, 14, 14, 14, 14, 13, 13, 13, 14], start=1):
        ws_in.column_dimensions[get_column_letter(ci)].width = w
    ws_in.page_setup.orientation = ws_in.ORIENTATION_LANDSCAPE
    ws_in.page_setup.fitToWidth = 1
    ws_in.sheet_properties.pageSetUpPr.fitToPage = True

    # Sheet 3: ITC Invoices
    ws_inv = wb.create_sheet("ITC Invoices")
    ws_inv.merge_cells("A1:J1")
    ws_inv["A1"] = f"ITC INVOICES REGISTER — {company} (FY {fy})"
    ws_inv["A1"].fill = navy
    ws_inv["A1"].font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
    ws_inv["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    inv_hdrs = ["Month", "Inv Date", "Invoice No.", "Supplier Name", "GSTIN", "Taxable (₹)", "CGST (₹)", "SGST (₹)", "IGST (₹)", "Remarks"]
    for ci, lbl in enumerate(inv_hdrs, start=1):
        c = ws_inv.cell(row=3, column=ci, value=lbl)
        c.fill = teal_hdr
        c.font = Font(bold=True, color="FFFFFF", size=9.5)
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_thin
    invs = _normalize_itc_invoices(rec.get("itc_invoices"))
    for i, iv in enumerate(invs):
        rr = 4 + i
        vals = [iv["month"], iv["inv_date"], iv["inv_no"], iv["supplier_name"], iv["gstin"], iv["taxable"], iv["cgst"], iv["sgst"], iv["igst"], iv["remarks"]]
        for ci, v in enumerate(vals, start=1):
            c = ws_inv.cell(row=rr, column=ci, value=v)
            c.border = border_thin
            if ci in (6, 7, 8, 9):
                c.number_format = INDIAN_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
    if invs:
        tr = 4 + len(invs)
        ws_inv.merge_cells(start_row=tr, start_column=1, end_row=tr, end_column=5)
        ws_inv.cell(row=tr, column=1, value="TOTAL").alignment = Alignment(horizontal="right", vertical="center")
        for ci in (6, 7, 8, 9):
            cl = get_column_letter(ci)
            c = ws_inv.cell(row=tr, column=ci, value=f"=SUM({cl}4:{cl}{tr - 1})")
            c.number_format = INDIAN_FMT
            c.alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 11):
            c = ws_inv.cell(row=tr, column=ci)
            c.fill = tot_fill
            c.font = Font(bold=True, size=10)
            c.border = border_tot
    for ci, w in enumerate([12, 12, 16, 28, 18, 14, 12, 12, 12, 24], start=1):
        ws_inv.column_dimensions[get_column_letter(ci)].width = w
    ws_inv.page_setup.orientation = ws_inv.ORIENTATION_LANDSCAPE
    ws_inv.page_setup.fitToWidth = 1
    ws_inv.sheet_properties.pageSetUpPr.fitToPage = True

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
