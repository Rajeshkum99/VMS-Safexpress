"""Automated tests for VMS parsing, reconciliation, export, and API endpoints."""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import app
from vms.exporter import export_reconciliation_excel
from vms.parser import parse_source_file
from vms.reconciler import (
    STATUS_AMOUNT_MISMATCH,
    STATUS_MATCHED,
    STATUS_MISSING_IN_ASSETMAX,
    STATUS_MISSING_IN_SAFEXPRESS,
    reconcile_sources,
)


def test_core_reconciliation_categories() -> None:
    sx_csv = (
        "Vendor Number,Vendor Name,Total Amount\n"
        'V001,Alpha Supplies,"$1,200.00"\n'
        "V002,Beta Logistics,500.00\n"
        "V003,Gamma Corp,300.00\n"
    ).encode("utf-8")
    am_csv = (
        "Vendor Name,Total Amount\n"
        "alpha supplies,1200.00\n"
        "Beta Logistics,450.00\n"
        "Delta Services,900.00\n"
    ).encode("utf-8")

    sx = parse_source_file(sx_csv, "sx.csv", "SafeXpress")
    am = parse_source_file(am_csv, "am.csv", "Assetmax")
    res = reconcile_sources(sx, am)

    assert len(res.rows) == 4
    by_name = {
        (r.safexpress_vendor_name or r.assetmax_vendor_name): r for r in res.rows
    }
    assert by_name["Alpha Supplies"].match_status == STATUS_MATCHED
    assert by_name["Alpha Supplies"].difference == 0.0
    assert by_name["Alpha Supplies"].needs_review is False

    assert by_name["Beta Logistics"].match_status == STATUS_AMOUNT_MISMATCH
    assert by_name["Beta Logistics"].difference == 50.0

    assert by_name["Gamma Corp"].match_status == STATUS_MISSING_IN_ASSETMAX
    assert by_name["Delta Services"].match_status == STATUS_MISSING_IN_SAFEXPRESS

    assert res.summary["safexpress_total_amount"] == 2000.0
    assert res.summary["assetmax_total_amount"] == 2550.0
    assert res.summary["net_difference"] == -550.0


def test_vendor_number_match_when_available() -> None:
    sx_csv = (
        "Vendor Number,Vendor Name,Total Amount\n"
        "V-100,Omni Global Enterprises,1000\n"
    ).encode("utf-8")
    am_csv = (
        "Vendor ID,Vendor Name,Total Amount\n"
        "v-100,Omni Holdings,1000\n"
    ).encode("utf-8")

    sx = parse_source_file(sx_csv, "sx.csv", "SafeXpress")
    am = parse_source_file(am_csv, "am.csv", "Assetmax")
    res = reconcile_sources(sx, am)

    assert len(res.rows) == 2  # 88% vendor number match -> Pending Verification (requires approval)
    sx_row = next(r for r in res.rows if r.safexpress_vendor_name == "Omni Global Enterprises")
    assert sx_row.confidence == 88
    assert sx_row.suggested_assetmax_name == "Omni Holdings"


def test_duplicate_vendor_names_flagged_not_merged() -> None:
    sx_csv = (
        "Vendor Number,Vendor Name,Total Amount\n"
        "V1,Apex LLC,400\n"
        "V2,Apex LLC,600\n"
    ).encode("utf-8")
    am_csv = (
        "Vendor Name,Total Amount\n"
        "Apex LLC,1000\n"
    ).encode("utf-8")

    sx = parse_source_file(sx_csv, "sx.csv", "SafeXpress")
    am = parse_source_file(am_csv, "am.csv", "Assetmax")
    res = reconcile_sources(sx, am)

    assert len(res.rows) == 3
    assert all(r.needs_review for r in res.rows)
    assert res.summary["needs_review_count"] == 3


def test_blank_cells_and_uncertain_fuzzy_match() -> None:
    sx_csv = (
        "Vendor Number,Vendor Name,Total Amount\n"
        "V10,Northstar Logistics Group,500\n"
        "V11,Summit Hardware,\n"
        "V12,,(250.00)\n"
    ).encode("utf-8")
    am_csv = (
        "Vendor Name,Total Amount\n"
        "Northstar Logistics,500\n"
        "Summit Hardware,500\n"
    ).encode("utf-8")

    sx = parse_source_file(sx_csv, "sx.csv", "SafeXpress")
    am = parse_source_file(am_csv, "am.csv", "Assetmax")
    res = reconcile_sources(sx, am)

    # Northstar is not silently merged -> flagged as pending/possible match
    ns_sx = next(r for r in res.rows if r.safexpress_vendor_name == "Northstar Logistics Group")
    assert ns_sx.match_status == STATUS_MISSING_IN_ASSETMAX
    assert ns_sx.needs_review is True
    assert ns_sx.suggested_assetmax_name == "Northstar Logistics"

    # Summit Hardware has blank SX amount -> Amount Mismatch + needs_review
    sh = next(r for r in res.rows if r.safexpress_vendor_name == "Summit Hardware")
    assert sh.match_status == STATUS_AMOUNT_MISMATCH
    assert sh.safexpress_amount is None
    assert sh.needs_review is True

    # Blank vendor name row preserved and flagged
    blank_row = next(r for r in res.rows if r.vendor_number == "V12")
    assert blank_row.safexpress_amount == -250.0
    assert blank_row.needs_review is True


