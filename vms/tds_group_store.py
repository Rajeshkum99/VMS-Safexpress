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
    """Export TDS Group Companies report (.xlsx) with Company Summary, Month Summary & Master Data."""
    wb = Workbook()
    navy = PatternFill("solid", fgColor="0F172A")
    teal = PatternFill("solid", fgColor="0F766E")
    amber = PatternFill("solid", fgColor="FEF3C7")
    zebra = PatternFill("solid", fgColor="F8FAFC")
    tot_fill = PatternFill("solid", fgColor="DCFCE7")
    warn_fill = PatternFill("solid", fgColor="FEE2E2")

    # Sheet 1: Company Summary
    ws_co = wb.active
    ws_co.title = "Company Summary"
    ws_co.merge_cells("A1:E1")
    ws_co["A1"] = "TDS OF GROUP COMPANIES — COMPANY-WISE SUMMARY"
    ws_co["A1"].fill = navy
    ws_co["A1"].font = Font(name="Calibri", size=13.5, bold=True, color="FFFFFF")
    ws_co["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws_co.row_dimensions[1].height = 28

    for ci, h in enumerate(["Sr.", "Company Name", "Entries", "Amount Credited (₹)", "TDS Amount (₹)"], start=1):
        c = ws_co.cell(row=3, column=ci, value=h)
        c.fill = teal
        c.font = Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER

    by_co: dict[str, dict[str, float]] = {}
    for x in records:
        co = x.get("company_name") or "Unspecified"
        b = by_co.setdefault(co, {"cnt": 0, "amt": 0.0, "tds": 0.0})
        b["cnt"] += 1
        b["amt"] += float(x.get("amount_credited") or 0)
        b["tds"] += float(x.get("tds_amount") or 0)
    rr = 4
    for idx, (co, b) in enumerate(sorted(by_co.items()), start=1):
        vals = [idx, co, int(b["cnt"]), round(b["amt"], 2), round(b["tds"], 2)]
        for ci, v in enumerate(vals, start=1):
            c = ws_co.cell(row=rr, column=ci, value=v)
            c.border = THIN_BORDER
            if ci in (1, 3):
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif ci >= 4:
                c.number_format = INDIAN_FMT
                c.alignment = Alignment(horizontal="right", vertical="center")
            if idx % 2 == 0:
                c.fill = zebra
        rr += 1
    if by_co:
        ws_co.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=2)
        ws_co.cell(row=rr, column=1, value="GRAND TOTAL").alignment = Alignment(horizontal="right", vertical="center")
        ws_co.cell(row=rr, column=3, value=f"=SUM(C4:C{rr-1})").alignment = Alignment(horizontal="center", vertical="center")
        for ci in (4, 5):
            cl = get_column_letter(ci)
            c = ws_co.cell(row=rr, column=ci, value=f"=SUM({cl}4:{cl}{rr-1})")
            c.number_format = INDIAN_FMT
            c.alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 6):
            c = ws_co.cell(row=rr, column=ci)
            c.fill = tot_fill; c.font = Font(bold=True); c.border = TOTAL_BORDER
    for ci, w in enumerate([7, 46, 11, 20, 18], start=1):
        ws_co.column_dimensions[get_column_letter(ci)].width = w
    ws_co.page_setup.orientation = ws_co.ORIENTATION_LANDSCAPE
    ws_co.page_setup.fitToWidth = 1
    ws_co.sheet_properties.pageSetUpPr.fitToPage = True

    # Sheet 2: Month-wise Summary
    ws_m = wb.create_sheet("Month-wise Summary")
    ws_m.merge_cells("A1:E1")
    ws_m["A1"] = "TDS OF GROUP COMPANIES — MONTH-WISE SUMMARY"
    ws_m["A1"].fill = navy
    ws_m["A1"].font = Font(name="Calibri", size=13.5, bold=True, color="FFFFFF")
    ws_m["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws_m.row_dimensions[1].height = 28
    for ci, h in enumerate(["Sr.", "Month", "Entries", "Amount Credited (₹)", "TDS Amount (₹)"], start=1):
        c = ws_m.cell(row=3, column=ci, value=h)
        c.fill = teal; c.font = Font(bold=True, color="FFFFFF"); c.alignment = Alignment(horizontal="center", vertical="center"); c.border = THIN_BORDER
    mo_order = {"April": 1, "May": 2, "June": 3, "July": 4, "Aug": 5, "Sep": 6, "Oct": 7, "Nov": 8, "Dec": 9, "Jan": 10, "Feb": 11, "Mar": 12}
    by_m: dict[str, dict[str, float]] = {}
    for x in records:
        mo = x.get("month") or "Unspecified"
        b = by_m.setdefault(mo, {"cnt": 0, "amt": 0.0, "tds": 0.0})
        b["cnt"] += 1
        b["amt"] += float(x.get("amount_credited") or 0)
        b["tds"] += float(x.get("tds_amount") or 0)
    rr = 4
    for idx, (mo, b) in enumerate(sorted(by_m.items(), key=lambda kv: mo_order.get(kv[0], 99)), start=1):
        vals = [idx, mo, int(b["cnt"]), round(b["amt"], 2), round(b["tds"], 2)]
        for ci, v in enumerate(vals, start=1):
            c = ws_m.cell(row=rr, column=ci, value=v); c.border = THIN_BORDER
            if ci in (1, 3): c.alignment = Alignment(horizontal="center", vertical="center")
            elif ci >= 4: c.number_format = INDIAN_FMT; c.alignment = Alignment(horizontal="right", vertical="center")
            if idx % 2 == 0: c.fill = zebra
        rr += 1
    if by_m:
        ws_m.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=2)
        ws_m.cell(row=rr, column=1, value="GRAND TOTAL").alignment = Alignment(horizontal="right", vertical="center")
        ws_m.cell(row=rr, column=3, value=f"=SUM(C4:C{rr-1})").alignment = Alignment(horizontal="center", vertical="center")
        for ci in (4, 5):
            cl = get_column_letter(ci)
            c = ws_m.cell(row=rr, column=ci, value=f"=SUM({cl}4:{cl}{rr-1})")
            c.number_format = INDIAN_FMT; c.alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 6):
            c = ws_m.cell(row=rr, column=ci)
            c.fill = tot_fill; c.font = Font(bold=True); c.border = TOTAL_BORDER
    for ci, w in enumerate([7, 18, 11, 20, 18], start=1):
        ws_m.column_dimensions[get_column_letter(ci)].width = w

    # Sheet 3: Master Data (exact user format)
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
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
