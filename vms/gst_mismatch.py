"""Parser and Excel exporter for Oracle GST Mismatch reports."""

from __future__ import annotations

import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd


def _clean_val(val: Any) -> str:
    if val is None:
        return ""
    try:
        if pd.isna(val):
            return ""
    except Exception:
        pass
    if isinstance(val, datetime):
        return val.strftime("%d-%m-%Y")
    text = str(val).strip()
    if text.lower() in {"nan", "none", "nat", "null"}:
        return ""
    if text.endswith(" 00:00:00"):
        text = text[:-9].strip()
    return text


def _to_float(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        if pd.isna(val):
            return 0.0
    except Exception:
        pass
    if isinstance(val, (int, float)):
        return float(val)
    s = re.sub(r"[,\s₹]", "", str(val).strip())
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _find_col(columns: list[str], candidates: list[str]) -> str | None:
    norm_map = {re.sub(r"[^a-z0-9]+", "", c.lower()): c for c in columns}
    for cand in candidates:
        c_norm = re.sub(r"[^a-z0-9]+", "", cand.lower())
        if c_norm in norm_map:
            return norm_map[c_norm]
    for col in columns:
        low = col.lower()
        for cand in candidates:
            if cand.lower() in low:
                return col
    return None


def parse_oracle_gst_mismatch(file_bytes: bytes, filename: str) -> dict[str, Any]:
    """Parse an Oracle GST Mismatch Excel/CSV export into structured rows and KPIs."""
    ext = Path(filename).suffix.lower()
    buf = io.BytesIO(file_bytes)
    if ext == ".csv":
        raw_df = pd.read_csv(buf, header=None, dtype=object)
    else:
        raw_df = pd.read_excel(buf, header=None, dtype=object)

    if raw_df.empty:
        raise ValueError("Uploaded GST Mismatch file is empty.")

    # Auto-detect the header row containing Oracle GST Mismatch column names
    header_idx = 0
    for idx in range(min(15, len(raw_df))):
        row_vals = [_clean_val(v).lower() for v in raw_df.iloc[idx].tolist()]
        joined = " | ".join(row_vals)
        if (
            "supplier name" in joined
            or "supplier gstin" in joined
            or "vendor reco category" in joined
            or "taxable value" in joined
            or "invoice/doc no" in joined
        ):
            header_idx = idx
            break

    raw_headers = [_clean_val(v) or f"Column_{i + 1}" for i, v in enumerate(raw_df.iloc[header_idx].tolist())]
    # Deduplicate headers if any
    seen_h: dict[str, int] = {}
    columns: list[str] = []
    for h in raw_headers:
        if h in seen_h:
            seen_h[h] += 1
            columns.append(f"{h}_{seen_h[h]}")
        else:
            seen_h[h] = 1
            columns.append(h)

    data_df = raw_df.iloc[header_idx + 1 :].copy()
    data_df.columns = columns
    data_df = data_df.dropna(how="all")

    col_cat = _find_col(columns, ["Vendor Reco Category", "Reco Category", "Category"])
    col_subcat = _find_col(columns, ["Vendor Reco Sub-Category", "Sub-Category", "Sub Category"])
    col_reason = _find_col(columns, ["Mismatch Reason", "Reason"])
    col_err = _find_col(columns, ["Error Message", "Error"])
    col_sup_gstin = _find_col(columns, ["Supplier GSTIN"])
    col_sup_name = _find_col(columns, ["Supplier Name", "Vendor Name", "Party Name"])
    col_buyer_gstin = _find_col(columns, ["Buyer GSTIN"])
    col_doc_type = _find_col(columns, ["Document Type", "Doc Type"])
    col_inv_no = _find_col(columns, ["Invoice/Doc No.", "Invoice No", "Doc No"])
    col_inv_date = _find_col(columns, ["Invoice/Doc Date", "Invoice Date", "Doc Date"])
    col_inv_val = _find_col(columns, ["Invoice/Doc Value", "Invoice Value", "Doc Value"])
    col_acc_no = _find_col(columns, ["Accounting Doc No."])
    col_acc_date = _find_col(columns, ["Accounting Doc Date"])
    col_taxable = _find_col(columns, ["Taxable Value", "Taxable"])
    col_rate = _find_col(columns, ["Total GST Rate", "GST Rate", "Rate"])
    col_igst = _find_col(columns, ["IGST Amt", "IGST"])
    col_cgst = _find_col(columns, ["CGST Amt", "CGST"])
    col_sgst = _find_col(columns, ["SGST/UTGST Amt", "SGST Amt", "SGST"])
    col_cess = _find_col(columns, ["Cess Amt", "Cess"])
    col_hsn = _find_col(columns, ["HSN/SAC", "HSN"])
    col_pos = _find_col(columns, ["Place of Supply"])
    col_state = _find_col(columns, ["State"])
    col_vtype = _find_col(columns, ["Vendor Type"])
    col_year = _find_col(columns, ["Year"])
    col_month = _find_col(columns, ["Month"])
    col_src = _find_col(columns, ["Source File", "Source"])

    rows: list[dict[str, Any]] = []
    suppliers_set: set[str] = set()
    categories_set: set[str] = set()
    states_set: set[str] = set()
    periods_set: set[str] = set()

    tot_taxable = 0.0
    tot_igst = 0.0
    tot_cgst = 0.0
    tot_sgst = 0.0
    tot_cess = 0.0
    tot_inv_val = 0.0

    for _, raw_row in data_df.iterrows():
        raw_dict = {col: _clean_val(raw_row[col]) for col in columns}
        if not any(raw_dict.values()):
            continue

        sup_name = raw_dict.get(col_sup_name or "", "")
        cat = raw_dict.get(col_cat or "", "")
        state = raw_dict.get(col_state or "", "") or raw_dict.get(col_pos or "", "")
        yr = raw_dict.get(col_year or "", "")
        mo = raw_dict.get(col_month or "", "")
        period = f"{yr}-{mo.zfill(2)}" if yr and mo else (yr or mo)

        inv_val = _to_float(raw_dict.get(col_inv_val or "", 0))
        taxable = _to_float(raw_dict.get(col_taxable or "", 0))
        igst = _to_float(raw_dict.get(col_igst or "", 0))
        cgst = _to_float(raw_dict.get(col_cgst or "", 0))
        sgst = _to_float(raw_dict.get(col_sgst or "", 0))
        cess = _to_float(raw_dict.get(col_cess or "", 0))

        if sup_name:
            suppliers_set.add(sup_name)
        if cat:
            categories_set.add(cat)
        if state:
            states_set.add(state)
        if period:
            periods_set.add(period)

        tot_inv_val += inv_val
        tot_taxable += taxable
        tot_igst += igst
        tot_cgst += cgst
        tot_sgst += sgst
        tot_cess += cess

        rows.append(
            {
                "category": cat,
                "sub_category": raw_dict.get(col_subcat or "", ""),
                "mismatch_reason": raw_dict.get(col_reason or "", ""),
                "error_message": raw_dict.get(col_err or "", ""),
                "supplier_gstin": raw_dict.get(col_sup_gstin or "", ""),
                "supplier_name": sup_name,
                "buyer_gstin": raw_dict.get(col_buyer_gstin or "", ""),
                "doc_type": raw_dict.get(col_doc_type or "", ""),
                "invoice_no": raw_dict.get(col_inv_no or "", ""),
                "invoice_date": raw_dict.get(col_inv_date or "", ""),
                "invoice_value": round(inv_val, 2),
                "accounting_doc_no": raw_dict.get(col_acc_no or "", ""),
                "accounting_doc_date": raw_dict.get(col_acc_date or "", ""),
                "taxable_value": round(taxable, 2),
                "gst_rate": raw_dict.get(col_rate or "", ""),
                "igst_amt": round(igst, 2),
                "cgst_amt": round(cgst, 2),
                "sgst_amt": round(sgst, 2),
                "cess_amt": round(cess, 2),
                "hsn_sac": raw_dict.get(col_hsn or "", ""),
                "place_of_supply": raw_dict.get(col_pos or "", ""),
                "state": state,
                "vendor_type": raw_dict.get(col_vtype or "", ""),
                "year": yr,
                "month": mo,
                "period": period,
                "source_file": raw_dict.get(col_src or "", ""),
                "raw": raw_dict,
            }
        )

    if not rows:
        raise ValueError("No valid GST Mismatch rows found in the uploaded file.")

    return {
        "filename": filename,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "columns": columns,
        "record_count": len(rows),
        "unique_suppliers": len(suppliers_set),
        "total_invoice_value": round(tot_inv_val, 2),
        "total_taxable_value": round(tot_taxable, 2),
        "total_igst": round(tot_igst, 2),
        "total_cgst": round(tot_cgst, 2),
        "total_sgst": round(tot_sgst, 2),
        "total_cess": round(tot_cess, 2),
        "total_gst": round(tot_igst + tot_cgst + tot_sgst + tot_cess, 2),
        "categories": sorted(categories_set),
        "states": sorted(states_set),
        "periods": sorted(periods_set),
        "rows": rows,
    }


def export_gst_mismatch_excel(data: dict[str, Any], followups: dict[str, Any] | None = None) -> bytes:
    """Export Oracle GST Mismatch report and Vendor-wise Follow-up Summary to Excel (.xlsx)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "GST Mismatch"

    columns: list[str] = data.get("columns") or []
    rows: list[dict[str, Any]] = data.get("rows") or []

    if not columns:
        columns = [
            "Vendor Reco Category",
            "Vendor Reco Sub-Category",
            "Mismatch Reason",
            "Error Message",
            "Supplier GSTIN",
            "Supplier Name",
            "Buyer GSTIN",
            "Document Type",
            "Invoice/Doc No.",
            "Invoice/Doc Date",
            "Invoice/Doc Value",
            "Accounting Doc No.",
            "Accounting Doc Date",
            "Taxable Value",
            "Total GST Rate",
            "IGST Amt",
            "CGST Amt",
            "SGST/UTGST Amt",
            "Cess Amt",
            "HSN/SAC",
            "Place of Supply",
            "State",
            "Vendor Type",
            "Year",
            "Month",
            "Source File",
        ]

    hdr_fill = PatternFill("solid", fgColor="0F5132")
    hdr_font = Font(bold=True, color="FFFFFF", size=10)
    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for c_idx, col_name in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=c_idx, value=col_name)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border

    numeric_keys = {"value", "taxable", "igst", "cgst", "sgst", "utgst", "cess", "amt"}
    for r_idx, row in enumerate(rows, start=2):
        raw = row.get("raw") or {}
        for c_idx, col_name in enumerate(columns, start=1):
            val = raw.get(col_name, "")
            cell = ws.cell(row=r_idx, column=c_idx)
            if any(k in col_name.lower() for k in numeric_keys) and val != "":
                cell.value = _to_float(val)
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.value = val
                cell.alignment = Alignment(vertical="center")
            cell.border = border

    for c_idx, col_name in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = max(14, min(36, len(col_name) + 6))

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(1, len(rows) + 1)}"

    # Second worksheet: Vendor Summary & Follow-up
    ws_sum = wb.create_sheet(title="Vendor Summary & Followup")
    sum_headers = [
        "Sr. No.",
        "Supplier Name",
        "Supplier GSTIN",
        "State",
        "Mismatch Docs",
        "Taxable Value",
        "Total GST",
        "Invoice Value",
        "Follow-up Status",
        "Follow-up Remarks",
        "Updated At",
    ]
    for c_idx, h in enumerate(sum_headers, start=1):
        cell = ws_sum.cell(row=1, column=c_idx, value=h)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    f_map = followups or {}
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        sname = row.get("supplier_name") or "Unknown"
        gstin = row.get("supplier_gstin") or ""
        gkey = f"{sname.strip().lower()}|{gstin.strip().upper()}"
        if gkey not in grouped:
            grouped[gkey] = {
                "supplier_name": sname,
                "supplier_gstin": gstin,
                "state": row.get("state") or "",
                "count": 0,
                "taxable": 0.0,
                "gst": 0.0,
                "inv": 0.0,
            }
        g = grouped[gkey]
        g["count"] += 1
        g["taxable"] += float(row.get("taxable_value") or 0.0)
        g["gst"] += float(row.get("igst_amt") or 0.0) + float(row.get("cgst_amt") or 0.0) + float(row.get("sgst_amt") or 0.0)
        g["inv"] += float(row.get("invoice_value") or 0.0)

    sorted_groups = sorted(grouped.items(), key=lambda kv: abs(kv[1]["gst"]), reverse=True)
    for idx, (gkey, g) in enumerate(sorted_groups, start=1):
        fu = f_map.get(gkey) or {}
        vals = [
            idx,
            g["supplier_name"],
            g["supplier_gstin"],
            g["state"],
            g["count"],
            round(g["taxable"], 2),
            round(g["gst"], 2),
            round(g["inv"], 2),
            fu.get("status") or "Pending Follow-up",
            fu.get("remarks") or "",
            fu.get("updated_at") or "",
        ]
        for c_idx, v in enumerate(vals, start=1):
            c = ws_sum.cell(row=idx + 1, column=c_idx, value=v)
            c.border = border
            if c_idx in {6, 7, 8}:
                c.number_format = "#,##0.00"
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif c_idx in {1, 5}:
                c.alignment = Alignment(horizontal="center", vertical="center")

    for c_idx, h in enumerate(sum_headers, start=1):
        ws_sum.column_dimensions[get_column_letter(c_idx)].width = max(14, min(38, len(h) + 8))
    ws_sum.freeze_panes = "A2"

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def load_gst_followups(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _atomic_write_json(path: Path, payload: Any) -> None:
    import os

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def save_gst_followup(
    path: Path,
    supplier_key: str,
    supplier_name: str,
    gstin: str,
    status: str,
    remarks: str,
) -> dict[str, Any]:
    store = load_gst_followups(path)
    now_iso = datetime.now(timezone.utc).isoformat()
    today_ymd = datetime.now().strftime("%Y-%m-%d")
    prev = store.get(supplier_key) if isinstance(store.get(supplier_key), dict) else {}
    history = list(prev.get("history") or [])
    clean_status = status.strip() or "Pending Follow-up"
    clean_remarks = remarks.strip()
    history.insert(
        0,
        {
            "date": today_ymd,
            "status": clean_status,
            "remarks": clean_remarks,
            "updated_at": now_iso,
        },
    )
    store[supplier_key] = {
        "supplier_key": supplier_key,
        "supplier_name": supplier_name.strip(),
        "gstin": gstin.strip().upper(),
        "status": clean_status,
        "remarks": clean_remarks,
        "updated_at": now_iso,
        "updated_date": today_ymd,
        "history": history[:50],
    }
    _atomic_write_json(path, store)
    return store


def save_gst_mismatch_store(path: Path, data: dict[str, Any]) -> None:
    _atomic_write_json(path, data)


def load_gst_mismatch_store(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _gst_hist_index_path(hist_dir: Path) -> Path:
    return hist_dir / "index.json"


def _load_gst_hist_index(hist_dir: Path) -> list[dict[str, Any]]:
    idx_path = _gst_hist_index_path(hist_dir)
    if not idx_path.exists():
        return []
    try:
        raw = json.loads(idx_path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except Exception:
        return []


def save_gst_snapshot(
    hist_dir: Path,
    data: dict[str, Any],
    followups: dict[str, Any] | None = None,
    report_date: str = "",
) -> dict[str, Any]:
    """Archive a GST Mismatch sheet + follow-ups as a dated monthly snapshot."""
    import uuid

    clean_date = (report_date or "").strip()
    if len(clean_date) != 10:
        ts_raw = str(data.get("uploaded_at") or "")
        clean_date = ts_raw[:10] if len(ts_raw) >= 10 else datetime.now().strftime("%Y-%m-%d")
    report_month = clean_date[:7]
    snap_id = f"{clean_date}_{uuid.uuid4().hex[:8]}"
    rows = data.get("rows") or []
    total_tax = round(sum(_to_float(r.get("taxable_value")) for r in rows), 2)
    total_gst = round(
        sum(_to_float(r.get("igst_amt")) + _to_float(r.get("cgst_amt")) + _to_float(r.get("sgst_amt")) for r in rows),
        2,
    )
    total_inv = round(sum(_to_float(r.get("invoice_value")) for r in rows), 2)
    saved_at = datetime.now(timezone.utc).isoformat()
    meta = {
        "snapshot_id": snap_id,
        "report_date": clean_date,
        "report_month": report_month,
        "filename": data.get("filename") or f"GST_Mismatch_{clean_date}.xlsx",
        "record_count": len(rows),
        "total_taxable": total_tax,
        "total_gst": total_gst,
        "total_inv": total_inv,
        "saved_at": saved_at,
    }
    snap_payload = {
        **data,
        "snapshot_meta": meta,
        "followups_snapshot": followups or {},
    }
    hist_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(hist_dir / f"{snap_id}.json", snap_payload)
    items = _load_gst_hist_index(hist_dir)
    items.insert(0, meta)
    items.sort(key=lambda x: (x.get("report_date", ""), x.get("saved_at", "")), reverse=True)
    _atomic_write_json(_gst_hist_index_path(hist_dir), items)
    return meta


def list_gst_snapshots(
    hist_dir: Path,
    current_store_path: Path | None = None,
    followups_path: Path | None = None,
) -> list[dict[str, Any]]:
    items = _load_gst_hist_index(hist_dir)
    if not items and current_store_path and current_store_path.exists():
        cur = load_gst_mismatch_store(current_store_path)
        if cur and cur.get("rows"):
            fus = load_gst_followups(followups_path) if followups_path else {}
            save_gst_snapshot(hist_dir, cur, followups=fus)
            items = _load_gst_hist_index(hist_dir)
    return items


def load_gst_snapshot(hist_dir: Path, snapshot_id: str) -> dict[str, Any] | None:
    safe = Path(snapshot_id).name
    fpath = hist_dir / f"{safe}.json"
    if not fpath.exists():
        return None
    try:
        raw = json.loads(fpath.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except Exception:
        return None


def delete_gst_snapshot(hist_dir: Path, snapshot_id: str) -> bool:
    safe = Path(snapshot_id).name
    items = _load_gst_hist_index(hist_dir)
    new_items = [x for x in items if x.get("snapshot_id") != safe]
    if len(new_items) == len(items):
        return False
    _atomic_write_json(_gst_hist_index_path(hist_dir), new_items)
    fpath = hist_dir / f"{safe}.json"
    if fpath.exists():
        try:
            fpath.unlink()
        except Exception:
            pass
    return True


_GST_STATE_CODES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan",
    "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh",
    "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura",
    "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand",
    "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "26": "Dadra & Nagar Haveli and Daman & Diu", "27": "Maharashtra", "28": "Andhra Pradesh (Old)",
    "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala",
    "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman & Nicobar Islands",
    "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory",
}

_PAN_ENTITY_TYPES = {
    "P": "Individual / Proprietorship",
    "C": "Company (Pvt Ltd / Ltd)",
    "H": "Hindu Undivided Family (HUF)",
    "F": "Partnership Firm / LLP",
    "A": "Association of Persons (AOP)",
    "T": "Trust",
    "B": "Body of Individuals (BOI)",
    "L": "Local Authority",
    "G": "Government",
    "J": "Artificial Juridical Person",
}


def parse_gstin_info(gstin: str) -> dict[str, Any]:
    """Validate 15-character GSTIN format & checksum and extract State, PAN, and Entity Type."""
    g = re.sub(r"[^A-Za-z0-9]", "", str(gstin or "").upper())
    valid_fmt = bool(re.match(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$", g))
    checksum_ok = False
    if valid_fmt:
        chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        total = 0
        for i, ch in enumerate(g[:14]):
            val = chars.index(ch)
            factor = 1 if i % 2 == 0 else 2
            prod = val * factor
            total += (prod // 36) + (prod % 36)
        chk = chars[(36 - (total % 36)) % 36]
        checksum_ok = chk == g[14]

    st_code = g[:2] if len(g) >= 2 else ""
    pan = g[2:12] if len(g) >= 12 else ""
    ent_char = pan[3] if len(pan) >= 4 else ""
    return {
        "gstin": g,
        "valid_format": valid_fmt,
        "checksum_ok": checksum_ok,
        "state_code": st_code,
        "state_name": _GST_STATE_CODES.get(st_code, "Unknown"),
        "pan": pan,
        "entity_type": _PAN_ENTITY_TYPES.get(ent_char, "Other / Unknown"),
        "official_portal_url": "https://services.gst.gov.in/services/searchtp",
    }
