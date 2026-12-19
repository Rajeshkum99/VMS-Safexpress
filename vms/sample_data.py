"""Sample SafeXpress and Assetmax dataset generator for VMS."""

from __future__ import annotations

import io

from openpyxl import Workbook


def generate_sample_safexpress_xlsx() -> bytes:
    """Create a realistic sample SafeXpress Excel file."""
    wb = Workbook()
    ws = wb.active
    ws.title = "SafeXpress"
    ws.append(["Vendor Number", "Vendor Name", "Total Amount"])
    rows = [
        ["V-1001", "Acme Industrial Supplies", 14500.00],
        ["V-1002", "BlueWave Freight Ltd", 8250.50],
        ["V-1003", "Crestline Packaging Co.", 3100.00],
        ["V-1004", "Delta Office Solutions", 1980.00],
        ["V-1005", "Evergreen Tech Services", 12400.00],
        ["V-1006", "Apex Logistics", 4500.00],
        ["V-1007", "Apex Logistics", 2200.00],  # Duplicate vendor name
        ["V-1008", "Northstar Logistics Inc.", 6750.00],  # Near match to Assetmax
        ["V-1009", "Summit Hardware", None],  # Blank amount cell
    ]
    for r in rows:
        ws.append(r)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_sample_assetmax_xlsx() -> bytes:
    """Create a realistic sample Assetmax Excel file."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Assetmax"
    ws.append(["Vendor Name", "Total Amount"])
    rows = [
        ["Acme Industrial Supplies", 14500.00],  # Matched
        ["BlueWave Freight Ltd", 7950.50],  # Amount Mismatch
        ["Crestline Packaging Co.", 3100.00],  # Matched
        ["Evergreen Tech Services", 12900.00],  # Amount Mismatch
        ["Apex Logistics", 6700.00],  # Ambiguous duplicate
        ["Northstar Logistics", 6750.00],  # Near match (missing legal suffix)
        ["Horizon Catering Group", 2890.00],  # Missing in SafeXpress
        ["Summit Hardware", 950.00],  # Paired with blank SafeXpress amount
    ]
    for r in rows:
        ws.append(r)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
