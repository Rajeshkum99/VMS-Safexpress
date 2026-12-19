"""Tally Sundry Creditors & CSV/Excel parsing utilities for VMS."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

VENDOR_NUMBER_PATTERNS = [
    r"vendor\s*(no|num|number|id|code|#)",
    r"supplier\s*(no|num|number|id|code|#)",
    r"ledger\s*(code|id|no|number)",
    r"^(vno|vid|vendor_no|vendor_id|vendor_code|code|alias)$",
    r"^(no\.?|number)$",
]

VENDOR_NAME_PATTERNS = [
    r"vendor[\s_]*name",
    r"supplier[\s_]*name",
    r"ledger[\s_]*name",
    r"party[\s_]*name",
    r"account[\s_]*name",
    r"^(particulars|vendor|supplier|name|vendor_name|supplier_name)$",
]

# Prioritize Closing Balance / BALANCE AMOUNT / Total Amount as on date; never match Opening Balance, Debit, or Credit.
TOTAL_AMOUNT_PATTERNS = [
    r"closing\s*(balance|bal|amt|amount)",
    r"balance\s*(amount|amt)",
    r"total\s*amount\s*(as\s*on\s*date)?",
    r"outstanding\s*(balance|amount|amt)?",
    r"net\s*(balance|amount|payable)",
    r"^(amount|amt|total|balance|closing|total_amount|balance_amount)$",
]

EXCLUDED_AMOUNT_PATTERNS = [
    r"opening",
    r"\bdebit\b",
    r"\bcredit\b",
    r"\bdr\b",
    r"\bcr\b",
]

GRAND_TOTAL_LABELS = {"grand total", "total"}
NON_VENDOR_SUMMARY_LABELS = {
    "subtotal",
    "sub total",
    "sub-total",
    "sundry creditors",
    "current liabilities",
    "sundry debtors",
    "particulars",
    "closing balance",
    "total",
    "grand total",
    "advocate & others",
    "earnest money deposit",
    "gstin cancelled",
    "sundry creditor-msme",
    "sundry creditor (old outstanding)",
    "sundry creditor rental",
    "sundry creditors-disputed",
    "sundry creditors-holds",
    "sundry creditors-retention",
}


@dataclass
class ParsedRecord:
    """Normalized representation of a single extracted vendor row."""

    row_index: int  # 1-based row number in source sheet
    vendor_number: str | None
    vendor_name: str | None
    amount: float | None
    raw_amount: str
    amount_invalid: bool = False
    vendor_type: str | None = None
    invoice_amount: float | None = None
    prepayment_amount: float | None = None
    applied_amount: float | None = None
    invoice_lines: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ParsedSource:
    """Result of parsing a SafeXpress or Assetmax Tally/CSV file."""

    source_name: str
    filename: str
    sheet_name: str | None
    available_sheets: list[str]
    columns: list[str]
    mapping: dict[str, str | None]  # keys: vendor_number, vendor_name, total_amount
    records: list[ParsedRecord] = field(default_factory=list)
    skipped_summary_rows: list[str] = field(default_factory=list)
    reported_grand_total: float | None = None
    header_row_index: int = 0
    validation: dict[str, Any] = field(default_factory=dict)


def _clean_cell(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    if pd.isna(val):
        return ""
    text = str(val).strip()
    if text.lower() in {"nan", "none", "null"}:
        return ""
    return text


def parse_amount(val: Any) -> tuple[float | None, str, bool]:
    """Parse an amount cell into (float_or_none, raw_text, is_invalid).

    Supports Indian/international commas, currency symbols, accounting parentheses,
    and Tally 'Cr' / 'Dr' suffixes (Dr treated as negative, Cr as positive for Sundry Creditors).
    """
    raw = _clean_cell(val)
    if raw == "" or raw in {"-", "—", "–", "N/A", "n/a", "NA"}:
        return None, raw, False

    if isinstance(val, (int, float)) and not isinstance(val, bool) and not pd.isna(val):
        return float(val), raw, False

    text = raw
    negative = False

    # Tally Dr/Cr suffix handling: Cr (Credit) -> negative (-), Dr (Debit) -> positive (+)
    dr_match = re.search(r"\b(dr|debit)\.?$", text, flags=re.IGNORECASE)
    cr_match = re.search(r"\b(cr|credit)\.?$", text, flags=re.IGNORECASE)
    if cr_match:
        negative = True
        text = text[: cr_match.start()].strip()
    elif dr_match:
        text = text[: dr_match.start()].strip()

    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()

    # Strip common currency symbols/codes and thousand separators
    text = re.sub(r"^(USD|EUR|GBP|PKR|INR|RS\.?|CAD|AUD|AED|SAR)\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[₹$€£¥,\s]", "", text)

    if not text:
        return None, raw, True

    try:
        num = float(text)
        if negative:
            num = -abs(num)
        return num, raw, False
    except ValueError:
        return None, raw, True


def _read_raw_dataframe(
    file_bytes: bytes,
    filename: str,
    sheet_name: str | None = None,
) -> tuple[pd.DataFrame, str | None, list[str]]:
    lower = filename.lower()
    if lower.endswith(".csv"):
        text: str | None = None
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = file_bytes.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError(f"Could not decode CSV file '{filename}'.")
        rows = list(csv.reader(io.StringIO(text)))
        if not rows:
            return pd.DataFrame(), None, []
        max_cols = max(len(r) for r in rows)
        padded = [r + [""] * (max_cols - len(r)) for r in rows]
        return pd.DataFrame(padded), None, []

    if lower.endswith((".xlsx", ".xlsm", ".xls")):
        engine = "xlrd" if lower.endswith(".xls") else "openpyxl"
        excel_file = pd.ExcelFile(io.BytesIO(file_bytes), engine=engine)
        sheets = list(excel_file.sheet_names)
        if not sheets:
            raise ValueError(f"Excel file '{filename}' contains no sheets.")
        target_sheet = sheet_name if sheet_name in sheets else sheets[0]
        df = pd.read_excel(
            excel_file,
            sheet_name=target_sheet,
            header=None,
            dtype=object,
            keep_default_na=False,
        )
        return df, target_sheet, sheets

    raise ValueError(
        f"Unsupported file format for '{filename}'. Please upload .xlsx, .xls, or .csv."
    )


def _score_header_row(row_values: list[str]) -> int:
    non_empty = [v for v in row_values if v]
    if len(non_empty) < 2:
        return -1
    score = 0
    for cell in non_empty:
        low = cell.lower()
        for pat in VENDOR_NUMBER_PATTERNS + VENDOR_NAME_PATTERNS + TOTAL_AMOUNT_PATTERNS:
            if re.search(pat, low):
                score += 2
                break
    return score


def _detect_header_row(raw_df: pd.DataFrame) -> int:
    max_scan = min(len(raw_df), 20)
    best_idx = 0
    best_score = -1
    for idx in range(max_scan):
        row_vals = [_clean_cell(v) for v in raw_df.iloc[idx].tolist()]
        score = _score_header_row(row_vals)
        if score > best_score:
            best_score = score
            best_idx = idx
    if best_score > 0:
        return best_idx

    for idx in range(max_scan):
        row_vals = [_clean_cell(v) for v in raw_df.iloc[idx].tolist()]
        if sum(1 for v in row_vals if v) >= 2:
            return idx
    return 0


def _match_column(
    columns: list[str],
    patterns: list[str],
    exclude: set[str],
    forbidden_patterns: list[str] | None = None,
) -> str | None:
    for pat in patterns:
        for col in columns:
            if col in exclude:
                continue
            low = col.strip().lower()
            if forbidden_patterns and any(re.search(fp, low) for fp in forbidden_patterns):
                continue
            if re.search(pat, low):
                return col
    return None


def auto_detect_columns(columns: list[str], require_vendor_number: bool = False) -> dict[str, str | None]:
    """Guess column mappings for vendor_number, vendor_name, and closing total_amount."""
    used: set[str] = set()
    vendor_name = _match_column(columns, VENDOR_NAME_PATTERNS, used)
    if vendor_name:
        used.add(vendor_name)

    vendor_number = _match_column(columns, VENDOR_NUMBER_PATTERNS, used)
    if vendor_number:
        used.add(vendor_number)

    total_amount = _match_column(
        columns,
        TOTAL_AMOUNT_PATTERNS,
        used,
        forbidden_patterns=EXCLUDED_AMOUNT_PATTERNS,
    )
    if total_amount:
        used.add(total_amount)

    remaining = [c for c in columns if c not in used]
    if vendor_name is None and remaining:
        if require_vendor_number and vendor_number is None and len(remaining) >= 2:
            vendor_number = remaining[0]
            vendor_name = remaining[1]
            used.update({vendor_number, vendor_name})
        else:
            vendor_name = remaining[0]
            used.add(vendor_name)
    remaining = [c for c in columns if c not in used]
    if total_amount is None and remaining:
        # Avoid picking Opening Balance / Debit / Credit in positional fallback if alternatives exist
        non_excluded = [
            c
            for c in remaining
            if not any(re.search(fp, c.strip().lower()) for fp in EXCLUDED_AMOUNT_PATTERNS)
        ]
        total_amount = non_excluded[0] if non_excluded else remaining[0]
        used.add(total_amount)

    return {
        "vendor_number": vendor_number,
        "vendor_name": vendor_name,
        "total_amount": total_amount,
    }


def _build_columns_and_data(raw_df: pd.DataFrame) -> tuple[int, list[str], pd.DataFrame]:
    header_idx = _detect_header_row(raw_df)
    raw_headers = [_clean_cell(v) for v in raw_df.iloc[header_idx].tolist()]
    data_start_idx = header_idx + 1

    # If Tally put 'Particulars' 1 or 2 rows above 'Opening / Transactions / Closing' or 'Balance / Debit / Credit'
    if raw_headers and not raw_headers[0]:
        for back in (1, 2):
            if header_idx - back >= 0:
                above_first = _clean_cell(raw_df.iloc[header_idx - back, 0])
                if above_first and "particular" in above_first.lower():
                    raw_headers[0] = above_first
                    break

    # Also if header_idx is the 'Balance / Debit / Credit / Balance' row, merge the 'Opening / Transactions / Closing' row right above it!
    if header_idx > 0 and any(h.lower() in {"balance", "debit", "credit"} for h in raw_headers):
        prev_row = [_clean_cell(v) for v in raw_df.iloc[header_idx - 1].tolist()]
        prev_joined = " ".join(v.lower() for v in prev_row if v)
        if any(k in prev_joined for k in ("opening", "closing", "transactions")):
            merged_prev: list[str] = []
            for c_i in range(len(raw_headers)):
                p_prev = prev_row[c_i] if c_i < len(prev_row) else ""
                p_cur = raw_headers[c_i]
                if c_i == 0:
                    merged_prev.append(p_cur or p_prev)
                elif p_prev and p_cur and p_prev.lower() != p_cur.lower():
                    merged_prev.append(f"{p_prev} {p_cur}")
                else:
                    merged_prev.append(p_cur or p_prev)
            raw_headers = merged_prev

    # Handle Tally 2-row or 3-row headers:
    # e.g., Row 10: Particulars | 1-Apr-26 to 31-Dec-26 | ...
    #       Row 11: ""          | Opening | Transactions | ""     | Closing
    #       Row 12: ""          | Balance | Debit        | Credit | Balance
    if header_idx + 1 < len(raw_df):
        next_row = [_clean_cell(v) for v in raw_df.iloc[header_idx + 1].tolist()]
        next_joined = " ".join(v.lower() for v in next_row if v)
        if any(k in next_joined for k in ("balance", "debit", "credit", "opening", "closing")):
            # If header_idx is the "Particulars" row and next_row is "Opening / Transactions / Closing"
            # and header_idx + 2 is "Balance / Debit / Credit / Balance"
            if header_idx + 2 < len(raw_df):
                third_row = [_clean_cell(v) for v in raw_df.iloc[header_idx + 2].tolist()]
                third_joined = " ".join(v.lower() for v in third_row if v)
                if any(k in third_joined for k in ("balance", "debit", "credit")):
                    combined: list[str] = []
                    for c_i in range(len(raw_headers)):
                        p1 = raw_headers[c_i] if c_i == 0 else ""
                        p2 = next_row[c_i] if c_i < len(next_row) else ""
                        p3 = third_row[c_i] if c_i < len(third_row) else ""
                        parts = [p for p in (p1, p2, p3) if p]
                        combined.append(" ".join(parts))
                    raw_headers = combined
                    data_start_idx = header_idx + 3
            if data_start_idx == header_idx + 1:
                combined = []
                for c_i in range(len(raw_headers)):
                    p1 = raw_headers[c_i]
                    p2 = next_row[c_i] if c_i < len(next_row) else ""
                    if p1 and p2 and p1.lower() != p2.lower():
                        combined.append(f"{p1} {p2}")
                    else:
                        combined.append(p1 or p2)
                raw_headers = combined
                data_start_idx = header_idx + 2

    columns: list[str] = []
    seen: dict[str, int] = {}
    for i, h in enumerate(raw_headers):
        name = h if h else f"Column_{i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        columns.append(name)

    data_df = raw_df.iloc[data_start_idx:].copy()
    data_df.columns = columns
    return header_idx, columns, data_df


def inspect_file(
    file_bytes: bytes,
    filename: str,
    source_name: str,
    sheet_name: str | None = None,
) -> dict[str, Any]:
    """Inspect a file and return available sheets, detected columns, and a short preview."""
    raw_df, active_sheet, sheets = _read_raw_dataframe(file_bytes, filename, sheet_name)
    if raw_df.empty:
        return {
            "filename": filename,
            "sheet_name": active_sheet,
            "available_sheets": sheets,
            "columns": [],
            "mapping": {"vendor_number": None, "vendor_name": None, "total_amount": None},
            "row_count": 0,
            "preview": [],
        }

    _, columns, data_df = _build_columns_and_data(raw_df)
    non_empty_mask = data_df.apply(lambda r: any(_clean_cell(v) != "" for v in r), axis=1)
    data_df = data_df[non_empty_mask]

    mapping = auto_detect_columns(
        columns, require_vendor_number=(source_name.lower() == "safexpress")
    )

    preview_rows = []
    for _, row in data_df.head(5).iterrows():
        preview_rows.append({col: _clean_cell(row[col]) for col in columns})

    return {
        "filename": filename,
        "sheet_name": active_sheet,
        "available_sheets": sheets,
        "columns": columns,
        "mapping": mapping,
        "row_count": int(len(data_df)),
        "preview": preview_rows,
    }


def parse_source_file(
    file_bytes: bytes,
    filename: str,
    source_name: str,
    sheet_name: str | None = None,
    column_mapping: dict[str, str | None] | None = None,
) -> ParsedSource:
    """Parse a SafeXpress or Assetmax file into structured ParsedRecord items."""
    raw_df, active_sheet, sheets = _read_raw_dataframe(file_bytes, filename, sheet_name)
    if raw_df.empty:
        raise ValueError(f"{source_name} file '{filename}' is empty.")

    header_idx, columns, data_df = _build_columns_and_data(raw_df)

    detected = auto_detect_columns(
        columns, require_vendor_number=(source_name.lower() == "safexpress")
    )
    mapping = {
        "vendor_number": (column_mapping or {}).get("vendor_number", detected["vendor_number"]),
        "vendor_name": (column_mapping or {}).get("vendor_name", detected["vendor_name"]),
        "total_amount": (column_mapping or {}).get("total_amount", detected["total_amount"]),
    }

    for k in list(mapping.keys()):
        if mapping[k] == "" or mapping[k] not in columns:
            mapping[k] = None

    if not mapping["vendor_name"]:
        raise ValueError(
            f"Could not identify the Vendor Name column in {source_name} ('{filename}')."
        )
    if not mapping["total_amount"]:
        raise ValueError(
            f"Could not identify the Closing Balance / Total Amount column in {source_name} ('{filename}')."
        )

    records: list[ParsedRecord] = []
    skipped_summary: list[str] = []
    reported_grand_total: float | None = None

    # Optional Oracle columns
    v_type_col = _match_column(columns, [r"vendor[\s_]*type"], set())
    v_site_col = _match_column(columns, [r"vendor[\s_]*site"], set())
    inv_num_col = _match_column(columns, [r"invoice[\s_]*(no|num|number)"], set())
    inv_col = _match_column(columns, [r"invoice[\s_]*amount"], set())
    prep_col = _match_column(columns, [r"prepayment[\s_]*amount"], set())
    app_col = _match_column(columns, [r"applied[\s_]*amount"], set())
    desc_col = _match_column(columns, [r"^description$"], set())

    for offset, (_, row) in enumerate(data_df.iterrows(), start=1):
        excel_row_num = header_idx + 1 + offset
        v_num_raw = _clean_cell(row[mapping["vendor_number"]]) if mapping["vendor_number"] else ""
        v_name_raw = _clean_cell(row[mapping["vendor_name"]])
        amt_val, raw_amt, amt_invalid = parse_amount(row[mapping["total_amount"]])

        if v_num_raw == "" and v_name_raw == "" and raw_amt == "":
            continue

        low_name = re.sub(r"\s+", " ", v_name_raw.lower()).strip()
        if v_num_raw == "" and low_name in NON_VENDOR_SUMMARY_LABELS:
            if low_name in GRAND_TOTAL_LABELS and amt_val is not None:
                reported_grand_total = amt_val
            skipped_summary.append(f"Row {excel_row_num}: '{v_name_raw}' ({raw_amt or '0'})")
            continue

        v_type = _clean_cell(row[v_type_col]) if v_type_col else ""
        v_site = _clean_cell(row[v_site_col]) if v_site_col else ""
        inv_num = _clean_cell(row[inv_num_col]) if inv_num_col else ""
        inv_val = parse_amount(row[inv_col])[0] if inv_col else None
        prep_val = parse_amount(row[prep_col])[0] if prep_col else None
        app_val = parse_amount(row[app_col])[0] if app_col else None
        desc_val = _clean_cell(row[desc_col]) if desc_col else ""

        line_info = {
            "row_index": excel_row_num,
            "vendor_site": v_site,
            "invoice_number": inv_num,
            "invoice_amount": inv_val,
            "prepayment_amount": prep_val,
            "applied_amount": app_val,
            "balance_amount": amt_val,
            "description": desc_val,
        }

        records.append(
            ParsedRecord(
                row_index=excel_row_num,
                vendor_number=v_num_raw if v_num_raw else None,
                vendor_name=v_name_raw if v_name_raw else None,
                amount=amt_val,
                raw_amount=raw_amt,
                amount_invalid=amt_invalid,
                vendor_type=v_type if v_type else None,
                invoice_amount=inv_val,
                prepayment_amount=prep_val,
                applied_amount=app_val,
                invoice_lines=[line_info],
            )
        )

    # For SafeXpress Oracle invoice/prepayment exports:
    # Multiple rows with the SAME (VENDOR NUMBER, normalized VENDOR_NAME) represent
    # multiple invoices/prepayments for the same vendor -> aggregate BALANCE AMOUNT.
    if source_name.lower() == "safexpress" and records:
        grouped: dict[tuple[str, str], ParsedRecord] = {}
        passthrough: list[ParsedRecord] = []
        for r in records:
            if r.vendor_name and r.vendor_number:
                gk = (
                    re.sub(r"\s+", "", r.vendor_number.strip()).casefold(),
                    re.sub(r"\s+", " ", r.vendor_name.strip()).casefold(),
                )
                if gk not in grouped:
                    grouped[gk] = ParsedRecord(
                        row_index=r.row_index,
                        vendor_number=r.vendor_number,
                        vendor_name=r.vendor_name,
                        amount=r.amount,
                        raw_amount=r.raw_amount,
                        amount_invalid=r.amount_invalid,
                        vendor_type=r.vendor_type,
                        invoice_amount=r.invoice_amount,
                        prepayment_amount=r.prepayment_amount,
                        applied_amount=r.applied_amount,
                        invoice_lines=list(r.invoice_lines),
                    )
                else:
                    ex = grouped[gk]
                    if r.amount is not None:
                        ex.amount = round((ex.amount or 0.0) + r.amount, 6)
                    if r.amount_invalid:
                        ex.amount_invalid = True
                    ex.invoice_lines.extend(r.invoice_lines)
            else:
                passthrough.append(r)
        records = list(grouped.values()) + passthrough

    # Build source validation summary
    name_counts: dict[str, int] = {}
    blank_names = 0
    missing_balances = 0
    invalid_numbers = 0
    for r in records:
        if not r.vendor_name:
            blank_names += 1
        else:
            k = re.sub(r"\s+", " ", r.vendor_name.strip()).casefold()
            name_counts[k] = name_counts.get(k, 0) + 1
        if r.amount is None:
            if r.amount_invalid:
                invalid_numbers += 1
            else:
                missing_balances += 1

    duplicate_names = sum(1 for c in name_counts.values() if c > 1)
    has_warnings = any([blank_names, duplicate_names, missing_balances, invalid_numbers])
    validation = {
        "file_type": filename.rsplit(".", 1)[-1].upper() if "." in filename else "UNKNOWN",
        "required_columns_ok": True,
        "record_count": len(records),
        "blank_records": blank_names,
        "duplicate_vendors": duplicate_names,
        "missing_balances": missing_balances,
        "invalid_numerical_values": invalid_numbers,
        "status": "Warnings" if has_warnings else "Valid",
    }

    return ParsedSource(
        source_name=source_name,
        filename=filename,
        sheet_name=active_sheet,
        available_sheets=sheets,
        columns=columns,
        mapping=mapping,
        records=records,
        skipped_summary_rows=skipped_summary,
        reported_grand_total=reported_grand_total,
        header_row_index=header_idx + 1,
        validation=validation,
    )


def parse_vendor_master(file_bytes: bytes, filename: str) -> dict[str, str]:
    """Parse an optional Vendor Master mapping file into {normalized_vendor_name: vendor_number}."""
    raw_df, _, _ = _read_raw_dataframe(file_bytes, filename)
    if raw_df.empty:
        return {}
    _, columns, data_df = _build_columns_and_data(raw_df)
    used: set[str] = set()
    v_name_col = _match_column(columns, VENDOR_NAME_PATTERNS, used)
    if v_name_col:
        used.add(v_name_col)
    v_num_col = _match_column(columns, VENDOR_NUMBER_PATTERNS, used)
    if not v_name_col or not v_num_col:
        raise ValueError(
            f"Vendor Master file '{filename}' must contain Vendor Name and Vendor Number columns."
        )

    mapping: dict[str, str] = {}
    for _, row in data_df.iterrows():
        name = _clean_cell(row[v_name_col])
        num = _clean_cell(row[v_num_col])
        if name and num:
            key = re.sub(r"\s+", " ", name.strip()).casefold()
            mapping.setdefault(key, num)
    return mapping


def parse_sfx_supplier_ledger(
    file_bytes: bytes,
    filename: str,
    fallback_vendor_name: str = "",
) -> dict[str, Any]:
    """Parse an Oracle 'SFX Supplier Ledger Report' (or generic ledger) into clean, unmerged lines."""
    raw_df, _, _ = _read_raw_dataframe(file_bytes, filename)
    if raw_df.empty:
        raise ValueError("Uploaded vendor ledger file is empty.")

    meta: dict[str, str] = {
        "supplier_name": fallback_vendor_name,
        "vendor_number": "",
        "vendor_type": "",
        "from_date": "",
        "to_date": "",
    }
    scan_limit = min(len(raw_df), 15)
    header_idx = -1
    for idx in range(scan_limit):
        row_vals = [_clean_cell(v) for v in raw_df.iloc[idx].tolist()]
        low_joined = " ".join(v.lower() for v in row_vals if v)
        if "accounting date" in low_joined and ("dr val" in low_joined or "balance" in low_joined):
            header_idx = idx
            break
        if row_vals:
            k = row_vals[0].lower()
            v = row_vals[1] if len(row_vals) > 1 else ""
            if "supplier name" in k and v:
                meta["supplier_name"] = v
            elif "vendor number" in k and v:
                meta["vendor_number"] = v
            elif "vendor type" in k and v:
                meta["vendor_type"] = v
            elif "from date" in k:
                meta["from_date"] = v
                if len(row_vals) > 3 and row_vals[3]:
                    meta["to_date"] = row_vals[3]

    if header_idx == -1:
        header_idx, columns, data_df = _build_columns_and_data(raw_df)
    else:
        raw_headers = [_clean_cell(v) for v in raw_df.iloc[header_idx].tolist()]
        columns = [h if h else f"Column_{i + 1}" for i, h in enumerate(raw_headers)]
        data_df = raw_df.iloc[header_idx + 1 :].copy()
        data_df.columns = columns

    acc_date_col = _match_column(columns, [r"accounting\s*date", r"^date$"], set())
    inv_type_col = _match_column(columns, [r"invoice\s*type", r"^type$"], set())
    inv_num_col = _match_column(columns, [r"invoice\s*(num|no|number)", r"voucher"], set())
    inv_date_col = _match_column(columns, [r"invoice\s*date"], set())
    inv_stat_col = _match_column(columns, [r"invoice\s*status", r"^status$"], set())
    action_col = _match_column(columns, [r"^action$"], set())
    desc_col = _match_column(columns, [r"description", r"particulars", r"narration"], set())
    site_col = _match_column(columns, [r"vendor\s*site", r"site"], set())
    chk_col = _match_column(columns, [r"check\s*(number|no)", r"cheque"], set())
    dr_col = _match_column(columns, [r"dr\s*val", r"^debit$", r"invoice\s*amount"], set())
    cr_col = _match_column(columns, [r"cr\s*val", r"^credit$", r"applied\s*amount"], set())
    bal_col = _match_column(columns, [r"^balance$", r"balance\s*amount", r"closing\s*balance"], set())

    lines: list[dict[str, Any]] = []
    total_dr = 0.0
    total_cr = 0.0
    last_balance: float | None = None

    for _, row in data_df.iterrows():
        acc_date = _clean_cell(row[acc_date_col]) if acc_date_col else ""
        inv_type = _clean_cell(row[inv_type_col]) if inv_type_col else ""
        inv_num = _clean_cell(row[inv_num_col]) if inv_num_col else ""
        inv_date = _clean_cell(row[inv_date_col]) if inv_date_col else ""
        inv_stat = _clean_cell(row[inv_stat_col]) if inv_stat_col else ""
        action = _clean_cell(row[action_col]) if action_col else ""
        desc = _clean_cell(row[desc_col]) if desc_col else ""
        site = _clean_cell(row[site_col]) if site_col else ""
        chk = _clean_cell(row[chk_col]) if chk_col else ""
        dr_val = parse_amount(row[dr_col])[0] if dr_col else None
        cr_val = parse_amount(row[cr_col])[0] if cr_col else None
        bal_val = parse_amount(row[bal_col])[0] if bal_col else None

        if not any([acc_date, inv_type, inv_num, desc, site, chk, dr_val is not None, cr_val is not None, bal_val is not None]):
            continue

        # Merge continuation description lines (e.g. merged cells in Oracle PDF/Excel exports)
        if desc and not any([acc_date, inv_type, inv_num, dr_val is not None, cr_val is not None, bal_val is not None]):
            if lines:
                lines[-1]["description"] = (lines[-1]["description"] + " " + desc).strip()
            continue

        if dr_val is not None:
            total_dr += dr_val
        if cr_val is not None:
            total_cr += cr_val
        if bal_val is not None:
            last_balance = bal_val

        lines.append(
            {
                "row_index": len(lines) + 1,
                "vendor_name": meta["supplier_name"] or fallback_vendor_name,
                "vendor_number": meta["vendor_number"],
                "accounting_date": acc_date,
                "invoice_type": inv_type,
                "invoice_number": inv_num,
                "invoice_date": inv_date,
                "invoice_status": inv_stat,
                "action": action,
                "description": desc,
                "vendor_site": site,
                "check_number": chk,
                "dr_val": dr_val,
                "cr_val": cr_val,
                "balance_amount": bal_val,
                "invoice_amount": dr_val,
                "prepayment_amount": None,
                "applied_amount": cr_val,
            }
        )

    if not lines:
        raise ValueError("No ledger rows could be extracted from the uploaded file.")

    closing_balance = round(last_balance if last_balance is not None else (total_dr - total_cr), 2)
    return {
        "meta": meta,
        "lines": lines,
        "total_dr": round(total_dr, 2),
        "total_cr": round(total_cr, 2),
        "closing_balance": closing_balance,
    }


def _fmt_date_cell(val: Any) -> str:
    if val is None:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%d-%b-%y")
    return _clean_cell(val)


def parse_tally_bank_book(
    file_bytes: bytes,
    filename: str,
    fallback_ledger_name: str = "",
) -> dict[str, Any]:
    """Parse Tally Bank Book Excel/CSV exports (e.g. Axisbank.xlsx) and generic bank statements.

    Handles Tally's multi-row header (Company, Address, '<Bank> Book', Date Range,
    and Row 8 headers: Date | [Dr/Cr] | Particulars | ... | Vch Type | Vch No. | Debit | Credit),
    plus Opening Balance, Closing Balance, and Total rows.
    """
    from pathlib import Path as _Path

    ext = _Path(filename or "").suffix.lower()
    rows: list[list[Any]] = []
    if ext in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
        ws = wb.active
        for r in ws.iter_rows(values_only=True):
            rows.append(list(r))
        wb.close()
    else:
        raw_df, _, _ = _read_raw_dataframe(file_bytes, filename)
        rows = raw_df.values.tolist()

    if not rows:
        raise ValueError("Uploaded payment bank file is empty.")

    company_name = ""
    book_title = ""
    period_text = ""
    hdr_idx: int | None = None
    col_map: dict[str, int] = {}

    for i, r in enumerate(rows[:30]):
        cells = [_clean_cell(c) for c in r]
        non_empty = [c for c in cells if c]
        if not non_empty:
            continue
        low_cells = [c.lower() for c in cells]
        has_date = any(c in {"date", "txn date", "value date", "accounting date", "voucher date"} for c in low_cells)
        has_part = any(
            c in {"particulars", "vendor", "vendor name", "party", "narration", "description", "beneficiary", "payee"}
            for c in low_cells
        )
        has_amt = any(c in {"debit", "credit", "dr", "cr", "vch type", "voucher type", "amount"} for c in low_cells)
        if has_date and (has_part or has_amt):
            hdr_idx = i
            for idx_c, lc in enumerate(low_cells):
                if lc in {"date", "txn date", "value date", "accounting date", "voucher date"} and "date" not in col_map:
                    col_map["date"] = idx_c
                elif lc in {"particulars", "vendor", "vendor name", "party", "narration", "description", "beneficiary", "payee"} and "particulars" not in col_map:
                    col_map["particulars"] = idx_c
                elif lc in {"vch type", "voucher type", "vch_type", "txn type", "type", "mode"} and "vch_type" not in col_map:
                    col_map["vch_type"] = idx_c
                elif lc in {"vch no.", "vch no", "voucher no.", "voucher no", "voucher number", "ref no"} and "vch_no" not in col_map:
                    col_map["vch_no"] = idx_c
                elif lc in {"debit", "dr", "receipt", "deposit"} and "debit" not in col_map:
                    col_map["debit"] = idx_c
                elif lc in {"credit", "cr", "payment", "withdrawal"} and "credit" not in col_map:
                    col_map["credit"] = idx_c
                elif lc in {"amount", "net amount", "total"} and "amount" not in col_map:
                    col_map["amount"] = idx_c
                elif lc in {"closing balance", "balance", "closing"} and "balance" not in col_map:
                    col_map["balance"] = idx_c
            break
        joined = " ".join(non_empty)
        if i == 0 and not company_name:
            company_name = non_empty[0]
        elif "book" in joined.lower() and not book_title:
            book_title = re.sub(r"\s+book\s*$", "", non_empty[0], flags=re.IGNORECASE).strip()
        elif re.search(r"\bto\b", joined.lower()) and re.search(r"\d{2}", joined) and not period_text:
            period_text = non_empty[0]

    if hdr_idx is None:
        # Fallback to generic dataframe parser
        raw_df, _, _ = _read_raw_dataframe(file_bytes, filename)
        _, columns, data_df = _build_columns_and_data(raw_df)
        d_col = _match_column(columns, [r"date", r"txn[\s_]*date"], set())
        vt_col = _match_column(columns, [r"vch[\s_]*type", r"voucher[\s_]*type", r"^type$"], set())
        vn_col = _match_column(columns, [r"vch[\s_]*no", r"voucher[\s_]*no"], set())
        p_col = _match_column(columns, [r"particulars", r"vendor", r"party", r"narration", r"description"], set())
        dr_col = _match_column(columns, [r"^debit", r"^dr$", r"receipt", r"deposit"], set())
        cr_col = _match_column(columns, [r"^credit", r"^cr$", r"payment", r"withdrawal"], set())
        b_col = _match_column(columns, [r"closing[\s_]*balance", r"^balance"], set())
        rows_iter = [
            {
                "date": _fmt_date_cell(row[d_col]) if d_col else "",
                "vch_type": _clean_cell(row[vt_col]) if vt_col else "",
                "vch_no": _clean_cell(row[vn_col]) if vn_col else "",
                "particulars": _clean_cell(row[p_col]) if p_col else "",
                "debit": parse_amount(row[dr_col])[0] if dr_col else None,
                "credit": parse_amount(row[cr_col])[0] if cr_col else None,
                "balance": parse_amount(row[b_col])[0] if b_col else None,
            }
            for _, row in data_df.iterrows()
        ]
    else:
        rows_iter = []
        for r in rows[hdr_idx + 1 :]:
            def _get(k: str) -> Any:
                idx_c = col_map.get(k)
                return r[idx_c] if idx_c is not None and idx_c < len(r) else None

            dr_v = parse_amount(_get("debit"))[0] if "debit" in col_map else None
            cr_v = parse_amount(_get("credit"))[0] if "credit" in col_map else None
            if dr_v is None and cr_v is None and "amount" in col_map:
                av = parse_amount(_get("amount"))[0]
                if av is not None:
                    if av >= 0:
                        cr_v = av
                    else:
                        dr_v = abs(av)
            rows_iter.append(
                {
                    "date": _fmt_date_cell(_get("date")),
                    "vch_type": _clean_cell(_get("vch_type")),
                    "vch_no": _clean_cell(_get("vch_no")),
                    "particulars": _clean_cell(_get("particulars")),
                    "debit": dr_v,
                    "credit": cr_v,
                    "balance": parse_amount(_get("balance"))[0] if "balance" in col_map else None,
                }
            )

    vouchers: list[dict[str, Any]] = []
    opening_balance: float | None = None
    closing_balance: float | None = None

    for item in rows_iter:
        dt = item["date"]
        vt = item["vch_type"]
        vn = item["vch_no"]
        part = item["particulars"]
        dr_v = item["debit"]
        cr_v = item["credit"]
        bal_v = item["balance"]

        if not any([dt, vt, vn, part, dr_v is not None, cr_v is not None]):
            continue

        low_part = part.lower().strip()
        if low_part in {"opening balance", "op. balance", "opening"} or "opening balance" in low_part:
            # In Tally Bank Book, Opening Balance Dr is shown in Debit/Credit column
            ob = dr_v if dr_v is not None else cr_v
            if ob is not None:
                opening_balance = round(abs(ob), 2)
            continue
        if low_part in {"closing balance", "cl. balance"} or "closing balance" in low_part:
            cb = cr_v if cr_v is not None else dr_v
            if cb is not None:
                closing_balance = round(abs(cb), 2)
            continue
        if low_part in {"grand total", "total", "carried over", "brought forward"}:
            continue

        if bal_v is not None:
            closing_balance = round(bal_v, 2)
        if not vt:
            vt = "Payment" if (cr_v or 0) > 0 else ("Receipt" if (dr_v or 0) > 0 else "Entry")

        vouchers.append(
            {
                "date": dt,
                "voucher_type": vt,
                "voucher_no": vn,
                "particulars": part or "—",
                "debit": abs(dr_v) if dr_v is not None else None,
                "credit": abs(cr_v) if cr_v is not None else None,
            }
        )

    if not vouchers:
        raise ValueError("No bank transaction rows could be extracted from the uploaded file.")

    total_dr = round(sum(float(v.get("debit") or 0.0) for v in vouchers), 2)
    total_cr = round(sum(float(v.get("credit") or 0.0) for v in vouchers), 2)
    net_flow = round(total_dr - total_cr, 2)
    eff_closing = (
        closing_balance
        if closing_balance is not None
        else (round((opening_balance or 0.0) + total_dr - total_cr, 2) if opening_balance is not None else net_flow)
    )

    return {
        "ledger_name": book_title or fallback_ledger_name or filename,
        "company_name": company_name or f"Uploaded: {filename}",
        "from_date": period_text,
        "to_date": "",
        "opening_balance": opening_balance,
        "vouchers": vouchers,
        "voucher_count": len(vouchers),
        "total_debit": total_dr,
        "total_credit": total_cr,
        "net_flow": net_flow,
        "closing_balance": eff_closing,
    }
