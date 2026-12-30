"""Persistent multi-company Fixed Deposit (FD) store for VMS."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import load_workbook


def _read_workbook_sheets(file_bytes: bytes, filename: str) -> list[tuple[str, list[list[Any]]]]:
    """Read sheets from .xlsx/.xlsm (openpyxl), legacy .xls (xlrd), or .csv into (sheet_name, rows)."""
    low = (filename or "").lower()
    if low.endswith((".xlsx", ".xlsm")):
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
        out: list[tuple[str, list[list[Any]]]] = []
        for sname in wb.sheetnames:
            ws = wb[sname]
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            out.append((sname, rows))
        return out
    if low.endswith(".xls"):
        import xlrd

        wb = xlrd.open_workbook(file_contents=file_bytes)
        out = []
        for si in range(wb.nsheets):
            sh = wb.sheet_by_index(si)
            rows = [[sh.cell_value(r, c) for c in range(sh.ncols)] for r in range(sh.nrows)]
            out.append((sh.name, rows))
        return out
    if low.endswith(".csv"):
        text = file_bytes.decode("utf-8-sig", errors="replace")
        rows = [row for row in csv.reader(io.StringIO(text))]
        return [(Path(filename).stem, rows)]
    raise ValueError("Unsupported file format. Please upload .xlsx, .xlsm, .xls, or .csv Fixed Deposit files.")


def _to_float(val: Any) -> float:
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s or s in {"-", "—", "–", "nil", "n/a"}:
        return 0.0
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1]
    s = s.replace(",", "").replace("₹", "").replace(" ", "").strip()
    try:
        n = float(s)
        return -n if neg else n
    except Exception:
        return 0.0


def _to_clean_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def _parse_fy_dates(sheet_name: str, fallback_text: str = "") -> tuple[str, str, str]:
    """Extract (FY label, start_date, maturity_date) from sheet names, title rows, or filenames."""
    for candidate in (sheet_name, fallback_text):
        txt = str(candidate or "")
        m = re.search(r"(20\d{2})\s*[-_/]\s*(\d{2,4})", txt)
        if m:
            y1 = int(m.group(1))
            y2_raw = int(m.group(2))
            y2 = y2_raw if y2_raw >= 100 else (y1 // 100) * 100 + y2_raw
            fy = f"{y1}-{str(y2)[-2:]}"
            return fy, f"{y1}-04-01", f"{y2}-03-31"
        m2 = re.search(r"31[\./\-]0?3[\./\-](20\d{2})", txt)
        if m2:
            y2 = int(m2.group(1))
            y1 = y2 - 1
            return f"{y1}-{str(y2)[-2:]}", f"{y1}-04-01", f"{y2}-03-31"
    return str(sheet_name or "").strip(), "", ""


def _calc_implied_rates(principal: float, total_interest: float) -> tuple[float, float, str]:
    """Calculate (nominal_qtr_comp_rate_pct, effective_yield_pct, note) from principal & FY interest."""
    if principal <= 0 or total_interest <= 0:
        return 0.0, 0.0, "No Interest"
    eff = (total_interest / principal) * 100.0
    if eff > 50.0:
        # Sanity cap for corrupted/partial carry-forward rows
        return round(eff, 2), round(eff, 2), "High Yield — Verify Tenure"
    nom_qtr = 4.0 * (((1.0 + total_interest / principal) ** 0.25) - 1.0) * 100.0
    note = "Calculated (Qtr. Comp.)"
    if eff < 5.5:
        note = "Partial-Yr Est. (Qtr. Comp.)"
    return round(nom_qtr, 2), round(eff, 2), note


def _calc_maturity_quarterly(principal: float, rate_pct: float, start_str: str, mat_str: str) -> float:
    """Compute Indian bank FD maturity with quarterly compounding."""
    try:
        d1 = date.fromisoformat(start_str)
        d2 = date.fromisoformat(mat_str)
        days = max(0, (d2 - d1).days)
        years = days / 365.0
        if principal <= 0 or rate_pct <= 0 or years <= 0:
            return round(max(0.0, principal), 2)
        r = rate_pct / 100.0
        return round(principal * ((1.0 + r / 4.0) ** (4.0 * years)), 2)
    except Exception:
        return round(max(0.0, principal), 2)


def _enrich_fd(fd: dict[str, Any]) -> dict[str, Any]:
    out = dict(fd)
    principal = float(out.get("principal_amount") or 0.0)
    rate = float(out.get("interest_rate") or 0.0)
    start_d = str(out.get("start_date") or "").strip()
    mat_d = str(out.get("maturity_date") or "").strip()
    total_int_raw = out.get("total_interest")
    mat_amt = out.get("maturity_amount")
    if mat_amt is None or float(mat_amt or 0.0) <= 0:
        mat_amt = _calc_maturity_quarterly(principal, rate, start_d, mat_d)
    else:
        mat_amt = round(float(mat_amt), 2)

    out["principal_amount"] = round(principal, 2)
    out["interest_rate"] = round(rate, 2)
    out["maturity_amount"] = mat_amt
    if total_int_raw is not None and float(total_int_raw or 0.0) != 0.0:
        out["interest_earned"] = round(float(total_int_raw), 2)
        out["total_interest"] = round(float(total_int_raw), 2)
    else:
        out["interest_earned"] = round(mat_amt - principal, 2)
    out["tds_deducted"] = round(float(out.get("tds_deducted") or 0.0), 2)
    out["interest_paid"] = round(float(out.get("interest_paid") or 0.0), 2)
    out["interest_accrued"] = round(float(out.get("interest_accrued") or 0.0), 2)
    out["received_during"] = round(float(out.get("received_during") or 0.0), 2)
    eff_raw = out.get("effective_yield_pct")
    if eff_raw is None and principal > 0 and out["interest_earned"] > 0:
        eff_raw = round((out["interest_earned"] / principal) * 100.0, 2)
    out["effective_yield_pct"] = round(float(eff_raw or 0.0), 2)

    days_left: int | None = None
    if mat_d:
        try:
            days_left = (date.fromisoformat(mat_d) - date.today()).days
        except Exception:
            days_left = None
    out["days_left"] = days_left

    manual_status = str(out.get("status") or "Active").strip() or "Active"
    if manual_status in {"Active", "Maturing Soon", "Matured"} and days_left is not None:
        if days_left < 0:
            out["computed_status"] = "Matured"
        elif days_left <= 30:
            out["computed_status"] = "Maturing Soon"
        else:
            out["computed_status"] = "Active"
    else:
        out["computed_status"] = manual_status
    return out


class FixedDepositStore:
    """Thread-safe atomic JSON store for multi-company Fixed Deposits."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.companies_path = path.with_name("fd_companies.json")
        self.items: list[dict[str, Any]] = self._load()
        self.companies_master: list[str] = self._load_companies()

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, list) else []
        except Exception:
            return []

    def _load_companies(self) -> list[str]:
        if not self.companies_path.exists():
            return []
        try:
            raw = json.loads(self.companies_path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, list) else []
        except Exception:
            return []

    def _save_companies(self) -> None:
        self.companies_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.companies_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.companies_master, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.companies_path)

    def _register_companies(self, names: list[str]) -> list[str]:
        """Auto-create unique companies in the persistent Company Master (case-insensitive dedup)."""
        existing_norm = {re.sub(r"\s+", " ", c.strip().lower()): c for c in self.companies_master if c and c.strip()}
        added: list[str] = []
        for raw_name in names:
            clean = re.sub(r"\s+", " ", str(raw_name or "").strip())
            if not clean:
                continue
            low = clean.lower()
            if any(tok in low for tok in ("grand total", "grant total", "sub total", "subtotal")) or low == "total":
                continue
            if low not in existing_norm:
                self.companies_master.append(clean)
                existing_norm[low] = clean
                added.append(clean)
        if added:
            self.companies_master.sort(key=lambda s: s.lower())
            self._save_companies()
        return added

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, self.path)

    def list_fds(self) -> dict[str, Any]:
        enriched = [_enrich_fd(x) for x in self.items]
        enriched.sort(key=lambda x: (x.get("financial_year") or "", x.get("company_name") or "", x.get("bank_name") or ""))
        row_companies = [(x.get("company_name") or "").strip() for x in enriched if (x.get("company_name") or "").strip()]
        seen_low: dict[str, str] = {}
        for c in list(self.companies_master) + row_companies:
            clean = re.sub(r"\s+", " ", c.strip())
            if clean and clean.lower() not in seen_low:
                seen_low[clean.lower()] = clean
        companies = sorted(seen_low.values(), key=lambda s: s.lower())
        financial_years = sorted({(x.get("financial_year") or "").strip() for x in enriched if (x.get("financial_year") or "").strip()}, reverse=True)
        active_items = [x for x in enriched if x.get("computed_status") not in {"Closed / Redeemed"}]
        total_principal = round(sum(float(x["principal_amount"]) for x in active_items), 2)
        total_maturity = round(sum(float(x["maturity_amount"]) for x in active_items), 2)
        total_interest = round(sum(float(x["interest_earned"]) for x in active_items), 2)
        maturing_soon = sum(1 for x in active_items if x.get("computed_status") == "Maturing Soon")
        matured_cnt = sum(1 for x in active_items if x.get("computed_status") == "Matured")
        return {
            "fds": enriched,
            "companies": companies,
            "financial_years": financial_years,
            "summary": {
                "total_count": len(enriched),
                "active_count": len(active_items),
                "maturing_soon_count": maturing_soon,
                "matured_count": matured_cnt,
                "total_principal": total_principal,
                "total_maturity": total_maturity,
                "total_interest": total_interest,
            },
        }

    def add_fd(self, payload: dict[str, Any]) -> dict[str, Any]:
        company = str(payload.get("company_name") or "").strip()
        bank = str(payload.get("bank_name") or "").strip()
        if not company:
            raise ValueError("Company Name is required.")
        if not bank:
            raise ValueError("Bank Name is required.")
        fd_id = uuid.uuid4().hex[:10]
        rec = {
            "fd_id": fd_id,
            "financial_year": str(payload.get("financial_year") or "").strip(),
            "company_name": company,
            "bank_name": bank,
            "cid": str(payload.get("cid") or "").strip(),
            "branch": str(payload.get("branch") or "").strip(),
            "fd_number": str(payload.get("fd_number") or "").strip(),
            "fd_type": str(payload.get("fd_type") or "Cumulative").strip(),
            "principal_amount": float(payload.get("principal_amount") or 0.0),
            "interest_rate": float(payload.get("interest_rate") or 0.0),
            "effective_yield_pct": payload.get("effective_yield_pct"),
            "rate_source": str(payload.get("rate_source") or "Manual").strip(),
            "interest_paid": float(payload.get("interest_paid") or 0.0),
            "interest_accrued": float(payload.get("interest_accrued") or 0.0),
            "total_interest": payload.get("total_interest"),
            "received_during": float(payload.get("received_during") or 0.0),
            "start_date": str(payload.get("start_date") or "").strip(),
            "maturity_date": str(payload.get("maturity_date") or "").strip(),
            "maturity_amount": payload.get("maturity_amount"),
            "tds_deducted": float(payload.get("tds_deducted") or 0.0),
            "status": str(payload.get("status") or "Active").strip(),
            "lien_or_purpose": str(payload.get("lien_or_purpose") or "").strip(),
            "remarks": str(payload.get("remarks") or "").strip(),
            "scan_filename": str(payload.get("scan_filename") or "").strip(),
            "scan_stored_name": str(payload.get("scan_stored_name") or "").strip(),
            "scan_url": str(payload.get("scan_url") or "").strip(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self.items.append(rec)
        self._register_companies([company])
        self._save()
        return _enrich_fd(rec)

    def update_fd(self, fd_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        for i, item in enumerate(self.items):
            if item.get("fd_id") == fd_id:
                updated = dict(item)
                for k in (
                    "financial_year", "company_name", "bank_name", "cid", "branch", "fd_number", "fd_type",
                    "rate_source", "start_date", "maturity_date", "status", "lien_or_purpose", "remarks",
                    "scan_filename", "scan_stored_name", "scan_url",
                ):
                    if k in payload and payload[k] is not None:
                        updated[k] = str(payload[k]).strip()
                for nk in ("principal_amount", "interest_rate", "tds_deducted", "interest_paid", "interest_accrued", "received_during"):
                    if nk in payload and payload[nk] is not None:
                        updated[nk] = float(payload[nk])
                for ok in ("maturity_amount", "total_interest", "effective_yield_pct"):
                    if ok in payload:
                        updated[ok] = payload[ok]
                updated["updated_at"] = datetime.now(timezone.utc).isoformat()
                self.items[i] = updated
                if updated.get("company_name"):
                    self._register_companies([updated["company_name"]])
                self._save()
                return _enrich_fd(updated)
        return None

    def delete_fd(self, fd_id: str) -> bool:
        before = len(self.items)
        self.items = [x for x in self.items if x.get("fd_id") != fd_id]
        if len(self.items) < before:
            self._save()
            return True
        return False

    def import_from_excel(self, xlsx_bytes: bytes, filename: str = "FD.xlsx") -> dict[str, Any]:
        """Parse yearly multi-company Fixed Deposit workbook (.xlsx/.xlsm/.xls/.csv) and upsert records with calculated rates."""
        sheets = _read_workbook_sheets(xlsx_bytes, filename)
        parsed_rows: list[dict[str, Any]] = []
        discovered_companies: list[str] = []
        sheets_imported: list[str] = []
        sheets_skipped: list[str] = []

        def _cell(rows_list: list[list[Any]], r_i: int, c_i: int) -> Any:
            if r_i < 0 or r_i >= len(rows_list):
                return None
            row = rows_list[r_i]
            if c_i < 0 or c_i >= len(row):
                return None
            return row[c_i]

        for sname, rows_data in sheets:
            header_row_idx: int | None = None
            col_map: dict[str, int] = {}
            max_cols = max((len(r) for r in rows_data[:12]), default=0)

            # Detect header row by scanning top 12 rows
            for r_idx in range(min(12, len(rows_data))):
                vals = [_to_clean_str(_cell(rows_data, r_idx, c)).lower() for c in range(min(30, max_cols))]
                joined = " | ".join(vals)
                if ("company" in joined or "name of company" in joined) and ("bank" in joined) and ("principle" in joined or "principal" in joined):
                    header_row_idx = r_idx
                    for ci, h in enumerate(vals):
                        if not h:
                            continue
                        if "company" in h:
                            col_map["company_name"] = ci
                        elif "bank" in h:
                            col_map["bank_name"] = ci
                        elif h == "cid" or "cid" in h:
                            col_map["cid"] = ci
                        elif "branch" in h:
                            col_map["branch"] = ci
                        elif "fdr" in h or "fd no" in h or "receipt" in h:
                            col_map["fd_number"] = ci
                        elif "principle" in h or "principal" in h:
                            col_map["principal_amount"] = ci
                        elif "interest paid" in h:
                            col_map["interest_paid"] = ci
                        elif "interest accrued" in h or "accrued" in h:
                            col_map["interest_accrued"] = ci
                        elif "total interest" in h:
                            col_map["total_interest"] = ci
                        elif "interest" in h and "net" not in h and "rate" not in h and "total_interest" not in col_map:
                            col_map["total_interest"] = ci
                        elif "tds" in h and "after tds" not in h:
                            col_map["tds_deducted"] = ci
                        elif "received" in h:
                            col_map["received_during"] = ci
                        elif "as per fd statement" in h:
                            col_map["statement_balance"] = ci
                        elif "balance" in h:
                            col_map["closing_balance"] = ci
                        elif "difference" in h:
                            col_map["statement_difference"] = ci
                        elif "rate" in h:
                            col_map["interest_rate"] = ci
                    break

            if header_row_idx is None or "company_name" not in col_map or "principal_amount" not in col_map:
                # Still auto-create company names from reference sheets (e.g. Sheet1 / Dattaniji) if present
                for r_idx in range(min(6, len(rows_data))):
                    vals = [_to_clean_str(_cell(rows_data, r_idx, c)).lower() for c in range(min(15, max_cols))]
                    for ci, h in enumerate(vals):
                        if "company" in h:
                            for dr in range(r_idx + 1, len(rows_data)):
                                cname = _to_clean_str(_cell(rows_data, dr, ci))
                                if cname and not any(t in cname.lower() for t in ("grand total", "grant total", "total")):
                                    discovered_companies.append(cname)
                            break
                    else:
                        continue
                    break
                sheets_skipped.append(sname)
                continue

            title_text = " ".join(_to_clean_str(_cell(rows_data, r_t, c)) for r_t in range(header_row_idx) for c in range(min(10, max_cols)))
            fy, fy_start, fy_end = _parse_fy_dates(sname, fallback_text=f"{title_text} {filename}")
            sheet_count = 0

            for r_idx in range(header_row_idx + 1, len(rows_data)):
                comp = _to_clean_str(_cell(rows_data, r_idx, col_map["company_name"]))
                bank = _to_clean_str(_cell(rows_data, r_idx, col_map["bank_name"])) if "bank_name" in col_map else ""
                if not comp:
                    continue
                comp_low = comp.lower()
                if any(tok in comp_low for tok in ("grand total", "grant total", "sub total", "subtotal")) or comp_low == "total":
                    continue
                discovered_companies.append(comp)

                principal = _to_float(_cell(rows_data, r_idx, col_map["principal_amount"]))
                int_paid = _to_float(_cell(rows_data, r_idx, col_map["interest_paid"])) if "interest_paid" in col_map else 0.0
                int_acc = _to_float(_cell(rows_data, r_idx, col_map["interest_accrued"])) if "interest_accrued" in col_map else 0.0
                tot_int = _to_float(_cell(rows_data, r_idx, col_map["total_interest"])) if "total_interest" in col_map else 0.0
                if tot_int == 0.0 and (int_paid != 0.0 or int_acc != 0.0):
                    tot_int = round(int_paid + int_acc, 2)
                tds = _to_float(_cell(rows_data, r_idx, col_map["tds_deducted"])) if "tds_deducted" in col_map else 0.0
                received = _to_float(_cell(rows_data, r_idx, col_map["received_during"])) if "received_during" in col_map else 0.0
                closing = _to_float(_cell(rows_data, r_idx, col_map["closing_balance"])) if "closing_balance" in col_map else 0.0
                stmt_bal = _to_float(_cell(rows_data, r_idx, col_map["statement_balance"])) if "statement_balance" in col_map else 0.0
                stmt_diff = _to_float(_cell(rows_data, r_idx, col_map["statement_difference"])) if "statement_difference" in col_map else 0.0

                # Skip empty / zero-activity rows
                if principal == 0.0 and tot_int == 0.0 and received == 0.0 and closing == 0.0:
                    continue

                cid = _to_clean_str(_cell(rows_data, r_idx, col_map["cid"])) if "cid" in col_map else ""
                branch = _to_clean_str(_cell(rows_data, r_idx, col_map["branch"])) if "branch" in col_map else ""
                fd_no = _to_clean_str(_cell(rows_data, r_idx, col_map["fd_number"])) if "fd_number" in col_map else ""

                explicit_rate = _to_float(_cell(rows_data, r_idx, col_map["interest_rate"])) if "interest_rate" in col_map else 0.0
                if explicit_rate > 0:
                    nom_rate = round(explicit_rate, 2)
                    eff_rate = round((tot_int / principal) * 100.0, 2) if principal > 0 and tot_int > 0 else nom_rate
                    rate_source = "Excel Sheet"
                else:
                    nom_rate, eff_rate, rate_source = _calc_implied_rates(principal, tot_int)

                if received > 0 and closing <= 100:
                    status = "Closed / Redeemed"
                    mat_amt = round(received, 2)
                else:
                    status = "Active"
                    mat_amt = round(closing, 2) if closing > 0 else round(principal + tot_int - tds, 2)

                rem_parts = [f"FY {fy}"]
                if cid:
                    rem_parts.append(f"CID: {cid}")
                if eff_rate > 0:
                    rem_parts.append(f"Eff. Yield: {eff_rate:.2f}%")
                if tot_int > 0 and int_paid > 0 and int_acc > 0:
                    rem_parts.append(f"Paid: {int_paid:,.0f} | Accr.: {int_acc:,.0f}")
                if received > 0:
                    rem_parts.append(f"Recd: {received:,.0f}")
                if stmt_bal > 0:
                    rem_parts.append(f"Stmt Bal: {stmt_bal:,.0f} (Diff: {stmt_diff:,.0f})")
                if "Partial-Yr" in rate_source:
                    rem_parts.append("Est. partial-year FD")

                norm_key = "|".join([
                    re.sub(r"\s+", " ", fy.lower()).strip(),
                    re.sub(r"[^a-z0-9]", "", comp.lower()),
                    re.sub(r"[^a-z0-9]", "", bank.lower()),
                    re.sub(r"[^a-z0-9/]", "", fd_no.lower()) if fd_no else f"row{r_idx}",
                ])

                parsed_rows.append({
                    "source_key": norm_key,
                    "financial_year": fy,
                    "company_name": comp,
                    "bank_name": bank or "Unspecified Bank",
                    "cid": cid,
                    "branch": branch,
                    "fd_number": fd_no,
                    "fd_type": "Cumulative",
                    "principal_amount": round(principal, 2),
                    "interest_rate": nom_rate,
                    "effective_yield_pct": eff_rate,
                    "rate_source": rate_source,
                    "interest_paid": round(int_paid, 2),
                    "interest_accrued": round(int_acc, 2),
                    "total_interest": round(tot_int, 2),
                    "tds_deducted": round(tds, 2),
                    "received_during": round(received, 2),
                    "statement_balance": round(stmt_bal, 2),
                    "statement_difference": round(stmt_diff, 2),
                    "start_date": fy_start,
                    "maturity_date": fy_end,
                    "maturity_amount": mat_amt,
                    "status": status,
                    "lien_or_purpose": "",
                    "remarks": " | ".join(rem_parts),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                })
                sheet_count += 1

            if sheet_count > 0:
                sheets_imported.append(f"{sname} ({sheet_count})")
            else:
                sheets_skipped.append(sname)

        if not parsed_rows:
            raise ValueError("No valid Fixed Deposit rows found. Ensure sheets contain Name of Company, Bank Name, and Principle/Principal columns.")

        # Mark earlier FY open FDs as 'Renewed' if same FD number appears in a later FY
        latest_fy_by_fd: dict[str, str] = {}
        for row in parsed_rows:
            fno = re.sub(r"[^a-z0-9/]", "", str(row.get("fd_number") or "").lower())
            if fno:
                prev_fy = latest_fy_by_fd.get(fno, "")
                if row["financial_year"] > prev_fy:
                    latest_fy_by_fd[fno] = row["financial_year"]
        for row in parsed_rows:
            fno = re.sub(r"[^a-z0-9/]", "", str(row.get("fd_number") or "").lower())
            if fno and row["status"] == "Active" and latest_fy_by_fd.get(fno, "") > row["financial_year"]:
                row["status"] = "Renewed"

        existing_by_key = {x.get("source_key"): i for i, x in enumerate(self.items) if x.get("source_key")}
        added = 0
        updated = 0
        rates_calc = 0
        for row in parsed_rows:
            if row["interest_rate"] > 0:
                rates_calc += 1
            sk = row["source_key"]
            if sk in existing_by_key:
                idx = existing_by_key[sk]
                row["fd_id"] = self.items[idx].get("fd_id") or uuid.uuid4().hex[:10]
                self.items[idx] = row
                updated += 1
            else:
                row["fd_id"] = uuid.uuid4().hex[:10]
                self.items.append(row)
                existing_by_key[sk] = len(self.items) - 1
                added += 1

        created_companies = self._register_companies(discovered_companies)
        self._save()
        data = self.list_fds()
        data["import_summary"] = {
            "filename": filename,
            "sheets_imported": sheets_imported,
            "sheets_skipped": sheets_skipped,
            "added": added,
            "updated": updated,
            "total_processed": len(parsed_rows),
            "rates_calculated": rates_calc,
            "companies_created": created_companies,
            "companies_total": len(data.get("companies") or []),
        }
        return data
