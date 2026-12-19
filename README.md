# VENDOR MANAGEMENT SYSTEM (VMS) — AI-Powered Vendor Intelligence

Interactive web-based **Vendor Management System (VMS)** and **Sundry Creditors Reconciliation** platform comparing **SafeXpress (Oracle)** and **Assetmax (Tally / TallyPrime)** vendor ledgers, payments, and cashflows.

## Features
- **Vendor Dashboard & KPIs**: Real-time totals, match breakdowns, exception alerts, and reconciliation activity.
- **SafeXpress vs Assetmax Reconciliation**:
  - AI-powered vendor name matching (exact, normalized, fuzzy, token, accounting-suffix aware for EMD/Retention/Security Deposit/TDS, and vendor-number matching).
  - Auto-conversion & classification for Tally (`AMWPL Non-Zero` / `AMWPL Zero`) and SafeXpress (`SFX`) workbooks.
  - **SafeXpress-Only** scoping and vendor-count reporting.
  - **Manual Update** modal with full audit trail (`data/audit_store.json`) and Bill attachment uploads.
  - Styled Excel export (`.xlsx`) matching the two-level SafeXpress / Assetmax comparison layout.
- **Vendor Ledger Drill-Down**:
  - Upload, merge/update, save, and download readable Oracle **SFX Supplier Ledger Reports**.
  - Live multi-year **TallyPrime** voucher fetching (`Ledger Monthly Summary` + `Ledger Vouchers`), **Period-wise / Month-wise / Yearly** filtering, and **AI Match & Why Difference** analysis.
- **Payment Master**: Live TallyPrime bank ledger fetch (`Axis Bank Ltd ( Corporate Office )` and `Axis Bank`) with Financial Year quick-fetch buttons and Excel export.
- **Cashflow Report**: Combined TallyPrime view across `Axis Bank Ltd ( Corporate Office )`, `TDS on Contractor`, and `TDS U/s 194Q@0.10%` with **Pagewise**, **Monthwise**, **Vendorwise**, and **Statewise** breakdowns and 4-sheet Excel export.

## Quick Start

```bash
pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000/` in your browser.

## Running Tests

```bash
python -m pytest -v
```
