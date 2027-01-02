"""Persistent multi-company TDS Register (Group Companies) with AI upload & presentation Excel export."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

INDIAN_FMT = "#,##,##0.00"
_thin = Side(style="thin", color="CBD5E1")
_med = Side(style="medium", color="0F172A")
THIN_BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
TOTAL_BORDER = Border(left=_thin, right=_thin, top=_med, bottom=_med)


def _to_float(val: Any) -> float:
    if val is None or val == "":
        return 0.0
    if isinstance(val, (int, float)):
        return round(float(val), 2)
    s = str(val).strip()
    if not s or s.lower() in {"-", "—", "–", "nil", "na", "n/a", "slab"}:
        return 0.0
    s = s.replace(",", "").replace("₹", "").replace("Rs.", "").replace(" ", "").replace("%", "").strip()
    try:
        return round(float(s), 2)
    except Exception:
        return 0.0


def _fmt_rate(val: Any) -> str:
    if val is None or val == "":
        return ""
    if isinstance(val, (int, float)):
        n = float(val)
        pct = n * 100.0 if 0 < n < 1 else n
        return f"{pct:.2f}%"
    s = str(val).strip()
    if not s:
        return ""
    if s.lower() == "slab":
        return "Slab"
    if s.endswith("%"):
        try:
            return f"{float(s[:-1].strip()):.2f}%"
        except Exception:
            return s
    try:
        n = float(s)
        pct = n * 100.0 if 0 < n < 1 else n
        return f"{pct:.2f}%"
    except Exception:
        return s


def _fmt_date_str(val: Any) -> str:
    if val is None or val == "":
        return ""
    if isinstance(val, datetime):
        return val.strftime("%d/%b/%Y")
    if isinstance(val, (int, float)) and 30000 < val < 80000:
        try:
            d = datetime(1899, 12, 30) + timedelta(days=int(val))
            return d.strftime("%d/%b/%Y")
        except Exception:
            pass
    return str(val).strip()


def _normalize_month(val: Any) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    low = s.lower()[:3]
    mp = {
        "apr": "April", "may": "May", "jun": "June", "jul": "July",
        "aug": "Aug", "sep": "Sep", "oct": "Oct", "nov": "Nov",
        "dec": "Dec", "jan": "Jan", "feb": "Feb", "mar": "Mar",
    }
    return mp.get(low, s)


def _calc_tds(amount: float, rate_str: str, existing_tds: float) -> float:
    if existing_tds > 0:
        return round(existing_tds, 2)
    rs = (rate_str or "").strip().lower()
    if not rs or rs == "slab":
        return round(existing_tds, 2)
    try:
        pct = float(rs.replace("%", "").strip())
        return round(amount * (pct / 100.0), 0)
    except Exception:
        return round(existing_tds, 2)


class TdsGroupStore:
    """Atomic JSON store for multi-company TDS deduction master data."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.items: list[dict[str, Any]] = self._load()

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
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def list_all(self, extra_companies: list[str] | None = None) -> dict[str, Any]:
        seen_co: dict[str, str] = {}
        for c in (extra_companies or []) + [x.get("company_name", "") for x in self.items]:
            cl = re.sub(r"\s+", " ", str(c or "").strip())
            if cl and cl.lower() not in seen_co:
                seen_co[cl.lower()] = cl
        months_order = {"April": 1, "May": 2, "June": 3, "July": 4, "Aug": 5, "Sep": 6, "Oct": 7, "Nov": 8, "Dec": 9, "Jan": 10, "Feb": 11, "Mar": 12}
        months = sorted({(x.get("month") or "").strip() for x in self.items if (x.get("month") or "").strip()}, key=lambda m: months_order.get(m, 99))
        natures = sorted({(x.get("nature") or "").strip() for x in self.items if (x.get("nature") or "").strip()})
        sections = sorted({(x.get("section_code") or "").strip() for x in self.items if (x.get("section_code") or "").strip()})
        tot_amt = round(sum(float(x.get("amount_credited") or 0) for x in self.items), 2)
        tot_tds = round(sum(float(x.get("tds_amount") or 0) for x in self.items), 2)
        pan_missing = sum(1 for x in self.items if str(x.get("pan") or "").strip().upper() in {"", "NA", "N/A", "NONE", "-"})
        return {
            "records": self.items,
            "companies": sorted(seen_co.values(), key=lambda s: s.lower()),
            "months": months,
            "natures": natures,
            "sections": sections,
            "summary": {
                "count": len(self.items),
                "total_amount": tot_amt,
                "total_tds": tot_tds,
                "pan_missing": pan_missing,
            },
        }

    def _build_record(self, payload: dict[str, Any], tds_id: str = "") -> dict[str, Any]:
        company = re.sub(r"\s+", " ", str(payload.get("company_name") or "").strip())
        deductee = re.sub(r"\s+", " ", str(payload.get("deductee_name") or "").strip())
        if not company:
            raise ValueError("Company Name is required.")
        if not deductee:
            raise ValueError("Deductee Name is required.")
        amt = _to_float(payload.get("amount_credited"))
        rate_str = _fmt_rate(payload.get("tds_rate"))
        tds_amt = _calc_tds(amt, rate_str, _to_float(payload.get("tds_amount")))
        return {
            "tds_id": tds_id or uuid.uuid4().hex[:10],
            "company_name": company,
            "deductee_name": deductee,
            "pan": str(payload.get("pan") or "").strip().upper() or "NA",
            "amount_credited": amt,
            "date_credited": _fmt_date_str(payload.get("date_credited")),
            "month": _normalize_month(payload.get("month")),
            "payment_code": str(payload.get("payment_code") or "").strip(),
            "nature": str(payload.get("nature") or "").strip(),
            "tds_rate": rate_str,
            "tds_amount": tds_amt,
            "section_code": str(payload.get("section_code") or "").strip(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    def add(self, payload: dict[str, Any]) -> dict[str, Any]:
        rec = self._build_record(payload)
        self.items.append(rec)
        self._save()
        return rec

    def update(self, tds_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        for i, item in enumerate(self.items):
            if item.get("tds_id") == tds_id:
                rec = self._build_record(payload, tds_id=tds_id)
                self.items[i] = rec
                self._save()
                return rec
        return None

    def delete(self, tds_id: str) -> bool:
        before = len(self.items)
        self.items = [x for x in self.items if x.get("tds_id") != tds_id]
        if len(self.items) < before:
            self._save()
            return True
        return False

    def delete_many(self, tds_ids: list[str] | None = None, clear_all: bool = False) -> int:
        before = len(self.items)
        if clear_all:
            self.items = []
        elif tds_ids:
            id_set = {str(x) for x in tds_ids if x}
            self.items = [x for x in self.items if x.get("tds_id") not in id_set]
        removed = before - len(self.items)
        if removed > 0:
            self._save()
        return removed

    def import_from_file(self, file_bytes: bytes, filename: str, replace: bool = False) -> dict[str, Any]:
        """Parse TDS Master Data from .xlsx, .xlsm, .xls, .csv, .pdf, or image (with Gemini AI fallback)."""
        low = (filename or "").lower()
        rows: list[list[Any]] = []
        is_media = low.endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp"))
        if low.endswith((".xlsx", ".xlsm")):
            wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
            for sn in wb.sheetnames:
                rows.extend([list(r) for r in wb[sn].iter_rows(values_only=True)])
        elif low.endswith(".xls"):
            import xlrd
            wb = xlrd.open_workbook(file_contents=file_bytes)
            for si in range(wb.nsheets):
                sh = wb.sheet_by_index(si)
                rows.extend([[sh.cell_value(r, c) for c in range(sh.ncols)] for r in range(sh.nrows)])
        elif low.endswith(".csv"):
            rows = [r for r in csv.reader(io.StringIO(file_bytes.decode("utf-8-sig", errors="replace")))]
        elif not is_media:
            raise ValueError("Unsupported format. Please upload .xlsx, .xlsm, .xls, .csv, .pdf, or image.")

        extracted: list[dict[str, Any]] = []
        hdr_idx = None
        cols: dict[str, int] = {}
        if not is_media:
            for ri in range(min(10, len(rows))):
                vals = [str(c or "").strip().lower() for c in rows[ri]]
                joined = " | ".join(vals)
                if "pan" in joined and ("company" in joined or "amount" in joined or "tds" in joined):
                    hdr_idx = ri
                    for ci, h in enumerate(vals):
                        if not h:
                            continue
                        if "company" in h:
                            cols["company_name"] = ci
                        elif h == "name" or "deductee" in h or "party" in h:
                            cols["deductee_name"] = ci
                        elif "pan" in h:
                            cols["pan"] = ci
                        elif "amount of credited" in h or ("amount" in h and "tds" not in h):
                            cols["amount_credited"] = ci
                        elif "date" in h:
                            cols["date_credited"] = ci
                        elif "month" in h:
                            cols["month"] = ci
                        elif "payment code" in h:
                            cols["payment_code"] = ci
                        elif "nature" in h:
                            cols["nature"] = ci
                        elif "rate" in h:
                            cols["tds_rate"] = ci
                        elif "tds amount" in h or ("tds" in h and "rate" not in h and "section" not in h):
                            cols["tds_amount"] = ci
                        elif "section" in h:
                            cols["section_code"] = ci
                    break

        if hdr_idx is not None and "company_name" in cols and "deductee_name" in cols:
            for r in rows[hdr_idx + 1:]:
                def _g(k: str) -> Any:
                    ci = cols.get(k)
                    return None if ci is None or ci >= len(r) else r[ci]
                comp = str(_g("company_name") or "").strip()
                ded = str(_g("deductee_name") or "").strip()
                if not comp or not ded or comp.lower() in {"total", "grand total"}:
                    continue
                extracted.append({
                    "company_name": comp,
                    "deductee_name": ded,
                    "pan": _g("pan"),
                    "amount_credited": _g("amount_credited"),
                    "date_credited": _g("date_credited"),
                    "month": _g("month"),
                    "payment_code": _g("payment_code"),
                    "nature": _g("nature"),
                    "tds_rate": _g("tds_rate"),
                    "tds_amount": _g("tds_amount"),
                    "section_code": _g("section_code"),
                })
        else:
            extracted = self._ai_extract(file_bytes, filename, rows)

        if not extracted:
            raise ValueError("No valid TDS entries found. Ensure file has Company Name, Name, PAN, Amount, Date, Month, Nature, TDS Rate, TDS Amount, and Section columns.")

        if replace:
            self.items = []

        existing_keys = {
            f"{x['company_name'].lower()}|{x['deductee_name'].lower()}|{x['date_credited'].lower()}|{round(float(x['amount_credited']),0)}"
            for x in self.items
        }
        added = 0
        skipped = 0
        for row in extracted:
            rec = self._build_record(row)
            key = f"{rec['company_name'].lower()}|{rec['deductee_name'].lower()}|{rec['date_credited'].lower()}|{round(float(rec['amount_credited']),0)}"
            if key in existing_keys:
                skipped += 1
                continue
            self.items.append(rec)
            existing_keys.add(key)
            added += 1

        self._save()
        data = self.list_all()
        data["import_summary"] = {"filename": filename, "added": added, "skipped_dupes": skipped, "total_parsed": len(extracted)}
        return data

    @staticmethod
    def _ai_extract(file_bytes: bytes, filename: str, rows: list[list[Any]]) -> list[dict[str, Any]]:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
        if not api_key:
            return []
        prompt = (
            "Extract all TDS deduction entries into ONLY a JSON array of objects with exact keys:\n"
            '[{"company_name":"","deductee_name":"","pan":"","amount_credited":0,"date_credited":"DD/MMM/YYYY","month":"","payment_code":"","nature":"","tds_rate":"1.00%","tds_amount":0,"section_code":""}]\n'
            "Numeric values without commas. Do not invent rows."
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
                text_dump = "\n".join(" | ".join(str(c or "") for c in r) for r in rows[:220])
                contents = [prompt + "\n\nDATA:\n" + text_dump[:26000]]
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
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []


def export_tds_group_excel(records: list[dict[str, Any]]) -> bytes:
    """Export fully formula-linked Consolidated Monthly & Yearly TDS Excel workbook (6 sheets)."""
    wb = Workbook()
    navy = PatternFill("solid", fgColor="0F172A")
    blue = PatternFill("solid", fgColor="1E3A8A")
    teal = PatternFill("solid", fgColor="0F766E")
    amber = PatternFill("solid", fgColor="FEF3C7")
    sub_fill = PatternFill("solid", fgColor="E0F2FE")
    zebra = PatternFill("solid", fgColor="F8FAFC")
    tot_fill = PatternFill("solid", fgColor="DCFCE7")
    warn_fill = PatternFill("solid", fgColor="FEE2E2")
    kpi_fill = PatternFill("solid", fgColor="EEF2FF")

    n = len(records)
    last_r = max(2, 1 + n)
    md = "'Master Data'"

    # Distinct ordered dimensions
    mo_order = {"April": 1, "May": 2, "June": 3, "July": 4, "Aug": 5, "Sep": 6, "Oct": 7, "Nov": 8, "Dec": 9, "Jan": 10, "Feb": 11, "Mar": 12}
    all_months = ["April", "May", "June", "July", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"]
    companies = sorted({(x.get("company_name") or "Unspecified").strip() for x in records}, key=lambda s: s.lower())
    sections = sorted({(x.get("section_code") or "Unspecified").strip() for x in records})
    natures = sorted({(x.get("nature") or "Unspecified").strip() for x in records})

    def _title_banner(ws_obj: Any, end_col: int, title: str, sub: str) -> None:
        ws_obj.merge_cells(start_row=1, start_column=1, end_row=1, end_column=end_col)
        c1 = ws_obj.cell(row=1, column=1, value=title)
        c1.fill = navy; c1.font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
        c1.alignment = Alignment(horizontal="center", vertical="center")
        ws_obj.row_dimensions[1].height = 28
        ws_obj.merge_cells(start_row=2, start_column=1, end_row=2, end_column=end_col)
        c2 = ws_obj.cell(row=2, column=1, value=sub)
        c2.fill = sub_fill; c2.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
        c2.alignment = Alignment(horizontal="center", vertical="center")
        ws_obj.row_dimensions[2].height = 19

    def _style_page(ws_obj: Any, fit_h: int = 0) -> None:
        ws_obj.page_setup.orientation = ws_obj.ORIENTATION_LANDSCAPE
        ws_obj.page_setup.fitToWidth = 1
        ws_obj.page_setup.fitToHeight = fit_h
        ws_obj.sheet_properties.pageSetUpPr.fitToPage = True

    # Sheet 1: Dashboard (Yearly Consolidated)
    ws_dash = wb.active
    ws_dash.title = "Dashboard (Yearly)"
    _title_banner(
        ws_dash, 6,
        "TDS OF GROUP COMPANIES — CONSOLIDATED YEARLY DASHBOARD",
        "All summary figures are LIVE-LINKED to 'Master Data' via Excel formulas (SUMIFS / SUMIF / COUNTIF)",
    )
    kpis = [
        ("TOTAL ENTRIES", f"=COUNTA({md}!B2:B{last_r})", "#,##0"),
        ("COMPANIES", len(companies), "#,##0"),
        ("AMOUNT CREDITED (₹)", f"=SUM({md}!E2:E{last_r})", INDIAN_FMT),
        ("TOTAL TDS (₹)", f"=SUM({md}!K2:K{last_r})", INDIAN_FMT),
        ("EFF. TDS RATE", f"=IF(C5>0,D5/C5,0)", "0.00%"),
        ("PAN MISSING (NA)", f'=COUNTIF({md}!D2:D{last_r},"NA")', "#,##0"),
    ]
    for ci, (lbl, formula, nf) in enumerate(kpis, start=1):
        cl = ws_dash.cell(row=4, column=ci, value=lbl)
        cl.fill = blue; cl.font = Font(bold=True, color="FFFFFF", size=9.5); cl.alignment = Alignment(horizontal="center", vertical="center"); cl.border = THIN_BORDER
        cv = ws_dash.cell(row=5, column=ci, value=formula)
        cv.fill = kpi_fill; cv.font = Font(bold=True, size=12, color="0F172A"); cv.alignment = Alignment(horizontal="center", vertical="center"); cv.number_format = nf; cv.border = TOTAL_BORDER
    ws_dash.row_dimensions[4].height = 20
    ws_dash.row_dimensions[5].height = 26

    # Section-wise Summary on Dashboard
    ws_dash.merge_cells("A7:F7")
    ws_dash["A7"] = "1. SECTION-WISE YEARLY SUMMARY (Live Linked)"
    ws_dash["A7"].font = Font(bold=True, size=11, color="0F172A")
    for ci, h in enumerate(["Sr.", "Section Code", "Entries", "Amount Credited (₹)", "TDS Amount (₹)", "Eff. Rate %"], start=1):
        c = ws_dash.cell(row=8, column=ci, value=h)
        c.fill = teal; c.font = Font(bold=True, color="FFFFFF"); c.alignment = Alignment(horizontal="center", vertical="center"); c.border = THIN_BORDER
    sr = 9
    for idx, sec in enumerate(sections, start=1):
        ws_dash.cell(row=sr, column=1, value=idx).alignment = Alignment(horizontal="center")
        ws_dash.cell(row=sr, column=2, value=sec).alignment = Alignment(horizontal="center")
        ws_dash.cell(row=sr, column=3, value=f"=COUNTIF({md}!$L$2:$L${last_r},B{sr})").alignment = Alignment(horizontal="center")
        c4 = ws_dash.cell(row=sr, column=4, value=f"=SUMIF({md}!$L$2:$L${last_r},B{sr},{md}!$E$2:$E${last_r})"); c4.number_format = INDIAN_FMT; c4.alignment = Alignment(horizontal="right")
        c5 = ws_dash.cell(row=sr, column=5, value=f"=SUMIF({md}!$L$2:$L${last_r},B{sr},{md}!$K$2:$K${last_r})"); c5.number_format = INDIAN_FMT; c5.alignment = Alignment(horizontal="right")
        c6 = ws_dash.cell(row=sr, column=6, value=f"=IF(D{sr}>0,E{sr}/D{sr},0)"); c6.number_format = "0.00%"; c6.alignment = Alignment(horizontal="center")
        for ci in range(1, 7):
            ws_dash.cell(row=sr, column=ci).border = THIN_BORDER
            if idx % 2 == 0: ws_dash.cell(row=sr, column=ci).fill = zebra
        sr += 1
    if sections:
        ws_dash.merge_cells(start_row=sr, start_column=1, end_row=sr, end_column=2)
        ws_dash.cell(row=sr, column=1, value="TOTAL").alignment = Alignment(horizontal="right")
        ws_dash.cell(row=sr, column=3, value=f"=SUM(C9:C{sr-1})").alignment = Alignment(horizontal="center")
        ws_dash.cell(row=sr, column=4, value=f"=SUM(D9:D{sr-1})").number_format = INDIAN_FMT
        ws_dash.cell(row=sr, column=5, value=f"=SUM(E9:E{sr-1})").number_format = INDIAN_FMT
        ws_dash.cell(row=sr, column=6, value=f"=IF(D{sr}>0,E{sr}/D{sr},0)").number_format = "0.00%"
        for ci in range(1, 7):
            c = ws_dash.cell(row=sr, column=ci); c.fill = tot_fill; c.font = Font(bold=True); c.border = TOTAL_BORDER

    # Nature-wise Summary on Dashboard
    nat_hdr = sr + 2
    ws_dash.merge_cells(start_row=nat_hdr - 1, start_column=1, end_row=nat_hdr - 1, end_column=6)
    ws_dash.cell(row=nat_hdr - 1, column=1, value="2. NATURE OF DEDUCTION SUMMARY (Live Linked)").font = Font(bold=True, size=11, color="0F172A")
    for ci, h in enumerate(["Sr.", "Nature of Deduction", "Entries", "Amount Credited (₹)", "TDS Amount (₹)", "Eff. Rate %"], start=1):
        c = ws_dash.cell(row=nat_hdr, column=ci, value=h)
        c.fill = blue; c.font = Font(bold=True, color="FFFFFF"); c.alignment = Alignment(horizontal="center", vertical="center"); c.border = THIN_BORDER
    nr = nat_hdr + 1
    for idx, nat in enumerate(natures, start=1):
        ws_dash.cell(row=nr, column=1, value=idx).alignment = Alignment(horizontal="center")
        ws_dash.cell(row=nr, column=2, value=nat)
        ws_dash.cell(row=nr, column=3, value=f"=COUNTIF({md}!$I$2:$I${last_r},B{nr})").alignment = Alignment(horizontal="center")
        c4 = ws_dash.cell(row=nr, column=4, value=f"=SUMIF({md}!$I$2:$I${last_r},B{nr},{md}!$E$2:$E${last_r})"); c4.number_format = INDIAN_FMT; c4.alignment = Alignment(horizontal="right")
        c5 = ws_dash.cell(row=nr, column=5, value=f"=SUMIF({md}!$I$2:$I${last_r},B{nr},{md}!$K$2:$K${last_r})"); c5.number_format = INDIAN_FMT; c5.alignment = Alignment(horizontal="right")
        c6 = ws_dash.cell(row=nr, column=6, value=f"=IF(D{nr}>0,E{nr}/D{nr},0)"); c6.number_format = "0.00%"; c6.alignment = Alignment(horizontal="center")
        for ci in range(1, 7):
            ws_dash.cell(row=nr, column=ci).border = THIN_BORDER
            if idx % 2 == 0: ws_dash.cell(row=nr, column=ci).fill = zebra
        nr += 1
    if natures:
        ws_dash.merge_cells(start_row=nr, start_column=1, end_row=nr, end_column=2)
        ws_dash.cell(row=nr, column=1, value="TOTAL").alignment = Alignment(horizontal="right")
        ws_dash.cell(row=nr, column=3, value=f"=SUM(C{nat_hdr+1}:C{nr-1})").alignment = Alignment(horizontal="center")
        ws_dash.cell(row=nr, column=4, value=f"=SUM(D{nat_hdr+1}:D{nr-1})").number_format = INDIAN_FMT
        ws_dash.cell(row=nr, column=5, value=f"=SUM(E{nat_hdr+1}:E{nr-1})").number_format = INDIAN_FMT
        ws_dash.cell(row=nr, column=6, value=f"=IF(D{nr}>0,E{nr}/D{nr},0)").number_format = "0.00%"
        for ci in range(1, 7):
            c = ws_dash.cell(row=nr, column=ci); c.fill = tot_fill; c.font = Font(bold=True); c.border = TOTAL_BORDER
    for ci, w in enumerate([16, 30, 22, 22, 18, 16], start=1):
        ws_dash.column_dimensions[get_column_letter(ci)].width = w
    _style_page(ws_dash, fit_h=1)

    # Sheet 2: Company Summary (Yearly) — LIVE LINKED
    ws_co = wb.create_sheet("Company Summary (Yearly)")
    _title_banner(ws_co, 6, "TDS OF GROUP COMPANIES — COMPANY-WISE YEARLY SUMMARY", "Live linked to 'Master Data' via COUNTIF / SUMIF")
    for ci, h in enumerate(["Sr.", "Company Name", "Entries", "Amount Credited (₹)", "TDS Amount (₹)", "Eff. Rate %"], start=1):
        c = ws_co.cell(row=4, column=ci, value=h)
        c.fill = teal; c.font = Font(bold=True, color="FFFFFF"); c.alignment = Alignment(horizontal="center", vertical="center"); c.border = THIN_BORDER
    rr = 5
    for idx, co in enumerate(companies, start=1):
        ws_co.cell(row=rr, column=1, value=idx).alignment = Alignment(horizontal="center")
        ws_co.cell(row=rr, column=2, value=co)
        ws_co.cell(row=rr, column=3, value=f"=COUNTIF({md}!$B$2:$B${last_r},B{rr})").alignment = Alignment(horizontal="center")
        c4 = ws_co.cell(row=rr, column=4, value=f"=SUMIF({md}!$B$2:$B${last_r},B{rr},{md}!$E$2:$E${last_r})"); c4.number_format = INDIAN_FMT; c4.alignment = Alignment(horizontal="right")
        c5 = ws_co.cell(row=rr, column=5, value=f"=SUMIF({md}!$B$2:$B${last_r},B{rr},{md}!$K$2:$K${last_r})"); c5.number_format = INDIAN_FMT; c5.alignment = Alignment(horizontal="right")
        c6 = ws_co.cell(row=rr, column=6, value=f"=IF(D{rr}>0,E{rr}/D{rr},0)"); c6.number_format = "0.00%"; c6.alignment = Alignment(horizontal="center")
        for ci in range(1, 7):
            ws_co.cell(row=rr, column=ci).border = THIN_BORDER
            if idx % 2 == 0: ws_co.cell(row=rr, column=ci).fill = zebra
        rr += 1
    if companies:
        ws_co.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=2)
        ws_co.cell(row=rr, column=1, value="GRAND TOTAL").alignment = Alignment(horizontal="right")
        ws_co.cell(row=rr, column=3, value=f"=SUM(C5:C{rr-1})").alignment = Alignment(horizontal="center")
        ws_co.cell(row=rr, column=4, value=f"=SUM(D5:D{rr-1})").number_format = INDIAN_FMT
        ws_co.cell(row=rr, column=5, value=f"=SUM(E5:E{rr-1})").number_format = INDIAN_FMT
        ws_co.cell(row=rr, column=6, value=f"=IF(D{rr}>0,E{rr}/D{rr},0)").number_format = "0.00%"
        for ci in range(1, 7):
            c = ws_co.cell(row=rr, column=ci); c.fill = tot_fill; c.font = Font(bold=True); c.border = TOTAL_BORDER
    for ci, w in enumerate([7, 48, 11, 20, 18, 13], start=1):
        ws_co.column_dimensions[get_column_letter(ci)].width = w
    _style_page(ws_co, fit_h=1)

    # Sheet 3: Month-wise Summary (All 12 Months) — LIVE LINKED
    ws_m = wb.create_sheet("Month-wise Summary")
    _title_banner(ws_m, 6, "TDS OF GROUP COMPANIES — MONTHLY SUMMARY (APRIL TO MARCH)", "Live linked to 'Master Data' via COUNTIF / SUMIF")
    for ci, h in enumerate(["Sr.", "Month", "Entries", "Amount Credited (₹)", "TDS Amount (₹)", "Eff. Rate %"], start=1):
        c = ws_m.cell(row=4, column=ci, value=h)
        c.fill = teal; c.font = Font(bold=True, color="FFFFFF"); c.alignment = Alignment(horizontal="center", vertical="center"); c.border = THIN_BORDER
    rr = 5
    for idx, mo in enumerate(all_months, start=1):
        ws_m.cell(row=rr, column=1, value=idx).alignment = Alignment(horizontal="center")
        ws_m.cell(row=rr, column=2, value=mo)
        ws_m.cell(row=rr, column=3, value=f"=COUNTIF({md}!$G$2:$G${last_r},B{rr})").alignment = Alignment(horizontal="center")
        c4 = ws_m.cell(row=rr, column=4, value=f"=SUMIF({md}!$G$2:$G${last_r},B{rr},{md}!$E$2:$E${last_r})"); c4.number_format = INDIAN_FMT; c4.alignment = Alignment(horizontal="right")
        c5 = ws_m.cell(row=rr, column=5, value=f"=SUMIF({md}!$G$2:$G${last_r},B{rr},{md}!$K$2:$K${last_r})"); c5.number_format = INDIAN_FMT; c5.alignment = Alignment(horizontal="right")
        c6 = ws_m.cell(row=rr, column=6, value=f"=IF(D{rr}>0,E{rr}/D{rr},0)"); c6.number_format = "0.00%"; c6.alignment = Alignment(horizontal="center")
        for ci in range(1, 7):
            ws_m.cell(row=rr, column=ci).border = THIN_BORDER
            if idx % 2 == 0: ws_m.cell(row=rr, column=ci).fill = zebra
        rr += 1
    ws_m.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=2)
    ws_m.cell(row=rr, column=1, value="YEARLY TOTAL").alignment = Alignment(horizontal="right")
    ws_m.cell(row=rr, column=3, value=f"=SUM(C5:C{rr-1})").alignment = Alignment(horizontal="center")
    ws_m.cell(row=rr, column=4, value=f"=SUM(D5:D{rr-1})").number_format = INDIAN_FMT
    ws_m.cell(row=rr, column=5, value=f"=SUM(E5:E{rr-1})").number_format = INDIAN_FMT
    ws_m.cell(row=rr, column=6, value=f"=IF(D{rr}>0,E{rr}/D{rr},0)").number_format = "0.00%"
    for ci in range(1, 7):
        c = ws_m.cell(row=rr, column=ci); c.fill = tot_fill; c.font = Font(bold=True); c.border = TOTAL_BORDER
    for ci, w in enumerate([7, 16, 11, 20, 18, 13], start=1):
        ws_m.column_dimensions[get_column_letter(ci)].width = w
    _style_page(ws_m, fit_h=1)

    # Sheet 4 & 5: Consolidated Company × Month Matrices (TDS & Gross Amount) — LIVE SUMIFS
    def _build_matrix(sheet_name: str, title: str, val_col_letter: str) -> None:
        ws_x = wb.create_sheet(sheet_name)
        _title_banner(ws_x, 14, title, f"Live SUMIFS matrix linked directly to {md} (Company × Month)")
        ws_x.cell(row=4, column=1, value="Company Name").fill = blue
        ws_x.cell(row=4, column=1).font = Font(bold=True, color="FFFFFF"); ws_x.cell(row=4, column=1).alignment = Alignment(horizontal="left", vertical="center"); ws_x.cell(row=4, column=1).border = THIN_BORDER
        for mi, mo in enumerate(all_months, start=2):
            c = ws_x.cell(row=4, column=mi, value=mo)
            c.fill = teal; c.font = Font(bold=True, color="FFFFFF", size=9.5); c.alignment = Alignment(horizontal="center", vertical="center"); c.border = THIN_BORDER
        ct = ws_x.cell(row=4, column=14, value="YEARLY TOTAL")
        ct.fill = navy; ct.font = Font(bold=True, color="FFFFFF", size=9.5); ct.alignment = Alignment(horizontal="center", vertical="center"); ct.border = THIN_BORDER

        rx = 5
        for idx, co in enumerate(companies, start=1):
            ws_x.cell(row=rx, column=1, value=co).border = THIN_BORDER
            if idx % 2 == 0: ws_x.cell(row=rx, column=1).fill = zebra
            for mi in range(2, 14):
                cl = get_column_letter(mi)
                c = ws_x.cell(row=rx, column=mi, value=f"=SUMIFS({md}!${val_col_letter}$2:${val_col_letter}${last_r},{md}!$B$2:$B${last_r},$A{rx},{md}!$G$2:$G${last_r},{cl}$4)")
                c.number_format = INDIAN_FMT; c.alignment = Alignment(horizontal="right", vertical="center"); c.border = THIN_BORDER
                if idx % 2 == 0: c.fill = zebra
            cy = ws_x.cell(row=rx, column=14, value=f"=SUM(B{rx}:M{rx})")
            cy.number_format = INDIAN_FMT; cy.alignment = Alignment(horizontal="right", vertical="center"); cy.font = Font(bold=True); cy.fill = kpi_fill; cy.border = THIN_BORDER
            rx += 1

        if companies:
            ws_x.cell(row=rx, column=1, value="GRAND TOTAL").alignment = Alignment(horizontal="right", vertical="center")
            for ci in range(2, 15):
                cl = get_column_letter(ci)
                c = ws_x.cell(row=rx, column=ci, value=f"=SUM({cl}5:{cl}{rx-1})")
                c.number_format = INDIAN_FMT; c.alignment = Alignment(horizontal="right", vertical="center")
            for ci in range(1, 15):
                c = ws_x.cell(row=rx, column=ci); c.fill = tot_fill; c.font = Font(bold=True); c.border = TOTAL_BORDER

        ws_x.column_dimensions["A"].width = 42
        for ci in range(2, 14):
            ws_x.column_dimensions[get_column_letter(ci)].width = 12.5
        ws_x.column_dimensions["N"].width = 16
        ws_x.freeze_panes = "B5"
        _style_page(ws_x, fit_h=1)

    _build_matrix("Company x Month (TDS)", "CONSOLIDATED TDS MATRIX — COMPANY × MONTH (₹)", "K")
    _build_matrix("Company x Month (Amount)", "CONSOLIDATED AMOUNT CREDITED MATRIX — COMPANY × MONTH (₹)", "E")

    # Sheet 6: Master Data (Source of Truth)
    ws = wb.create_sheet("Master Data")
    hdrs = ["Sr. No.", "Company Name", "Name", "PAN", "Amount of credited", "Date of Credited", "Month", "Payment Code", "Nature of Deduction", "TDS Rate", "TDS Amount", "Section code"]
    for ci, h in enumerate(hdrs, start=1):
        c = ws.cell(row=1, column=ci, value=h)
        c.fill = amber; c.font = Font(bold=True, color="0F172A", size=10); c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True); c.border = THIN_BORDER
    ws.row_dimensions[1].height = 24
    for idx, x in enumerate(records, start=1):
        rr = 1 + idx
        vals = [
            idx, x.get("company_name"), x.get("deductee_name"), x.get("pan"),
            float(x.get("amount_credited") or 0), x.get("date_credited"), x.get("month"),
            x.get("payment_code"), x.get("nature"), x.get("tds_rate"),
            float(x.get("tds_amount") or 0), x.get("section_code"),
        ]
        for ci, v in enumerate(vals, start=1):
            c = ws.cell(row=rr, column=ci, value=v); c.border = THIN_BORDER
            if ci in (1, 6, 7, 8, 10, 12): c.alignment = Alignment(horizontal="center", vertical="center")
            elif ci in (5, 11): c.number_format = INDIAN_FMT; c.alignment = Alignment(horizontal="right", vertical="center")
            if ci == 4 and str(v or "").strip().upper() in {"", "NA", "N/A"}:
                c.fill = warn_fill; c.font = Font(bold=True, color="991B1B")
            elif idx % 2 == 0 and ci != 4:
                c.fill = zebra
    if records:
        tr = 2 + len(records)
        ws.merge_cells(start_row=tr, start_column=1, end_row=tr, end_column=4)
        ws.cell(row=tr, column=1, value="GRAND TOTAL").alignment = Alignment(horizontal="right", vertical="center")
        c_amt = ws.cell(row=tr, column=5, value=f"=SUM(E2:E{tr-1})")
        c_amt.number_format = INDIAN_FMT; c_amt.alignment = Alignment(horizontal="right", vertical="center")
        c_tds = ws.cell(row=tr, column=11, value=f"=SUM(K2:K{tr-1})")
        c_tds.number_format = INDIAN_FMT; c_tds.alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 13):
            c = ws.cell(row=tr, column=ci)
            c.fill = tot_fill; c.font = Font(bold=True); c.border = TOTAL_BORDER
    for ci, w in enumerate([8, 40, 34, 14, 17, 14, 10, 13, 21, 11, 15, 12], start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w
    ws.auto_filter.ref = f"A1:L{max(1, 1 + len(records))}"
    ws.freeze_panes = "C2"
    _style_page(ws, fit_h=0)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_TDS_PAYMENT_CODE_MAP: dict[str, dict[str, str]] = {
    "1002": {"section_code": "392", "nature": "Salary", "tds_rate": "Slab"},
    "1006": {"section_code": "393", "nature": "Commission / Brokerage", "tds_rate": "2.00%"},
    "1023": {"section_code": "393 (1)", "nature": "Contractor", "tds_rate": "1.00%"},
    "1024": {"section_code": "393 (1)", "nature": "Contractor", "tds_rate": "2.00%"},
    "1027": {"section_code": "393 (1)", "nature": "Professional", "tds_rate": "10.00%"},
    "1019": {"section_code": "393 (1)", "nature": "Rent (Land / Building)", "tds_rate": "10.00%"},
    "1018": {"section_code": "393 (1)", "nature": "Rent (Plant / Machinery)", "tds_rate": "2.00%"},
    "1026": {"section_code": "393 (1)", "nature": "Technical Services", "tds_rate": "2.00%"},
}


def _pan_entity_type(pan: str) -> str:
    p = str(pan or "").strip().upper()
    if len(p) >= 4 and re.match(r"^[A-Z]{5}\d{4}[A-Z]$", p):
        ch = p[3]
        return {
            "P": "Individual",
            "H": "HUF",
            "C": "Company",
            "F": "Firm / LLP",
            "A": "AOP",
            "B": "BOI",
            "T": "Trust",
            "G": "Government",
            "L": "Local Authority",
            "J": "AJP",
        }.get(ch, "Other")
    return ""


def _contractor_rate_for_pan(pan: str, deductee_name: str = "") -> tuple[str, str]:
    """Return (payment_code, tds_rate) for Contractor under Sec 393(1) based on PAN 4th char or name."""
    etype = _pan_entity_type(pan)
    if etype in ("Individual", "HUF"):
        return ("1023", "1.00%")
    if etype in ("Company", "Firm / LLP", "AOP", "BOI", "Trust"):
        return ("1023", "2.00%")
    nl = str(deductee_name or "").lower()
    if any(k in nl for k in ("pvt", "private", "ltd", "limited", "llp", "corp", "inc", "associates", "enterprises", "services", "security", "solutions", "agency")):
        return ("1023", "2.00%")
    return ("1023", "1.00%")


def suggest_tds_classification(
    deductee_name: str = "",
    pan: str = "",
    nature: str = "",
    payment_code: str = "",
    section_code: str = "",
    existing_records: list[dict[str, Any]] | None = None,
    use_ai: bool = True,
) -> dict[str, Any]:
    """Suggest Payment Code, Section Code, Nature of Deduction & TDS Rate using history + rules + Gemini AI."""
    name_clean = str(deductee_name or "").strip()
    pan_clean = str(pan or "").strip().upper()
    nature_clean = str(nature or "").strip()
    code_clean = str(payment_code or "").strip()
    sec_clean = str(section_code or "").strip()
    entity_type = _pan_entity_type(pan_clean)

    # 1. Exact history match by Deductee Name (when user hasn't explicitly overridden Payment Code)
    if existing_records and name_clean and not code_clean:
        nl = name_clean.lower()
        for r in existing_records:
            if str(r.get("deductee_name") or "").strip().lower() == nl:
                return {
                    "ok": True,
                    "source": "history",
                    "pan": str(r.get("pan") or pan_clean or "NA").strip().upper(),
                    "payment_code": str(r.get("payment_code") or "").strip(),
                    "section_code": str(r.get("section_code") or "").strip(),
                    "nature": str(r.get("nature") or "").strip(),
                    "tds_rate": str(r.get("tds_rate") or "").strip(),
                    "entity_type": entity_type or _pan_entity_type(str(r.get("pan") or "")),
                    "reason": f"Matched existing record for '{name_clean}'.",
                }

    # 2. Direct rule match by Payment Code
    if code_clean and code_clean in _TDS_PAYMENT_CODE_MAP:
        meta = dict(_TDS_PAYMENT_CODE_MAP[code_clean])
        if meta["nature"] == "Contractor":
            _, rate = _contractor_rate_for_pan(pan_clean, name_clean)
            if code_clean == "1024":
                rate = "2.00%"
            meta["tds_rate"] = rate
        return {
            "ok": True,
            "source": "rule",
            "payment_code": code_clean,
            "section_code": meta["section_code"],
            "nature": meta["nature"],
            "tds_rate": meta["tds_rate"],
            "entity_type": entity_type,
            "reason": f"Standard mapping for Payment Code {code_clean} ({meta['nature']}).",
        }

    # 3. Gemini AI classification for Deductee Name / Nature / PAN
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    if use_ai and api_key and (name_clean or nature_clean):
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            prompt = f"""You are an Indian Income Tax TDS compliance expert (Income-tax Act, 2025 / FY 2026-27 codes).
Determine the exact TDS classification for the following deductee using these exact VMS group codes:
- Payment Code 1002 | Section 392 | Nature: Salary | Rate: Slab
- Payment Code 1006 | Section 393 | Nature: Commission / Brokerage | Rate: 2.00%
- Payment Code 1023 | Section 393 (1) | Nature: Contractor | Rate: 1.00% (Individual/HUF, 4th PAN char P/H) OR 2.00% (Company/Firm/LLP/Others)
- Payment Code 1024 | Section 393 (1) | Nature: Contractor | Rate: 2.00% (Other than Ind/HUF)
- Payment Code 1027 | Section 393 (1) | Nature: Professional | Rate: 10.00%
- Payment Code 1019 | Section 393 (1) | Nature: Rent (Land / Building) | Rate: 10.00%
- Payment Code 1018 | Section 393 (1) | Nature: Rent (Plant / Machinery) | Rate: 2.00%
- Payment Code 1026 | Section 393 (1) | Nature: Technical Services | Rate: 2.00%

Input:
- Deductee Name: {name_clean or "(not provided)"}
- PAN: {pan_clean or "(not provided)"} (Entity Type from 4th char: {entity_type or "Unknown"})
- Nature hint: {nature_clean or "(none)"}
- Section hint: {sec_clean or "(none)"}
- Payment Code hint: {code_clean or "(none)"}

Rules:
- CA / CS / Advocate / Legal / Audit / Consultant / Architect / Doctor / Tax / Accounting -> Professional (1027, 393 (1), 10.00%)
- Security / Housekeeping / Manpower / Transport / Civil / Electrical / Maintenance / Repairs / Labour / Works / Contractor / Cleaning -> Contractor (1023, 393 (1), 1.00% for Ind/HUF else 2.00%)
- Commission / Brokerage / Agent / Realty / Property Broker -> Commission / Brokerage (1006, 393, 2.00%)
- Employee / Individual Salary -> Salary (1002, 392, Slab)
- Rent / Lease / Landlord -> Rent (1019, 393 (1), 10.00%)
- If PAN is missing/NA and Deductee is not clearly exempt, note it briefly in reason (keep standard statutory rate in tds_rate).

Return ONLY a valid JSON object with exact keys:
{{"payment_code": "...", "section_code": "...", "nature": "...", "tds_rate": "...", "reason": "..."}}"""
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[prompt],
                config=types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json"),
            )
            raw = (getattr(resp, "text", "") or "").strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I).strip()
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("payment_code"):
                return {
                    "ok": True,
                    "source": "ai",
                    "payment_code": str(parsed.get("payment_code") or "").strip(),
                    "section_code": str(parsed.get("section_code") or "").strip(),
                    "nature": str(parsed.get("nature") or "").strip(),
                    "tds_rate": str(parsed.get("tds_rate") or "").strip(),
                    "entity_type": entity_type,
                    "reason": str(parsed.get("reason") or "Suggested by Gemini AI (gemini-2.5-flash).").strip(),
                }
        except Exception:
            pass

    # 4. Deterministic keyword fallback (works even offline / without API)
    blob = f"{name_clean} {nature_clean}".lower()
    if any(k in blob for k in ("salary", "payroll", "employee", "wages")):
        return {"ok": True, "source": "rule", "payment_code": "1002", "section_code": "392", "nature": "Salary", "tds_rate": "Slab", "entity_type": entity_type, "reason": "Keyword match: Salary (Sec 392, Code 1002, Slab)."}
    if any(k in blob for k in ("commission", "broker", "agency", "realty")):
        return {"ok": True, "source": "rule", "payment_code": "1006", "section_code": "393", "nature": "Commission / Brokerage", "tds_rate": "2.00%", "entity_type": entity_type, "reason": "Keyword match: Commission / Brokerage (Sec 393, Code 1006, 2.00%)."}
    if any(k in blob for k in ("prof", "ca ", "chartered", "advocate", "legal", "law ", "audit", "consult", "architect", "tax", "account", "doctor", "hospital", "advisory", "co.", "associates")):
        return {"ok": True, "source": "rule", "payment_code": "1027", "section_code": "393 (1)", "nature": "Professional", "tds_rate": "10.00%", "entity_type": entity_type, "reason": "Keyword match: Professional services (Sec 393 (1), Code 1027, 10.00%)."}
    if any(k in blob for k in ("rent", "lease", "landlord", "property")):
        return {"ok": True, "source": "rule", "payment_code": "1019", "section_code": "393 (1)", "nature": "Rent (Land / Building)", "tds_rate": "10.00%", "entity_type": entity_type, "reason": "Keyword match: Rent (Sec 393 (1), Code 1019, 10.00%)."}
    if any(k in blob for k in ("tech", "software", "it ", "hosting", "cloud", "maintenance")):
        return {"ok": True, "source": "rule", "payment_code": "1026", "section_code": "393 (1)", "nature": "Technical Services", "tds_rate": "2.00%", "entity_type": entity_type, "reason": "Keyword match: Technical Services (Sec 393 (1), Code 1026, 2.00%)."}
    pc, rt = _contractor_rate_for_pan(pan_clean, name_clean)
    return {
        "ok": True,
        "source": "rule",
        "payment_code": pc,
        "section_code": "393 (1)",
        "nature": "Contractor",
        "tds_rate": rt,
        "entity_type": entity_type,
        "reason": f"Default Contractor rule ({entity_type or 'Ind/Co check'}): Sec 393 (1), Code {pc}, {rt}.",
    }