def test_excel_export_and_api_endpoints() -> None:
    client = TestClient(app)

    home = client.get("/")
    assert home.status_code == 200

    sample_res = client.get("/api/sample")
    assert sample_res.status_code == 200
    payload = sample_res.json()
    assert len(payload["rows"]) > 0
    assert "assumptions" in payload

    xlsx_bytes = export_reconciliation_excel(payload)
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert "Comparison" in wb.sheetnames
    assert "Reconciliation Summary" in wb.sheetnames
    assert "Unmatched SafeXpress" in wb.sheetnames
    assert "Unmatched Assetmax" in wb.sheetnames

    ws = wb["Comparison"]
    assert ws["A1"].value == "SafeXpress"
    assert ws["F1"].value == "Assetmax"
    assert ws.cell(row=2, column=1).value == "Sr. No."
    assert ws.cell(row=2, column=2).value == "VENDOR NUMBER"
    assert ws.cell(row=2, column=3).value == "VENDOR_NAME"
    assert ws.cell(row=2, column=4).value == "Total Amount as on date"
    assert ws.cell(row=2, column=5).value == "VS"
    assert ws.cell(row=2, column=6).value == "VENDOR_NAME"
    assert ws.cell(row=2, column=7).value == "Total Amount as on date"
    assert ws.freeze_panes == "A3"

    export_res = client.post("/api/export", json=payload)
    assert export_res.status_code == 200
    assert (
        export_res.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


def test_tally_closing_balance_priority_and_grand_total_validation() -> None:
    sx_csv = (
        "SafeXpress Logistics Pvt Ltd\n"
        "Sundry Creditors as on 31-Mar-2026\n"
        "Vendor Number,Particulars,Opening Balance,Debit,Credit,Closing Balance\n"
        "V101,A & B Traders,100.00,50.00,200.00,\"2,50,000.00 Cr\"\n"
        "V102,Zenith Co.,0.00,1000.00,0.00,\"1,000.00 Dr\"\n"
        ",Grand Total,,,,\"2,49,000.00 Cr\"\n"
    ).encode("utf-8")
    am_csv = (
        "Assetmax Infra\n"
        "Particulars,Opening Balance,Closing Balance\n"
        "A and B Traders.,100.00,\"2,50,000.00 Cr\"\n"
        "Grand Total,,\"2,50,000.00 Cr\"\n"
    ).encode("utf-8")

    sx = parse_source_file(sx_csv, "sx_tally.csv", "SafeXpress")
    am = parse_source_file(am_csv, "am_tally.csv", "Assetmax")

    assert sx.mapping["total_amount"] == "Closing Balance"
    assert am.mapping["total_amount"] == "Closing Balance"
    assert sx.reported_grand_total == -249000.0

    res = reconcile_sources(sx, am)
    assert res.summary["safexpress_total_amount"] == -249000.0
    assert res.summary["validation"]["safexpress_grand_total_diff"] == 0.0
    assert res.summary["validation"]["assetmax_grand_total_diff"] == 0.0

    ab = next(r for r in res.rows if r.vendor_number == "V101")
    assert ab.match_status == STATUS_MATCHED
    assert ab.safexpress_vendor_name == "A & B Traders"
    assert ab.assetmax_vendor_name == "A and B Traders."


def test_oracle_book1_vs_tally_vms19_mapping_and_vendor_master() -> None:
    from vms.parser import parse_vendor_master

    book1_csv = (
        "VENDOR NUMBER,VENDOR_NAME,BALANCE AMOUNT\n"
        "VN-901,Omega Engineering,75000.00\n"
    ).encode("utf-8")
    vms19_csv = (
        "Some Other Printed Company Name Pvt Ltd\n"
        "Summarized Sundry Creditors\n"
        "Ledger Name,Closing Balance\n"
        "Omega Engineering,75000.00\n"
        "Solo Tally Vendor,12500.00\n"
    ).encode("utf-8")
    master_csv = (
        "Vendor Name,Vendor Number\n"
        "Solo Tally Vendor,VN-999\n"
    ).encode("utf-8")

    sx = parse_source_file(book1_csv, "Book1.csv", "SafeXpress")
    am = parse_source_file(vms19_csv, "VMS19.csv", "Assetmax")
    vm_map = parse_vendor_master(master_csv, "master.csv")

    assert sx.mapping["total_amount"] == "BALANCE AMOUNT"
    assert am.mapping["vendor_name"] == "Ledger Name"
    assert am.mapping["total_amount"] == "Closing Balance"

    res = reconcile_sources(sx, am, vendor_master_map=vm_map)
    solo = next(r for r in res.rows if r.assetmax_vendor_name == "Solo Tally Vendor")
    assert solo.vendor_number == "VN-999"

    xlsx_bytes = export_reconciliation_excel(res.to_dict())
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb["Comparison"]
    # Final report always uses configured headings SafeXpress and Assetmax
    assert ws["A1"].value == "SafeXpress"
    assert ws["F1"].value == "Assetmax"


def test_ai_confidence_thresholds_and_audit_approval(tmp_path) -> None:
    from vms.audit_store import AuditStore
    from vms.reconciler import REVIEW_AUTO_MATCHED, REVIEW_PENDING_VERIFICATION

    store = AuditStore(path=tmp_path / "audit_store.json")

    sx_csv = (
        "Vendor Number,Vendor Name,Vendor Type,Invoice Amount,Prepayment Amount,Applied Amount,Balance Amount\n"
        "V201,Global Tech Svcs Pvt Ltd,Trade,1000,0,0,1000\n"
        "V202,Horizon Logistics Group,Trade,5000,0,0,5000\n"
    ).encode("utf-8")
    am_csv = (
        "Vendor Name,Closing Balance\n"
        "Global Technologies Services,1000\n"
        "Horizon Logistics,5000\n"
    ).encode("utf-8")

    sx = parse_source_file(sx_csv, "Book1.csv", "SafeXpress")
    am = parse_source_file(am_csv, "VMS19.csv", "Assetmax")

    assert sx.records[0].vendor_type == "Trade"
    assert sx.records[0].invoice_amount == 1000.0

    # First run: Global Tech Svcs Pvt Ltd -> Global Technologies Services (95% auto-matched)
    # Horizon Logistics Group -> Horizon Logistics (80-94% pending verification)
    res1 = reconcile_sources(sx, am, audit_store=store)
    g_row = next(r for r in res1.rows if r.vendor_number == "V201")
    h_row = next(r for r in res1.rows if r.vendor_number == "V202")

    assert g_row.confidence >= 95
    assert g_row.review_state == REVIEW_AUTO_MATCHED
    assert h_row.review_state == REVIEW_PENDING_VERIFICATION
    assert 80 <= h_row.confidence <= 94

    # Approve Horizon match -> persisted in AuditStore and auto-matched on next run
    store.record_decision(
        "APPROVED",
        "Horizon Logistics Group",
        "Horizon Logistics",
        confidence=h_row.confidence,
        note="Confirmed by finance",
    )
    res2 = reconcile_sources(sx, am, audit_store=store)
    h_row2 = next(r for r in res2.rows if r.vendor_number == "V202")
    assert h_row2.match_status == STATUS_MATCHED
    assert h_row2.confidence == 100
    assert h_row2.match_method == "Historical Approved Mapping"


def test_accounting_suffix_detection_and_multi_ledger_preservation() -> None:
    sx_csv = (
        "VENDOR NUMBER,VENDOR_NAME,BALANCE AMOUNT\n"
        "V301,ABC Enterprises Pvt Ltd,10000\n"
        "V302,Raj Trading Company,5000\n"
    ).encode("utf-8")
    am_csv = (
        "VENDOR_NAME,Closing Balance\n"
        "ABC Enterprises EMD,2500\n"
        "ABC Enterprises Retention,1500\n"
        "Raj Trading Retention,1000\n"
    ).encode("utf-8")

    sx = parse_source_file(sx_csv, "Book1.csv", "SafeXpress")
    am = parse_source_file(am_csv, "VMS19.csv", "Assetmax")
    res = reconcile_sources(sx, am)

    # Multiple ledgers must NEVER be merged; all 5 records remain separate
    assert len(res.rows) == 5

    abc_sx = next(r for r in res.rows if r.safexpress_vendor_name == "ABC Enterprises Pvt Ltd")
    assert abc_sx.match_status == STATUS_MISSING_IN_ASSETMAX
    assert abc_sx.confidence == 88
    assert abc_sx.match_method == "Accounting Suffix Detection"
    assert abc_sx.normalized_identity.lower() == "abc enterprises"
    assert any("Possible same vendor" in reason for reason in abc_sx.review_reasons)

    raj_sx = next(r for r in res.rows if r.safexpress_vendor_name == "Raj Trading Company")
    assert raj_sx.match_status == STATUS_MISSING_IN_ASSETMAX
    assert raj_sx.confidence == 88
    assert raj_sx.normalized_identity.lower() == "raj trading"
    assert raj_sx.suggested_assetmax_name == "Raj Trading Retention"

    abc_emd = next(r for r in res.rows if r.assetmax_vendor_name == "ABC Enterprises EMD")
    assert abc_emd.ledger_type == "EMD Ledger"
    assert abc_emd.normalized_identity.lower() == "abc enterprises"

    abc_ret = next(r for r in res.rows if r.assetmax_vendor_name == "ABC Enterprises Retention")
    assert abc_ret.ledger_type == "Retention Ledger"
    assert abc_ret.normalized_identity.lower() == "abc enterprises"


def test_tally_auto_conversion_amwpl_balance() -> None:
    tally_csv = (
        "Assetmax Warehousing Pvt Ltd\n"
        "Sundry Creditors 1-Apr-2025 to 31-Mar-2026\n"
        "Particulars,Opening Balance,Debit,Credit,Closing Balance\n"
        "ABC Enterprises,1000,0,500,\"1,500.00 Cr\"\n"
        "ABC Enterprises EMD,0,0,2500,\"2,500.00 Cr\"\n"
        "ABC Enterprises Retention,0,0,1200,\"1,200.00 Cr\"\n"
        "Tiny NonZero Vendor,0,0,0.004,\"0.004 Cr\"\n"
        "Zero Balance Vendor A,100,100,0,\"0.00\"\n"
        "Zero Balance Vendor B,0,0,0,\"0\"\n"
        "Delta Debit Vendor,0,500,0,\"500.00 Dr\"\n"
        "Grand Total,,,,\"4,700.00 Cr\"\n"
    ).encode("utf-8")

    client = TestClient(app)
    conv_res = client.post(
        "/api/assetmax/convert",
        files={"file": ("tally_raw.csv", tally_csv, "text/csv")},
    )
    assert conv_res.status_code == 200
    body = conv_res.json()
    assert body["record_count"] == 7
    assert body["assetmax_sections"]["non_zero_count"] == 5
    assert body["assetmax_sections"]["zero_count"] == 2

    dl_res = client.get("/api/assetmax/download-converted")
    assert dl_res.status_code == 200

    wb = load_workbook(io.BytesIO(dl_res.content))
    assert wb.sheetnames == ["AMWPL Non-Zero Balance", "AMWPL Zero Balance", "Summary"]

    ws_nz = wb["AMWPL Non-Zero Balance"]
    assert ws_nz["A1"].value == "Serial No"
    assert ws_nz["B1"].value == "VENDOR_NAME"
    assert ws_nz["C1"].value in (None, "")
    assert ws_nz["D1"].value == "AMWPL Balance"
    assert ws_nz["A2"].value == 1
    assert ws_nz["B2"].value == "ABC Enterprises"
    assert ws_nz["D2"].value == -1500.0
    assert ws_nz["B5"].value == "Tiny NonZero Vendor"
    assert ws_nz["D5"].value == -0.004
    assert ws_nz["B6"].value == "Delta Debit Vendor"
    assert ws_nz["D6"].value == 500.0
    assert ws_nz.freeze_panes == "A2"

    ws_z = wb["AMWPL Zero Balance"]
    assert ws_z["A2"].value == 1
    assert ws_z["B2"].value == "Zero Balance Vendor A"
    assert ws_z["D2"].value == 0.0
    assert ws_z["A3"].value == 2
    assert ws_z["B3"].value == "Zero Balance Vendor B"
    assert ws_z["D3"].value == 0.0

    ws_sum = wb["Summary"]
    assert ws_sum["A4"].value == "AMWPL Non-Zero Balance"
    assert ws_sum["B4"].value == 5
    assert ws_sum["A5"].value == "AMWPL Zero Balance"
    assert ws_sum["B5"].value == 2


def test_manual_update_with_audit_trail_and_reconciliation_excel(tmp_path) -> None:
    from vms.audit_store import AuditStore

    store = AuditStore(path=tmp_path / "manual_audit.json")
    sx_csv = (
        "VENDOR NUMBER,VENDOR_NAME,BALANCE AMOUNT\n"
        "V501,Alpha Traders,10000\n"
    ).encode("utf-8")
    am_csv = (
        "VENDOR_NAME,Closing Balance\n"
        "Alpha Traders,9500\n"
    ).encode("utf-8")

    sx = parse_source_file(sx_csv, "Book1.csv", "SafeXpress")
    am = parse_source_file(am_csv, "VMS19.csv", "Assetmax")
    res1 = reconcile_sources(sx, am, audit_store=store)
    row1 = res1.rows[0]
    assert row1.remarks == "Disputed"
    assert row1.difference == 500.0
    assert row1.manually_updated is False

    # Perform manual update (e.g. Invoice Not Booked by SFX -> AMWPL adjusted, Remarks updated)
    event = store.record_manual_update(
        record_key=row1.record_key,
        old_values={
            "vendor_number": row1.vendor_number,
            "vendor_name": row1.safexpress_vendor_name,
            "sfx_balance": row1.safexpress_amount,
            "amwpl_balance": row1.assetmax_amount,
            "difference": row1.difference,
            "remarks": row1.remarks,
            "remarks1": row1.remarks1,
        },
        new_values={
            "vendor_number": "V501",
            "vendor_name": "Alpha Traders",
            "sfx_balance": 10000.0,
            "amwpl_balance": 10000.0,
            "difference": 0.0,
            "remarks": "Invoice Not Booked by SFX",
            "remarks1": "Invoice #442 cleared after cutoff",
        },
        updated_by="A. Sharma",
    )
    assert event["action"] == "MANUAL_UPDATE"
    assert event["updated_by"] == "A. Sharma"
    assert len(event["changes"]) >= 3

    # Original parsed records remain untouched
    assert sx.records[0].amount == 10000.0
    assert am.records[0].amount == 9500.0

    # Re-reconcile applies manual override overlay and updates Excel Reconciliation sheet
    res2 = reconcile_sources(sx, am, audit_store=store)
    row2 = res2.rows[0]
    assert row2.manually_updated is True
    assert row2.remarks == "Invoice Not Booked by SFX"
    assert row2.difference == 0.0

    wb = load_workbook(io.BytesIO(export_reconciliation_excel(res2.to_dict())))
    assert "Reconciliation" in wb.sheetnames
    ws_rec = wb["Reconciliation"]
    assert [ws_rec.cell(row=1, column=i).value for i in range(1, 8)] == [
        "VENDOR NO.",
        "VENDOR_NAME",
        "SFX Balance",
        "AMWPL Balance",
        "Difference",
        "Remarks",
        "Remarks1",
    ]
    assert ws_rec["F2"].value == "Invoice Not Booked by SFX"
    assert "[Manually Updated]" in ws_rec["G2"].value


def test_report_store_by_date_and_month(tmp_path) -> None:
    from vms.report_store import ReportStore

    store = ReportStore(base_dir=tmp_path / "reports")
    sample_payload = {
        "rows": [{"vendor_number": "V1", "safexpress_vendor_name": "Acme", "assetmax_vendor_name": "Acme"}],
        "summary": {
            "total_rows": 1,
            "safexpress_total_amount": 5000.0,
            "assetmax_total_amount": 5000.0,
            "net_difference": 0.0,
        },
    }

    m1 = store.save_report(sample_payload, report_date="2026-11-30", title="Nov Closing")
    m2 = store.save_report(sample_payload, report_date="2026-12-19", title="Dec Mid")

    assert len(store.list_reports()) == 2
    assert len(store.list_reports(month="2026-12")) == 1
    assert store.list_reports(month="2026-12")[0]["title"] == "Dec Mid"
    assert len(store.list_reports(date="2026-11-30")) == 1

    loaded = store.get_report(m1["report_id"])
    assert loaded is not None
    assert loaded["report_meta"]["report_month"] == "2026-11"

    assert store.delete_report(m2["report_id"]) is True
    assert len(store.list_reports()) == 1


def test_sfx_data_invoice_aggregation_and_tally_3row_header() -> None:
    sfx_csv = (
        "VENDOR TYPE,VENDOR_NAME,VENDOR NUMBER,VENDORSITE,INVOICE NUMBER,BALANCE AMOUNT\n"
        'ASSETMAX,LOKESH KUMAR K S,7103,DLI05,PP/1,"200,000.00"\n'
        'ASSETMAX,LOKESH KUMAR K S,7103,DLI05,PP/2,"75,000.00"\n'
        'ASSETMAX,MAINI MATERIALS MOVEMENT PVT LTD,2802,BLR11,PP/3,"11,496.00"\n'
    ).encode("utf-8")

    tally_csv = (
        "Safexpress Pvt. Ltd.\n"
        "Sundry Creditors\n"
        "Particulars,1-Apr-26 to 31-Dec-26,,,\n"
        ",Opening,Transactions,,Closing\n"
        ",Balance,Debit,Credit,Balance\n"
        "Advocate & Others,638000.00 Dr,,,638000.00 Dr\n"
        "LOKESH KUMAR K S,275000.00 Dr,,,275000.00 Dr\n"
        "Maini Materials Movement Pvt Ltd,66600.00 Cr,195253.00,39934.00,88719.00 Dr\n"
        "Grand Total,95426994.47 Dr,1306345354.50,1046947412.50,354824936.47 Dr\n"
    ).encode("utf-8")

    sx = parse_source_file(sfx_csv, "SFX.csv", "SafeXpress")
    am = parse_source_file(tally_csv, "Sundry_Creditors.csv", "Assetmax")

    assert am.mapping["vendor_name"] == "Particulars"
    assert am.mapping["total_amount"] == "Closing Balance"
    assert len(sx.records) == 2  # Aggregated LOKESH KUMAR K S (2 rows -> 1)
    assert len(am.records) == 2  # Advocate & Others + Grand Total excluded

    res = reconcile_sources(sx, am)
    assert len(res.rows) == 2  # Both matched cleanly by vendor name!
    lokesh = next(r for r in res.rows if r.vendor_number == "7103")
    assert lokesh.safexpress_amount == 275000.0
    assert lokesh.assetmax_vendor_name == "LOKESH KUMAR K S"
    assert lokesh.confidence == 100


def test_tally_prime_xml_parser() -> None:
    from vms.tally_connector import parse_tally_creditors_xml

    xml_sample = """<ENVELOPE>
      <BODY>
        <DATA>
          <COLLECTION>
            <LEDGER NAME="ABC Enterprises">
              <CLOSINGBALANCE>-15000.00</CLOSINGBALANCE>
            </LEDGER>
            <LEDGER NAME="ABC Enterprises EMD">
              <CLOSINGBALANCE>25000.00</CLOSINGBALANCE>
            </LEDGER>
            <LEDGER NAME="Zero Vendor">
              <CLOSINGBALANCE></CLOSINGBALANCE>
            </LEDGER>
          </COLLECTION>
        </DATA>
      </BODY>
    </ENVELOPE>"""

    parsed = parse_tally_creditors_xml(xml_sample, "TallyPrime (Test)")
    assert len(parsed.records) == 3
    assert parsed.records[0].vendor_name == "ABC Enterprises"
    assert parsed.records[0].amount == 15000.0  # Tally XML -15000 (Dr) -> +15000
    assert parsed.records[1].vendor_name == "ABC Enterprises EMD"
    assert parsed.records[1].amount == -25000.0  # Tally XML +25000 (Cr) -> -25000
    assert parsed.records[2].amount == 0.0


def test_sfx_supplier_ledger_parse_and_readable_export() -> None:
    from openpyxl import Workbook, load_workbook
    from vms.parser import parse_sfx_supplier_ledger
    from vms.exporter import export_sfx_supplier_ledger_excel
    from fastapi.testclient import TestClient
    from app import app

    wb = Workbook()
    ws = wb.active
    ws["A2"] = "SFX Supplier Ledger Report"
    ws["A4"] = "Supplier Name"
    ws["B4"] = "WORK STATION"
    ws["A5"] = "Vendor Number"
    ws["B5"] = "24242"
    ws["A6"] = "Vendor Type"
    ws["B6"] = "ASSETMAX"
    ws["A7"] = "From Date"
    ws["B7"] = "01-APR-2025"
    ws["A8"] = "To Date"
    ws["B8"] = "31-MAR-2026"

    headers = [
        "Accounting Date",
        "Invoice Type",
        "Invoice Num",
        "Invoice Date",
        "Invoice Status",
        "Action",
        "Description",
        "Vendor Site Code",
        "Check Number",
        "Dr Val",
        "Cr Val",
        "Balance",
    ]
    for c_idx, h in enumerate(headers, start=1):
        ws.cell(row=11, column=c_idx, value=h)

    ws.append(["01-APR-2025", "STANDARD", "INV-101", "01-APR-2025", "Validated", "Invoice", "Office chairs supply", "DELHI", "", 50000.0, 0.0, 50000.0])
    ws.append(["", "", "", "", "", "", "PO #9981 Phase 1", "", "", None, None, None])
    ws.append(["10-APR-2025", "PAYMENT", "PAY-201", "10-APR-2025", "Cleared", "Payment", "NEFT Part Payment", "DELHI", "CHQ-1", 0.0, 20000.0, 30000.0])

    buf = io.BytesIO()
    wb.save(buf)
    xlsx_bytes = buf.getvalue()

    parsed = parse_sfx_supplier_ledger(xlsx_bytes, "WORK_STATION.xlsx")
    assert parsed["meta"]["supplier_name"] == "WORK STATION"
    assert parsed["meta"]["vendor_number"] == "24242"
    assert parsed["meta"]["vendor_type"] == "ASSETMAX"
    assert len(parsed["lines"]) == 2
    assert "Office chairs supply" in parsed["lines"][0]["description"]
    assert "PO #9981 Phase 1" in parsed["lines"][0]["description"]
    assert parsed["total_dr"] == 50000.0
    assert parsed["total_cr"] == 20000.0
    assert parsed["closing_balance"] == 30000.0  # Running balance, NOT summed (80,000)

    readable_bytes = export_sfx_supplier_ledger_excel(parsed)
    r_wb = load_workbook(io.BytesIO(readable_bytes))
    assert "SFX Supplier Ledger" in r_wb.sheetnames

    client = TestClient(app)
    up_res = client.post(
        "/api/vendor-ledger/upload",
        data={"vendor_name": "WORK STATION"},
        files={"file": ("WORK_STATION.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert up_res.status_code == 200
    up_body = up_res.json()
    assert up_body["safexpress_total"] == 30000.0
    assert len(up_body["safexpress_lines"]) == 2

    dl_res = client.get("/api/vendor-ledger/download?vendor_name=WORK%20STATION")
    assert dl_res.status_code == 200
    dl_wb = load_workbook(io.BytesIO(dl_res.content))
    assert "SFX Supplier Ledger" in dl_wb.sheetnames


def test_payment_master_tally_bank_and_excel(monkeypatch) -> None:
    import httpx
    from openpyxl import load_workbook
    from fastapi.testclient import TestClient
    from app import app

    class _MockResp:
        def __init__(self, text: str) -> None:
            self.status_code = 200
            self.content = text.encode("utf-8")

        def raise_for_status(self) -> None:
            return None

    def _fake_post(url, content=b"", headers=None, timeout=10.0):
        req_str = content.decode("utf-8", errors="ignore")
        if "Ledger Vouchers" in req_str:
            return _MockResp(
                """<ENVELOPE>
                  <DSPVCHDATE>1-Apr-25</DSPVCHDATE><DSPVCHTYPE>Payment</DSPVCHTYPE><DSPVCHLEDACCOUNT>WORK STATION</DSPVCHLEDACCOUNT><DSPVCHDRAMT></DSPVCHDRAMT><DSPVCHCRAMT>50000.00</DSPVCHCRAMT>
                  <DSPVCHDATE>5-Apr-25</DSPVCHDATE><DSPVCHTYPE>Receipt</DSPVCHTYPE><DSPVCHLEDACCOUNT>SafeXpress HQ</DSPVCHLEDACCOUNT><DSPVCHDRAMT>200000.00</DSPVCHDRAMT><DSPVCHCRAMT></DSPVCHCRAMT>
                </ENVELOPE>"""
            )
        return _MockResp(
            """<ENVELOPE><BODY><DATA><COLLECTION>
              <LEDGER NAME="Axis Bank Ltd ( Corporate Office )"><CLOSINGBALANCE>-150000.00</CLOSINGBALANCE></LEDGER>
            </COLLECTION></DATA></BODY></ENVELOPE>"""
        )

    monkeypatch.setattr(httpx, "post", _fake_post)

    client = TestClient(app)
    res = client.get("/api/payment-master/tally-bank?ledger_name=Axis%20Bank%20Ltd%20(%20Corporate%20Office%20)")
    assert res.status_code == 200
    body = res.json()
    assert body["ledger_name"] == "Axis Bank Ltd ( Corporate Office )"
    assert body["voucher_count"] == 2
    assert body["total_debit"] == 200000.0
    assert body["total_credit"] == 50000.0
    assert body["closing_balance"] == 150000.0

    dl = client.get("/api/payment-master/download")
    assert dl.status_code == 200
    wb = load_workbook(io.BytesIO(dl.content))
    assert "Payment Master" in wb.sheetnames


def test_tally_bank_book_excel_upload() -> None:
    from openpyxl import Workbook
    from fastapi.testclient import TestClient
    from app import app

    wb = Workbook()
    ws = wb.active
    ws["A1"] = "Safexpress Pvt. Ltd."
    ws["A2"] = "Safexpress House, RZ-279"
    ws["A5"] = "Axis Bank Ltd ( Corporate Office ) Book"
    ws["A7"] = "1-Apr-26 to 30-Nov-26"
    # Row 8: Date | (Dr/Cr) | Particulars | ... | Vch Type | Vch No. | Debit | Credit
    ws.cell(row=8, column=1, value="Date")
    ws.cell(row=8, column=3, value="Particulars")
    ws.cell(row=8, column=7, value="Vch Type")
    ws.cell(row=8, column=8, value="Vch No.")
    ws.cell(row=8, column=9, value="Debit")
    ws.cell(row=8, column=10, value="Credit")

    ws.cell(row=9, column=1, value="01-Apr-26")
    ws.cell(row=9, column=2, value="Dr")
    ws.cell(row=9, column=3, value="Opening Balance")
    ws.cell(row=9, column=10, value=5541560202.58)

    ws.cell(row=10, column=1, value="01-Apr-26")
    ws.cell(row=10, column=2, value="Dr")
    ws.cell(row=10, column=3, value="M.H ENTERPRISES")
    ws.cell(row=10, column=7, value="Payment")
    ws.cell(row=10, column=8, value="Orissa Behrampur")
    ws.cell(row=10, column=10, value=198000.00)

    ws.cell(row=11, column=1, value="03-Apr-26")
    ws.cell(row=11, column=2, value="Cr")
    ws.cell(row=11, column=3, value="Rocky Kumar")
    ws.cell(row=11, column=7, value="Receipt")
    ws.cell(row=11, column=8, value="Guwahati")
    ws.cell(row=11, column=9, value=1600.00)

    buf = io.BytesIO()
    wb.save(buf)

    client = TestClient(app)
    res = client.post(
        "/api/payment-master/upload",
        data={"ledger_name": "Axis Bank Ltd ( Corporate Office )"},
        files={"file": ("Axisbank.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ledger_name"] == "Axis Bank Ltd ( Corporate Office )"
    assert body["opening_balance"] == 5541560202.58
    assert body["voucher_count"] == 2
    assert body["total_debit"] == 1600.0
    assert body["total_credit"] == 198000.0
    assert body["vouchers"][0]["voucher_no"] == "Orissa Behrampur"
    assert body["vouchers"][1]["voucher_no"] == "Guwahati"


def test_auth_login_session_and_change_password(tmp_path) -> None:
    from fastapi.testclient import TestClient
    import app as app_mod
    from vms.auth_store import AuthStore

    orig_auth = app_mod.auth_store
    app_mod.auth_store = AuthStore(path=tmp_path / "users.json")
    try:
        client = TestClient(app_mod.app)
        assert client.get("/api/auth/me").json()["authenticated"] is False

        bad = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
        assert bad.status_code == 401

        ok = client.post("/api/auth/login", json={"username": "admin", "password": "vms@2026"})
        assert ok.status_code == 200
        assert ok.json()["authenticated"] is True
        assert client.get("/api/auth/me").json()["authenticated"] is True

        cpw = client.post("/api/auth/change-password", json={"old_password": "vms@2026", "new_password": "newpass99"})
        assert cpw.status_code == 200

        out = client.post("/api/auth/logout")
        assert out.status_code == 200
        assert client.get("/api/auth/me").json()["authenticated"] is False

        ok2 = client.post("/api/auth/login", json={"username": "admin", "password": "newpass99"})
        assert ok2.status_code == 200
    finally:
        app_mod.auth_store = orig_auth


def test_vendor_statements_multi_format_and_list(tmp_path) -> None:
    from fastapi.testclient import TestClient
    import app as app_mod

    from vms.audit_store import AuditStore

    orig_st = app_mod.STATEMENTS_DIR
    orig_audit = app_mod.audit_store
    app_mod.STATEMENTS_DIR = tmp_path / "statements"
    app_mod.STATEMENTS_DIR.mkdir(parents=True, exist_ok=True)
    app_mod.audit_store = AuditStore(path=tmp_path / "st_audit.json")
    try:
        client = TestClient(app_mod.app)
        csv_bytes = (
            "Date,Voucher Type,Particulars,Debit,Credit\n"
            "10-Apr-25,Payment,Invoice 101,0,12000\n"
        ).encode("utf-8")
        res1 = client.post(
            "/api/vendor-statements/upload",
            data={"vendor_name": "Statement Test Vendor"},
            files={"file": ("stmt.csv", csv_bytes, "text/csv")},
        )
        assert res1.status_code == 200
        st1 = res1.json()["statement"]
        assert st1["vendor_name"] == "Statement Test Vendor"
        assert st1["line_count"] == 1
        assert st1["total_credit"] if "total_credit" in st1 else st1["total_cr"] == 12000.0

        # Also upload PDF attachment format
        res2 = client.post(
            "/api/vendor-statements/upload",
            data={"vendor_name": "PDF Statement Vendor"},
            files={"file": ("vendor_stmt.pdf", b"%PDF-1.4 sample", "application/pdf")},
        )
        assert res2.status_code == 200
        lst = client.get("/api/vendor-statements").json()["statements"]
        names = {s["vendor_name"] for s in lst}
        assert "Statement Test Vendor" in names
        assert "PDF Statement Vendor" in names
    finally:
        app_mod.STATEMENTS_DIR = orig_st
        app_mod.audit_store = orig_audit


def test_fetch_tally_narrations_into_remarks1(monkeypatch, tmp_path) -> None:
    import httpx
    from fastapi.testclient import TestClient
    import app as app_mod
    from vms.audit_store import AuditStore

    orig_audit = app_mod.audit_store
    app_mod.audit_store = AuditStore(path=tmp_path / "narr_audit.json")
    try:
        class _MockResp:
            def __init__(self, text: str) -> None:
                self.status_code = 200
                self.content = text.encode("utf-8")

            def raise_for_status(self) -> None:
                return None

        def _fake_post(url, content=b"", headers=None, timeout=10.0):
            req_str = content.decode("utf-8", errors="ignore")
            if "VMS_LedNarr" in req_str:
                return _MockResp(
                    """<ENVELOPE><BODY><DATA><COLLECTION>
                      <LEDGER NAME="Alpha Logistics"><NARRATION>Retainer advance for Pune hub</NARRATION></LEDGER>
                    </COLLECTION></DATA></BODY></ENVELOPE>"""
                )
            if "VMS_VchNarr" in req_str:
                return _MockResp(
                    """<ENVELOPE><BODY><DATA><COLLECTION>
                      <VOUCHER><DATE>20260410</DATE><NARRATION>NEFT cleared Ref 8821</NARRATION>
                        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Alpha Logistics</LEDGERNAME></ALLLEDGERENTRIES.LIST>
                      </VOUCHER>
                    </COLLECTION></DATA></BODY></ENVELOPE>"""
                )
            return _MockResp("<ENVELOPE><BODY><DATA><COLLECTION></COLLECTION></DATA></BODY></ENVELOPE>")

        monkeypatch.setattr(httpx, "post", _fake_post)

        client = TestClient(app_mod.app)
        sx_csv = "VENDOR NUMBER,VENDOR_NAME,BALANCE AMOUNT\nV10,Alpha Logistics,50000\n".encode("utf-8")
        am_csv = "VENDOR_NAME,Closing Balance\nAlpha Logistics,50000\n".encode("utf-8")
        r_rec = client.post(
            "/api/reconcile",
            files={
                "safexpress_file": ("sx.csv", sx_csv, "text/csv"),
                "assetmax_file": ("am.csv", am_csv, "text/csv"),
            },
        )
        assert r_rec.status_code == 200

        r_narr = client.post("/api/reconciliation/fetch-tally-narrations", json={"tally_url": "http://127.0.0.1:9000"})
        assert r_narr.status_code == 200
        body = r_narr.json()
        assert body["narrations_updated"] == 1
        assert body["rows"][0]["remarks1"] == "NEFT cleared Ref 8821"
    finally:
        app_mod.audit_store = orig_audit


def test_cashflow_report_and_excel(monkeypatch, tmp_path) -> None:
    import httpx
    from openpyxl import load_workbook
    from fastapi.testclient import TestClient
    import app as app_mod
    from app import app

    monkeypatch.setattr(app_mod, "SAVED_CF_FILE", tmp_path / "saved_cf.json")
    monkeypatch.setattr(app_mod, "CASHFLOW_HIST_DIR", tmp_path / "cf_hist")

    class _MockResp:
        def __init__(self, text: str) -> None:
            self.status_code = 200
            self.content = text.encode("utf-8")

        def raise_for_status(self) -> None:
            return None

    def _fake_post(url, content=b"", headers=None, timeout=10.0):
        req_str = content.decode("utf-8", errors="ignore")
        if "VMS_Ledger_States" in req_str:
            return _MockResp(
                """<ENVELOPE><BODY><DATA><COLLECTION>
                  <LEDGER NAME="Alpha Logistics"><LEDSTATENAME>Maharashtra</LEDSTATENAME></LEDGER>
                  <LEDGER NAME="Beta Infra"><LEDSTATENAME>Delhi</LEDSTATENAME></LEDGER>
                </COLLECTION></DATA></BODY></ENVELOPE>"""
            )
        if "Axis Bank Ltd" in req_str and "Ledger Vouchers" in req_str:
            return _MockResp(
                """<ENVELOPE>
                  <DSPVCHDATE>10-Apr-25</DSPVCHDATE><DSPVCHTYPE>Payment</DSPVCHTYPE><DSPVCHLEDACCOUNT>Alpha Logistics</DSPVCHLEDACCOUNT><DSPVCHDRAMT></DSPVCHDRAMT><DSPVCHCRAMT>100000.00</DSPVCHCRAMT>
                </ENVELOPE>"""
            )
        if "TDS on Contractor" in req_str and "Ledger Vouchers" in req_str:
            return _MockResp(
                """<ENVELOPE>
                  <DSPVCHDATE>10-Apr-25</DSPVCHDATE><DSPVCHTYPE>Journal</DSPVCHTYPE><DSPVCHLEDACCOUNT>Alpha Logistics</DSPVCHLEDACCOUNT><DSPVCHDRAMT></DSPVCHDRAMT><DSPVCHCRAMT>2000.00</DSPVCHCRAMT>
                </ENVELOPE>"""
            )
        if "TDS U/s 194Q@0.10%" in req_str and "Ledger Vouchers" in req_str:
            return _MockResp(
                """<ENVELOPE>
                  <DSPVCHDATE>15-May-25</DSPVCHDATE><DSPVCHTYPE>Journal</DSPVCHTYPE><DSPVCHLEDACCOUNT>Beta Infra</DSPVCHLEDACCOUNT><DSPVCHDRAMT></DSPVCHDRAMT><DSPVCHCRAMT>500.00</DSPVCHCRAMT>
                </ENVELOPE>"""
            )
        return _MockResp("<ENVELOPE><BODY><DATA><COLLECTION></COLLECTION></DATA></BODY></ENVELOPE>")

    monkeypatch.setattr(httpx, "post", _fake_post)

    client = TestClient(app)
    res = client.get("/api/cashflow/fetch")
    assert res.status_code == 200
    body = res.json()
    assert body["voucher_count"] == 3
    assert body["total_credit"] == 102500.0
    assert body["vouchers"][0]["state"] == "Maharashtra"
    assert body["vouchers"][2]["state"] == "Delhi"

    dl = client.get("/api/cashflow/download")
    assert dl.status_code == 200
    wb = load_workbook(io.BytesIO(dl.content))
    assert wb.sheetnames == ["Dashboard", "Transactions", "Monthwise", "Vendorwise", "Statewise", "Vendorwise + Monthly", "Statewise + Monthly", "Apr-2025", "May-2025"]


def test_payment_master_upload_excel() -> None:
    from openpyxl import load_workbook
    from fastapi.testclient import TestClient
    from app import app

    csv_bytes = (
        "Date,Voucher Type,Particulars,Debit,Credit,Closing Balance\n"
        "10-Apr-25,Payment,Alpha Traders,0,25000,175000\n"
        "12-Apr-25,Receipt,SafeXpress HQ,50000,0,225000\n"
    ).encode("utf-8")

    client = TestClient(app)
    res = client.post(
        "/api/payment-master/upload",
        data={"ledger_name": "Axis Bank Ltd ( Corporate Office )"},
        files={"file": ("axis_bank.csv", csv_bytes, "text/csv")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["voucher_count"] == 2
    assert body["total_debit"] == 50000.0
    assert body["total_credit"] == 25000.0
    assert body["closing_balance"] == 225000.0

    dl = client.get("/api/payment-master/download")
    assert dl.status_code == 200
    wb = load_workbook(io.BytesIO(dl.content))
    assert "Payment Master" in wb.sheetnames


def test_tally_bank_book_excel_upload() -> None:
    from openpyxl import Workbook
    from fastapi.testclient import TestClient
    from app import app

    wb = Workbook()
    ws = wb.active
    ws["A1"] = "Safexpress Pvt. Ltd."
    ws["A2"] = "Safexpress House, RZ-279"
    ws["A5"] = "Axis Bank Ltd ( Corporate Office ) Book"
    ws["A7"] = "1-Apr-26 to 30-Nov-26"
    # Row 8: Date | (Dr/Cr) | Particulars | ... | Vch Type | Vch No. | Debit | Credit
    ws.cell(row=8, column=1, value="Date")
    ws.cell(row=8, column=3, value="Particulars")
    ws.cell(row=8, column=7, value="Vch Type")
    ws.cell(row=8, column=8, value="Vch No.")
    ws.cell(row=8, column=9, value="Debit")
    ws.cell(row=8, column=10, value="Credit")

    ws.cell(row=9, column=1, value="01-Apr-26")
    ws.cell(row=9, column=2, value="Dr")
    ws.cell(row=9, column=3, value="Opening Balance")
    ws.cell(row=9, column=10, value=5541560202.58)

    ws.cell(row=10, column=1, value="01-Apr-26")
    ws.cell(row=10, column=2, value="Dr")
    ws.cell(row=10, column=3, value="M.H ENTERPRISES")
    ws.cell(row=10, column=7, value="Payment")
    ws.cell(row=10, column=8, value="Orissa Behrampur")
    ws.cell(row=10, column=10, value=198000.00)

    ws.cell(row=11, column=1, value="03-Apr-26")
    ws.cell(row=11, column=2, value="Cr")
    ws.cell(row=11, column=3, value="Rocky Kumar")
    ws.cell(row=11, column=7, value="Receipt")
    ws.cell(row=11, column=8, value="Guwahati")
    ws.cell(row=11, column=9, value=1600.00)

    buf = io.BytesIO()
    wb.save(buf)

    client = TestClient(app)
    res = client.post(
        "/api/payment-master/upload",
        data={"ledger_name": "Axis Bank Ltd ( Corporate Office )"},
        files={"file": ("Axisbank.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ledger_name"] == "Axis Bank Ltd ( Corporate Office )"
    assert body["opening_balance"] == 5541560202.58
    assert body["voucher_count"] == 2
    assert body["total_debit"] == 1600.0
    assert body["total_credit"] == 198000.0
    assert body["vouchers"][0]["voucher_no"] == "Orissa Behrampur"
    assert body["vouchers"][1]["voucher_no"] == "Guwahati"


def test_auth_login_session_and_change_password(tmp_path) -> None:
    from fastapi.testclient import TestClient
    import app as app_mod
    from vms.auth_store import AuthStore

    orig_auth = app_mod.auth_store
    app_mod.auth_store = AuthStore(path=tmp_path / "users.json")
    try:
        client = TestClient(app_mod.app)
        assert client.get("/api/auth/me").json()["authenticated"] is False

        bad = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
        assert bad.status_code == 401

        ok = client.post("/api/auth/login", json={"username": "admin", "password": "vms@2026"})
        assert ok.status_code == 200
        assert ok.json()["authenticated"] is True
        assert client.get("/api/auth/me").json()["authenticated"] is True

        cpw = client.post("/api/auth/change-password", json={"old_password": "vms@2026", "new_password": "newpass99"})
        assert cpw.status_code == 200

        out = client.post("/api/auth/logout")
        assert out.status_code == 200
        assert client.get("/api/auth/me").json()["authenticated"] is False

        ok2 = client.post("/api/auth/login", json={"username": "admin", "password": "newpass99"})
        assert ok2.status_code == 200
    finally:
        app_mod.auth_store = orig_auth


def test_vendor_statements_multi_format_and_list(tmp_path) -> None:
    from fastapi.testclient import TestClient
    import app as app_mod

    from vms.audit_store import AuditStore

    orig_st = app_mod.STATEMENTS_DIR
    orig_audit = app_mod.audit_store
    app_mod.STATEMENTS_DIR = tmp_path / "statements"
    app_mod.STATEMENTS_DIR.mkdir(parents=True, exist_ok=True)
    app_mod.audit_store = AuditStore(path=tmp_path / "st_audit.json")
    try:
        client = TestClient(app_mod.app)
        csv_bytes = (
            "Date,Voucher Type,Particulars,Debit,Credit\n"
            "10-Apr-25,Payment,Invoice 101,0,12000\n"
        ).encode("utf-8")
        res1 = client.post(
            "/api/vendor-statements/upload",
            data={"vendor_name": "Statement Test Vendor"},
            files={"file": ("stmt.csv", csv_bytes, "text/csv")},
        )
        assert res1.status_code == 200
        st1 = res1.json()["statement"]
        assert st1["vendor_name"] == "Statement Test Vendor"
        assert st1["line_count"] == 1
        assert st1["total_credit"] if "total_credit" in st1 else st1["total_cr"] == 12000.0

        # Also upload PDF attachment format
        res2 = client.post(
            "/api/vendor-statements/upload",
            data={"vendor_name": "PDF Statement Vendor"},
            files={"file": ("vendor_stmt.pdf", b"%PDF-1.4 sample", "application/pdf")},
        )
        assert res2.status_code == 200
        lst = client.get("/api/vendor-statements").json()["statements"]
        names = {s["vendor_name"] for s in lst}
        assert "Statement Test Vendor" in names
        assert "PDF Statement Vendor" in names
    finally:
        app_mod.STATEMENTS_DIR = orig_st
        app_mod.audit_store = orig_audit


def test_fetch_tally_narrations_into_remarks1(monkeypatch, tmp_path) -> None:
    import httpx
    from fastapi.testclient import TestClient
    import app as app_mod
    from vms.audit_store import AuditStore

    orig_audit = app_mod.audit_store
    app_mod.audit_store = AuditStore(path=tmp_path / "narr_audit.json")
    try:
        class _MockResp:
            def __init__(self, text: str) -> None:
                self.status_code = 200
                self.content = text.encode("utf-8")

            def raise_for_status(self) -> None:
                return None

        def _fake_post(url, content=b"", headers=None, timeout=10.0):
            req_str = content.decode("utf-8", errors="ignore")
            if "VMS_LedNarr" in req_str:
                return _MockResp(
                    """<ENVELOPE><BODY><DATA><COLLECTION>
                      <LEDGER NAME="Alpha Logistics"><NARRATION>Retainer advance for Pune hub</NARRATION></LEDGER>
                    </COLLECTION></DATA></BODY></ENVELOPE>"""
                )
            if "VMS_VchNarr" in req_str:
                return _MockResp(
                    """<ENVELOPE><BODY><DATA><COLLECTION>
                      <VOUCHER><DATE>20260410</DATE><NARRATION>NEFT cleared Ref 8821</NARRATION>
                        <ALLLEDGERENTRIES.LIST><LEDGERNAME>Alpha Logistics</LEDGERNAME></ALLLEDGERENTRIES.LIST>
                      </VOUCHER>
                    </COLLECTION></DATA></BODY></ENVELOPE>"""
                )
            return _MockResp("<ENVELOPE><BODY><DATA><COLLECTION></COLLECTION></DATA></BODY></ENVELOPE>")

        monkeypatch.setattr(httpx, "post", _fake_post)

        client = TestClient(app_mod.app)
        sx_csv = "VENDOR NUMBER,VENDOR_NAME,BALANCE AMOUNT\nV10,Alpha Logistics,50000\n".encode("utf-8")
        am_csv = "VENDOR_NAME,Closing Balance\nAlpha Logistics,50000\n".encode("utf-8")
        r_rec = client.post(
            "/api/reconcile",
            files={
                "safexpress_file": ("sx.csv", sx_csv, "text/csv"),
                "assetmax_file": ("am.csv", am_csv, "text/csv"),
            },
        )
        assert r_rec.status_code == 200

        r_narr = client.post("/api/reconciliation/fetch-tally-narrations", json={"tally_url": "http://127.0.0.1:9000"})
        assert r_narr.status_code == 200
        body = r_narr.json()
        assert body["narrations_updated"] == 1
        assert body["rows"][0]["remarks1"] == "NEFT cleared Ref 8821"
    finally:
        app_mod.audit_store = orig_audit