def export_tds_group_format_excel(records: list[dict[str, Any]]) -> bytes:
    """Export Monthly & Yearly TDS Excel report using the exact 10 user-requested headings."""
    headers = [
        "Company Name",
        "Name",
        "PAN",
        "Date of Credited",
        "Nature of Deduction",
        "Payment Code",
        "TDS Rate",
        "Section code",
        "Amount of credited",
        "TDS Amount",
    ]
    col_widths = [38, 34, 14, 15, 22, 13, 11, 13, 18, 15]
    fy_order = [
        "April", "May", "June", "July", "August", "September",
        "October", "November", "December", "January", "February", "March",
    ]
    month_alias = {
        "apr": "April", "april": "April",
        "may": "May",
        "jun": "June", "june": "June",
        "jul": "July", "july": "July",
        "aug": "August", "august": "August",
        "sep": "September", "sept": "September", "september": "September",
        "oct": "October", "october": "October",
        "nov": "November", "november": "November",
        "dec": "December", "december": "December",
        "jan": "January", "january": "January",
        "feb": "February", "february": "February",
        "mar": "March", "march": "March",
    }

    def _norm_month(val: str) -> str:
        raw = str(val or "").strip().lower()
        return month_alias.get(raw, month_alias.get(raw[:3], str(val or "").strip() or "Unassigned"))

    navy = PatternFill("solid", fgColor="0F172A")
    hdr_fill = PatternFill("solid", fgColor="1E3A8A")
    zebra = PatternFill("solid", fgColor="F8FAFC")
    tot_fill = PatternFill("solid", fgColor="E2E8F0")
    warn_fill = PatternFill("solid", fgColor="FEE2E2")
    kpi_fill = PatternFill("solid", fgColor="EFF6FF")

    def _style_page(ws_obj: Any, fit_h: int = 0) -> None:
        ws_obj.page_setup.orientation = ws_obj.ORIENTATION_LANDSCAPE
        ws_obj.page_setup.fitToWidth = 1
        ws_obj.page_setup.fitToHeight = fit_h
        ws_obj.sheet_properties.pageSetUpPr.fitToPage = True

    def _write_format_sheet(
        ws: Any,
        rows: list[dict[str, Any]],
        total_label: str,
        company_link_map: dict[str, str] | None = None,
        add_back_link: bool = True,
    ) -> None:
        for ci, h in enumerate(headers, start=1):
            c = ws.cell(row=1, column=ci, value=h)
            c.fill = navy
            c.font = Font(bold=True, color="FFFFFF", size=10.5)
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = THIN_BORDER
        if add_back_link:
            bk = ws.cell(row=1, column=11, value="← Summary")
            bk.hyperlink = "#'Yearly Summary'!A1"
            bk.fill = PatternFill("solid", fgColor="1E3A8A")
            bk.font = Font(bold=True, color="FFFFFF", underline="single", size=9.5)
            bk.alignment = Alignment(horizontal="center", vertical="center")
            bk.border = THIN_BORDER
            ws.column_dimensions["K"].width = 13
        ws.row_dimensions[1].height = 24
        for idx, r in enumerate(rows, start=2):
            vals = [
                r.get("company_name", ""),
                r.get("deductee_name", ""),
                r.get("pan", "NA"),
                r.get("date_credited", ""),
                r.get("nature", ""),
                r.get("payment_code", ""),
                r.get("tds_rate", ""),
                r.get("section_code", ""),
                float(r.get("amount_credited") or 0),
                float(r.get("tds_amount") or 0),
            ]
            for ci, v in enumerate(vals, start=1):
                c = ws.cell(row=idx, column=ci, value=v)
                c.border = THIN_BORDER
                c.font = Font(size=10)
                if ci in (3, 4, 6, 7, 8):
                    c.alignment = Alignment(horizontal="center", vertical="center")
                elif ci in (9, 10):
                    c.number_format = INDIAN_FMT
                    c.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    c.alignment = Alignment(horizontal="left", vertical="center")
                if ci == 1 and company_link_map:
                    key = str(v or "").strip() or "Unassigned"
                    tab = company_link_map.get(key)
                    if tab:
                        c.hyperlink = f"#'{tab.replace(chr(39), chr(39)*2)}'!A1"
                        c.font = Font(color="2563EB", underline="single", size=10)
                if ci == 3 and str(v or "").strip().upper() in {"", "NA", "N/A", "-"}:
                    c.fill = warn_fill
                    c.font = Font(bold=True, color="991B1B", size=10)
                elif idx % 2 == 0:
                    c.fill = zebra
        if rows:
            tr = 2 + len(rows)
            ws.merge_cells(start_row=tr, start_column=1, end_row=tr, end_column=8)
            lbl = ws.cell(row=tr, column=1, value=f"{total_label} ({len(rows)} entries)")
            lbl.alignment = Alignment(horizontal="right", vertical="center")
            ca = ws.cell(row=tr, column=9, value=f"=SUM(I2:I{tr-1})")
            ca.number_format = INDIAN_FMT
            ca.alignment = Alignment(horizontal="right", vertical="center")
            ct = ws.cell(row=tr, column=10, value=f"=SUM(J2:J{tr-1})")
            ct.number_format = INDIAN_FMT
            ct.alignment = Alignment(horizontal="right", vertical="center")
            for ci in range(1, 11):
                c = ws.cell(row=tr, column=ci)
                c.fill = tot_fill
                c.font = Font(bold=True, size=10.5)
                c.border = TOTAL_BORDER
        for ci, w in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(ci)].width = w
        ws.auto_filter.ref = f"A1:J{max(1, 1 + len(rows))}"
        ws.freeze_panes = "C2"
        _style_page(ws, fit_h=0)

    def _sort_key(r: dict[str, Any]) -> tuple[int, str, str]:
        m = _norm_month(r.get("month", ""))
        mi = fy_order.index(m) if m in fy_order else 99
        return (mi, str(r.get("company_name", "")).lower(), str(r.get("deductee_name", "")).lower())

    sorted_recs = sorted(records, key=_sort_key)

    by_month: dict[str, list[dict[str, Any]]] = {}
    for r in sorted_recs:
        m = _norm_month(r.get("month", ""))
        by_month.setdefault(m, []).append(r)

    ordered_months = [m for m in fy_order if m in by_month] + sorted(
        m for m in by_month if m not in fy_order
    )

    def _safe_tab(raw_name: str, used: set[str]) -> str:
        cleaned = re.sub(r'[:\\/?*\[\]]', ' ', str(raw_name or 'Sheet')).strip()
        cleaned = re.sub(r'\s+', ' ', cleaned) or "Sheet"
        cand = cleaned[:31].rstrip()
        if cand.lower() not in used:
            used.add(cand.lower())
            return cand
        n = 2
        while True:
            sfx = f" ({n})"
            alt = cleaned[: 31 - len(sfx)].rstrip() + sfx
            if alt.lower() not in used:
                used.add(alt.lower())
                return alt
            n += 1

    used_tabs: set[str] = {"yearly summary", "yearly (all)"}
    month_tabs: dict[str, str] = {m: _safe_tab(m, used_tabs) for m in ordered_months}
    by_company: dict[str, list[dict[str, Any]]] = {}
    for r in sorted_recs:
        co = str(r.get("company_name") or "").strip() or "Unassigned"
        by_company.setdefault(co, []).append(r)
    companies = sorted(by_company.keys(), key=lambda s: s.lower())
    company_tabs: dict[str, str] = {co: _safe_tab(co, used_tabs) for co in companies}

    wb = Workbook()

    # Sheet 1: Yearly Summary (formula-linked to each monthly sheet & company sheet)
    ws_sum = wb.active
    ws_sum.title = "Yearly Summary"
    ws_sum.merge_cells("A1:F1")
    t1 = ws_sum.cell(row=1, column=1, value="TDS GROUP COMPANIES — MONTHLY, YEARLY & COMPANY-WISE SUMMARY")
    t1.fill = navy
    t1.font = Font(bold=True, color="FFFFFF", size=13)
    t1.alignment = Alignment(horizontal="left", vertical="center")
    ws_sum.row_dimensions[1].height = 28

    for ci, h in enumerate(["S.No.", "Month / Sheet", "Entries", "Amount of credited (₹)", "TDS Amount (₹)", "Open Sheet"], start=1):
        c = ws_sum.cell(row=3, column=ci, value=h)
        c.fill = hdr_fill
        c.font = Font(bold=True, color="FFFFFF", size=10.5)
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER
    sr = 4
    for idx, m in enumerate(ordered_months, start=1):
        tab = month_tabs[m]
        safe_name = tab.replace("'", "''")
        m_last = max(2, 1 + len(by_month[m]))
        ws_sum.cell(row=sr, column=1, value=idx).alignment = Alignment(horizontal="center")
        mcell = ws_sum.cell(row=sr, column=2, value=m)
        mcell.hyperlink = f"#'{safe_name}'!A1"
        mcell.font = Font(bold=True, color="2563EB", underline="single")
        ws_sum.cell(row=sr, column=3, value=f"=COUNTA('{safe_name}'!A2:A{m_last})").alignment = Alignment(horizontal="center")
        ca = ws_sum.cell(row=sr, column=4, value=f"=SUM('{safe_name}'!I2:I{m_last})")
        ca.number_format = INDIAN_FMT
        ca.alignment = Alignment(horizontal="right")
        ct = ws_sum.cell(row=sr, column=5, value=f"=SUM('{safe_name}'!J2:J{m_last})")
        ct.number_format = INDIAN_FMT
        ct.alignment = Alignment(horizontal="right")
        lnk = ws_sum.cell(row=sr, column=6, value="View")
        lnk.hyperlink = f"#'{safe_name}'!A1"
        lnk.font = Font(color="2563EB", underline="single", bold=True, size=9.5)
        lnk.alignment = Alignment(horizontal="center")
        for ci in range(1, 7):
            c = ws_sum.cell(row=sr, column=ci)
            c.border = THIN_BORDER
            if idx % 2 == 0:
                c.fill = zebra
        sr += 1
    if ordered_months:
        ws_sum.merge_cells(start_row=sr, start_column=1, end_row=sr, end_column=2)
        ws_sum.cell(row=sr, column=1, value="YEARLY GRAND TOTAL").alignment = Alignment(horizontal="right")
        ws_sum.cell(row=sr, column=3, value=f"=SUM(C4:C{sr-1})").alignment = Alignment(horizontal="center")
        ws_sum.cell(row=sr, column=4, value=f"=SUM(D4:D{sr-1})").number_format = INDIAN_FMT
        ws_sum.cell(row=sr, column=4).alignment = Alignment(horizontal="right")
        ws_sum.cell(row=sr, column=5, value=f"=SUM(E4:E{sr-1})").number_format = INDIAN_FMT
        ws_sum.cell(row=sr, column=5).alignment = Alignment(horizontal="right")
        for ci in range(1, 7):
            c = ws_sum.cell(row=sr, column=ci)
            c.fill = tot_fill
            c.font = Font(bold=True, size=10.5)
            c.border = TOTAL_BORDER

    # Company-wise summary linked directly to each Company sheet
    co_hdr = sr + 2
    ws_sum.merge_cells(start_row=co_hdr, start_column=1, end_row=co_hdr, end_column=6)
    ch = ws_sum.cell(row=co_hdr, column=1, value="COMPANY-WISE YEARLY TOTALS (LINKED TO INDIVIDUAL COMPANY SHEETS)")
    ch.fill = hdr_fill
    ch.font = Font(bold=True, color="FFFFFF", size=10.5)
    ch.alignment = Alignment(horizontal="left", vertical="center")
    for ci, h in enumerate(["S.No.", "Company Name", "Entries", "Amount of credited (₹)", "TDS Amount (₹)", "Open Sheet"], start=1):
        c = ws_sum.cell(row=co_hdr + 1, column=ci, value=h)
        c.fill = kpi_fill
        c.font = Font(bold=True, color="0F172A", size=10)
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER
    cr = co_hdr + 2
    for idx, co in enumerate(companies, start=1):
        ctab = company_tabs[co]
        safe_co = ctab.replace("'", "''")
        c_last = max(2, 1 + len(by_company[co]))
        ws_sum.cell(row=cr, column=1, value=idx).alignment = Alignment(horizontal="center")
        ccell = ws_sum.cell(row=cr, column=2, value=co)
        ccell.hyperlink = f"#'{safe_co}'!A1"
        ccell.font = Font(bold=True, color="2563EB", underline="single")
        ws_sum.cell(row=cr, column=3, value=f"=COUNTA('{safe_co}'!A2:A{c_last})").alignment = Alignment(horizontal="center")
        ca = ws_sum.cell(row=cr, column=4, value=f"=SUM('{safe_co}'!I2:I{c_last})")
        ca.number_format = INDIAN_FMT
        ca.alignment = Alignment(horizontal="right")
        ct = ws_sum.cell(row=cr, column=5, value=f"=SUM('{safe_co}'!J2:J{c_last})")
        ct.number_format = INDIAN_FMT
        ct.alignment = Alignment(horizontal="right")
        lnk = ws_sum.cell(row=cr, column=6, value="View")
        lnk.hyperlink = f"#'{safe_co}'!A1"
        lnk.font = Font(color="2563EB", underline="single", bold=True, size=9.5)
        lnk.alignment = Alignment(horizontal="center")
        for ci in range(1, 7):
            ws_sum.cell(row=cr, column=ci).border = THIN_BORDER
        cr += 1
    if companies:
        ws_sum.merge_cells(start_row=cr, start_column=1, end_row=cr, end_column=2)
        ws_sum.cell(row=cr, column=1, value="TOTAL").alignment = Alignment(horizontal="right")
        ws_sum.cell(row=cr, column=3, value=f"=SUM(C{co_hdr+2}:C{cr-1})").alignment = Alignment(horizontal="center")
        ws_sum.cell(row=cr, column=4, value=f"=SUM(D{co_hdr+2}:D{cr-1})").number_format = INDIAN_FMT
        ws_sum.cell(row=cr, column=4).alignment = Alignment(horizontal="right")
        ws_sum.cell(row=cr, column=5, value=f"=SUM(E{co_hdr+2}:E{cr-1})").number_format = INDIAN_FMT
        ws_sum.cell(row=cr, column=5).alignment = Alignment(horizontal="right")
        for ci in range(1, 7):
            c = ws_sum.cell(row=cr, column=ci)
            c.fill = tot_fill
            c.font = Font(bold=True, size=10.5)
            c.border = TOTAL_BORDER
    for ci, w in enumerate([8, 42, 12, 22, 18, 12], start=1):
        ws_sum.column_dimensions[get_column_letter(ci)].width = w
    _style_page(ws_sum, fit_h=0)

    # Sheet 2: Yearly (All) with exact 10 columns (+ hyperlinks to Company sheets)
    ws_all = wb.create_sheet("Yearly (All)")
    _write_format_sheet(ws_all, sorted_recs, "YEARLY TOTAL", company_link_map=company_tabs)

    # Sheet 3+: One sheet per month present (exact 10 columns + hyperlinks to Company sheets)
    for m in ordered_months:
        ws_mo = wb.create_sheet(month_tabs[m])
        _write_format_sheet(ws_mo, by_month[m], f"{m.upper()} TOTAL", company_link_map=company_tabs)

    # Company-wise sheets: One sheet per company (exact 10 columns + back link to Summary)
    for co in companies:
        ws_co = wb.create_sheet(company_tabs[co])
        _write_format_sheet(ws_co, by_company[co], f"{co.upper()} TOTAL")

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
