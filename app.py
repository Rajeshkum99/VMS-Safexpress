"""FastAPI web server for VENDOR MANAGEMENT SYSTEM (VMS) | AI-Powered Vendor Intelligence."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Cookie, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from vms.audit_store import AuditStore
from vms.auth_store import AuthStore
from vms.fd_store import FixedDepositStore
from vms.fd_ai_extractor import extract_fd_from_scan
from vms.fd_pdf_exporter import export_fixed_deposits_pdf
from vms.gst_reco_group import GstRecoGroupStore, parse_gst_document
from vms.gst_reco_group_exporter import export_gst_reco_excel
from vms.gst_reco_monthly import GstRecoMonthlyStore, export_gst_reco_monthly_excel
from vms.gst_login_store import GstLoginStore
from vms.tds_group_store import (
    TdsGroupStore,
    export_tds_group_excel,
    export_tds_group_format_excel,
    suggest_tds_classification,
)
from vms.exporter import (
    export_assetmax_amwpl_excel,
    export_cashflow_combined_presentation_excel,
    export_cashflow_excel,
    export_cashflow_presentation_excel,
    export_consolidated_presentation_excel,
    export_fixed_deposits_excel,
    export_gstin_followup_excel,
    export_payment_master_excel,
    export_reconciliation_excel,
    export_safexpress_sfx_excel,
    export_sfx_supplier_ledger_excel,
    export_sundry_creditors_excel,
    export_vendor_statements_excel,
    split_assetmax_sections,
)
from vms.parser import (
    ParsedRecord,
    ParsedSource,
    inspect_file,
    parse_sfx_supplier_ledger,
    parse_source_file,
    parse_vendor_master,
)
from vms.reconciler import reconcile_sources
from vms.report_store import ReportStore
from vms.sample_data import generate_sample_assetmax_xlsx, generate_sample_safexpress_xlsx
from vms.tally_connector import fetch_tally_sundry_creditors, test_tally_connection

if getattr(sys, "frozen", False):
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "VMS" / "data"
else:
    RESOURCE_DIR = Path(__file__).resolve().parent
    DATA_DIR = RESOURCE_DIR / "data"

DATA_DIR.mkdir(parents=True, exist_ok=True)
BILLS_DIR = DATA_DIR / "bills"
STATEMENTS_DIR = DATA_DIR / "statements"
STATEMENTS_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR = RESOURCE_DIR / "static"
SESSION_FILE = DATA_DIR / "last_session.json"
SESSION_RESULT_FILE = DATA_DIR / "last_session_reconciled.json"

app = FastAPI(title="VENDOR MANAGEMENT SYSTEM (VMS) | AI-Powered Vendor Intelligence", version="2.1.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

audit_store = AuditStore(path=DATA_DIR / "audit_store.json")
auth_store = AuthStore(path=DATA_DIR / "users.json")
report_store = ReportStore(base_dir=DATA_DIR / "reports")
fd_store = FixedDepositStore(path=DATA_DIR / "fixed_deposits.json")
gst_reco_group_store = GstRecoGroupStore(path=DATA_DIR / "gst_reco_group.json")
gst_reco_monthly_store = GstRecoMonthlyStore(path=DATA_DIR / "gst_reco_monthly.json")
gst_login_store = GstLoginStore(path=DATA_DIR / "gst_portal_logins.json")
tds_group_store = TdsGroupStore(path=DATA_DIR / "tds_group.json")


class LoginPayload(BaseModel):
    username: str
    password: str


class ChangePasswordPayload(BaseModel):
    old_password: str
    new_password: str = ""
    new_username: str = ""


class ResetPasswordPayload(BaseModel):
    username: str = ""
    recovery_key: str
    new_password: str


@app.get("/api/auth/me")
def api_auth_me(vms_session: str | None = Cookie(default=None)) -> JSONResponse:
    user = auth_store.verify_token(vms_session)
    if not user:
        return JSONResponse({"authenticated": False})
    return JSONResponse({"authenticated": True, **user, "recovery_key": auth_store.get_recovery_key()})


@app.post("/api/auth/login")
def api_auth_login(payload: LoginPayload) -> JSONResponse:
    user = auth_store.verify_user(payload.username, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    token = auth_store.sign_token(user["username"])
    resp = JSONResponse({"authenticated": True, **user, "recovery_key": auth_store.get_recovery_key()})
    resp.set_cookie(
        key="vms_session",
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )
    return resp


@app.post("/api/auth/logout")
def api_auth_logout() -> JSONResponse:
    resp = JSONResponse({"authenticated": False})
    resp.delete_cookie("vms_session")
    return resp


@app.post("/api/auth/change-password")
def api_auth_change_password(
    payload: ChangePasswordPayload,
    vms_session: str | None = Cookie(default=None),
) -> JSONResponse:
    user = auth_store.verify_token(vms_session)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in first.")
    try:
        updated_user = auth_store.update_credentials(
            user["username"],
            payload.old_password,
            new_username=payload.new_username,
            new_password=payload.new_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated_user:
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    token = auth_store.sign_token(updated_user["username"])
    resp = JSONResponse({"ok": True, "message": "User ID / Password updated successfully.", "user": updated_user, "recovery_key": auth_store.get_recovery_key()})
    resp.set_cookie(
        key="vms_session",
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )
    return resp


@app.post("/api/auth/reset-password")
def api_auth_reset_password(payload: ResetPasswordPayload) -> JSONResponse:
    """Reset forgotten password using the local VMS Recovery Key."""
    try:
        user = auth_store.reset_password_with_recovery(
            username=payload.username,
            recovery_key=payload.recovery_key,
            new_password=payload.new_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse({
        "ok": True,
        "message": f"Password reset successfully for User ID '{user['username']}'. Please sign in with your new password.",
        "username": user["username"],
    })


@app.post("/api/auth/regenerate-recovery-key")
def api_auth_regen_recovery(vms_session: str | None = Cookie(default=None)) -> JSONResponse:
    user = auth_store.verify_token(vms_session)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in first.")
    return JSONResponse({"ok": True, "recovery_key": auth_store.regenerate_recovery_key()})


class AddUserPayload(BaseModel):
    username: str
    password: str
    display_name: str = ""
    role: str = "User"


@app.get("/api/auth/users")
def api_auth_list_users(vms_session: str | None = Cookie(default=None)) -> JSONResponse:
    user = auth_store.verify_token(vms_session)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in first.")
    return JSONResponse({"ok": True, "users": auth_store.list_users()})


@app.post("/api/auth/users")
def api_auth_add_user(
    payload: AddUserPayload,
    vms_session: str | None = Cookie(default=None),
) -> JSONResponse:
    user = auth_store.verify_token(vms_session)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in first.")
    try:
        created = auth_store.add_user(
            username=payload.username,
            password=payload.password,
            display_name=payload.display_name,
            role=payload.role,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse({"ok": True, "user": created, "users": auth_store.list_users()})


@app.delete("/api/auth/users/{username}")
def api_auth_remove_user(
    username: str,
    vms_session: str | None = Cookie(default=None),
) -> JSONResponse:
    user = auth_store.verify_token(vms_session)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in first.")
    try:
        ok = auth_store.remove_user(username, acting_username=user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail="User not found.")
    return JSONResponse({"ok": True, "users": auth_store.list_users()})

# Holds the active session's parsed sources so Approve/Reject/Manual Update/Refresh persist
_ACTIVE_SESSION: dict[str, Any] = {
    "safexpress": None,
    "assetmax": None,
    "vendor_master_map": None,
    "safexpress_converted_xlsx": None,
    "assetmax_converted_xlsx": None,
    "uploaded_at": None,
    "reconciled_payload": None,
    "reconciled_audit_sig": None,
}


def _get_audit_sig() -> float:
    try:
        return float(audit_store.path.stat().st_mtime) if audit_store.path.exists() else 0.0
    except Exception:
        return 0.0


def _save_reconciled_cache(payload: dict[str, Any]) -> None:
    sig = _get_audit_sig()
    cached = dict(payload)
    cached["has_session"] = True
    _ACTIVE_SESSION["reconciled_payload"] = cached
    _ACTIVE_SESSION["reconciled_audit_sig"] = sig
    try:
        import os

        SESSION_RESULT_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp_f = SESSION_RESULT_FILE.with_suffix(".json.tmp")
        tmp_f.write_text(
            json.dumps(
                {
                    "uploaded_at": _ACTIVE_SESSION.get("uploaded_at"),
                    "audit_sig": sig,
                    "payload": cached,
                }
            ),
            encoding="utf-8",
        )
        os.replace(tmp_f, SESSION_RESULT_FILE)
    except Exception:
        pass


def _load_reconciled_cache() -> dict[str, Any] | None:
    sig = _get_audit_sig()
    mem = _ACTIVE_SESSION.get("reconciled_payload")
    if mem is not None and _ACTIVE_SESSION.get("reconciled_audit_sig") == sig:
        return mem
    if not SESSION_RESULT_FILE.exists():
        return None
    try:
        raw = json.loads(SESSION_RESULT_FILE.read_text(encoding="utf-8"))
        if (
            raw.get("uploaded_at") == _ACTIVE_SESSION.get("uploaded_at")
            and raw.get("audit_sig") == sig
            and isinstance(raw.get("payload"), dict)
        ):
            _ACTIVE_SESSION["reconciled_payload"] = raw["payload"]
            _ACTIVE_SESSION["reconciled_audit_sig"] = sig
            return raw["payload"]
    except Exception:
        pass
    return None


def _serialize_parsed_source(ps: ParsedSource) -> dict[str, Any]:
    return {
        "source_name": ps.source_name,
        "filename": ps.filename,
        "sheet_name": ps.sheet_name,
        "available_sheets": ps.available_sheets,
        "columns": ps.columns,
        "mapping": ps.mapping,
        "records": [
            {
                "row_index": r.row_index,
                "vendor_number": r.vendor_number,
                "vendor_name": r.vendor_name,
                "amount": r.amount,
                "raw_amount": r.raw_amount,
                "amount_invalid": r.amount_invalid,
                "vendor_type": r.vendor_type,
                "invoice_amount": r.invoice_amount,
                "prepayment_amount": r.prepayment_amount,
                "applied_amount": r.applied_amount,
                "invoice_lines": r.invoice_lines,
            }
            for r in ps.records
        ],
        "skipped_summary_rows": ps.skipped_summary_rows,
        "reported_grand_total": ps.reported_grand_total,
        "header_row_index": ps.header_row_index,
        "validation": ps.validation,
    }


def _deserialize_parsed_source(d: dict[str, Any]) -> ParsedSource:
    return ParsedSource(
        source_name=d["source_name"],
        filename=d["filename"],
        sheet_name=d.get("sheet_name"),
        available_sheets=d.get("available_sheets", []),
        columns=d.get("columns", []),
        mapping=d.get("mapping", {}),
        records=[ParsedRecord(**r) for r in d.get("records", [])],
        skipped_summary_rows=d.get("skipped_summary_rows", []),
        reported_grand_total=d.get("reported_grand_total"),
        header_row_index=d.get("header_row_index", 0),
        validation=d.get("validation", {}),
    )


def _persist_session() -> None:
    sx = _ACTIVE_SESSION.get("safexpress")
    am = _ACTIVE_SESSION.get("assetmax")
    if sx is None or am is None:
        return
    import os

    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "safexpress": _serialize_parsed_source(sx),
        "assetmax": _serialize_parsed_source(am),
        "vendor_master_map": _ACTIVE_SESSION.get("vendor_master_map"),
        "uploaded_at": _ACTIVE_SESSION.get("uploaded_at"),
    }
    tmp_s = SESSION_FILE.with_suffix(".json.tmp")
    tmp_s.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp_s, SESSION_FILE)
    _ACTIVE_SESSION["_explicitly_cleared"] = False


def _restore_session_if_needed() -> None:
    if _ACTIVE_SESSION.get("safexpress") is not None and _ACTIVE_SESSION.get("assetmax") is not None:
        return
    if not SESSION_FILE.exists():
        return
    try:
        data = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
        sx = _deserialize_parsed_source(data["safexpress"])
        am = _deserialize_parsed_source(data["assetmax"])
        _ACTIVE_SESSION["safexpress"] = sx
        _ACTIVE_SESSION["assetmax"] = am
        _ACTIVE_SESSION["vendor_master_map"] = data.get("vendor_master_map")
        _ACTIVE_SESSION["uploaded_at"] = data.get("uploaded_at")
        _ACTIVE_SESSION["safexpress_converted_xlsx"] = export_safexpress_sfx_excel(
            sx.records, sx.skipped_summary_rows
        )
        _ACTIVE_SESSION["assetmax_converted_xlsx"] = export_assetmax_amwpl_excel(
            am.records, am.skipped_summary_rows
        )
    except Exception:
        pass


class ReviewDecisionRequest(BaseModel):
    action: str  # "APPROVED" or "REJECTED"
    safexpress_vendor_name: str
    assetmax_vendor_name: str
    confidence: int = 0
    note: str = ""


class ManualUpdateRequest(BaseModel):
    record_key: str
    vendor_number: str = ""
    vendor_name: str = ""
    sfx_balance: float | None = None
    amwpl_balance: float | None = None
    difference: float | None = None
    remarks: str = ""
    remarks1: str = ""
    updated_by: str = "Finance User"
    old_values: dict[str, Any] = {}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/favicon.ico")
def favicon() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "favicon.ico"))


@app.post("/api/inspect")
async def api_inspect(
    file: UploadFile = File(...),
    source_name: str = Form(...),
    sheet_name: str | None = Form(default=None),
) -> JSONResponse:
    """Inspect an uploaded Excel or CSV file and return sheets, columns, and auto-mapping."""
    try:
        content = await file.read()
        info = inspect_file(
            file_bytes=content,
            filename=file.filename or "upload.xlsx",
            source_name=source_name,
            sheet_name=sheet_name or None,
        )
        return JSONResponse(info)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to inspect file: {exc}") from exc


@app.post("/api/reconcile")
async def api_reconcile(
    safexpress_file: UploadFile = File(...),
    assetmax_file: UploadFile | None = File(default=None),
    use_tally_live: str = Form(default="false"),
    vendor_master_file: UploadFile | None = File(default=None),
    safexpress_sheet: str | None = Form(default=None),
    assetmax_sheet: str | None = Form(default=None),
    safexpress_mapping: str | None = Form(default=None),
    assetmax_mapping: str | None = Form(default=None),
) -> JSONResponse:
    """Reconcile uploaded SafeXpress Oracle and Assetmax Tally files (or live TallyPrime fetch)."""
    try:
        sx_bytes = await safexpress_file.read()
        vm_map = None
        if vendor_master_file is not None and vendor_master_file.filename:
            vm_bytes = await vendor_master_file.read()
            vm_map = parse_vendor_master(vm_bytes, vendor_master_file.filename)

        sx_map = json.loads(safexpress_mapping) if safexpress_mapping else None
        am_map = json.loads(assetmax_mapping) if assetmax_mapping else None

        sx_parsed = parse_source_file(
            file_bytes=sx_bytes,
            filename=safexpress_file.filename or "Book1.xlsx",
            source_name="SafeXpress",
            sheet_name=safexpress_sheet or None,
            column_mapping=sx_map,
        )

        if use_tally_live.lower() == "true" and _ACTIVE_SESSION.get("assetmax_live") is not None:
            am_parsed = _ACTIVE_SESSION["assetmax_live"]
        elif assetmax_file is not None:
            am_bytes = await assetmax_file.read()
            am_parsed = parse_source_file(
                file_bytes=am_bytes,
                filename=assetmax_file.filename or "VMS19.xlsx",
                source_name="Assetmax",
                sheet_name=assetmax_sheet or None,
                column_mapping=am_map,
            )
        else:
            raise ValueError("Please upload an Assetmax Tally file or fetch data from TallyPrime.")

        # Store SafeXpress Vendor Name <-> Vendor Number automatically as Vendor Master
        audit_store.update_safexpress_master(sx_parsed.records)
        effective_vm_map = audit_store.get_vendor_master_map()
        if vm_map:
            effective_vm_map.update(vm_map)

        _ACTIVE_SESSION["safexpress"] = sx_parsed
        _ACTIVE_SESSION["assetmax"] = am_parsed
        _ACTIVE_SESSION["vendor_master_map"] = effective_vm_map
        _ACTIVE_SESSION["safexpress_converted_xlsx"] = export_safexpress_sfx_excel(
            sx_parsed.records, sx_parsed.skipped_summary_rows
        )
        _ACTIVE_SESSION["assetmax_converted_xlsx"] = export_assetmax_amwpl_excel(
            am_parsed.records, am_parsed.skipped_summary_rows
        )
        _ACTIVE_SESSION["uploaded_at"] = datetime.now(timezone.utc).isoformat()
        _persist_session()

        result = reconcile_sources(
            sx_parsed,
            am_parsed,
            vendor_master_map=effective_vm_map,
            audit_store=audit_store,
        )
        payload = result.to_dict()
        payload["uploaded_at"] = _ACTIVE_SESSION["uploaded_at"]
        payload["audit"] = audit_store.get_state()
        payload["assetmax_sections"] = split_assetmax_sections(am_parsed.records)
        _save_reconciled_cache(payload)
        return JSONResponse(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Reconciliation failed: {exc}") from exc


@app.post("/api/review/decision")
def api_review_decision(req: ReviewDecisionRequest) -> JSONResponse:
    """Approve or reject an AI-suggested match, log to audit trail, and re-reconcile."""
    _restore_session_if_needed()
    action = req.action.upper()
    if action not in {"APPROVED", "REJECTED"}:
        raise HTTPException(status_code=400, detail="Action must be APPROVED or REJECTED.")

    event = audit_store.record_decision(
        action=action,
        sx_name=req.safexpress_vendor_name,
        am_name=req.assetmax_vendor_name,
        confidence=req.confidence,
        note=req.note,
    )

    sx_parsed: ParsedSource | None = _ACTIVE_SESSION.get("safexpress")
    am_parsed: ParsedSource | None = _ACTIVE_SESSION.get("assetmax") or _ACTIVE_SESSION.get("assetmax_live")
    if sx_parsed is None or am_parsed is None:
        return JSONResponse({"event": event, "audit": audit_store.get_state()})

    result = reconcile_sources(
        sx_parsed,
        am_parsed,
        vendor_master_map=_ACTIVE_SESSION.get("vendor_master_map"),
        audit_store=audit_store,
    )
    payload = result.to_dict()
    payload["uploaded_at"] = _ACTIVE_SESSION.get("uploaded_at")
    payload["event"] = event
    payload["audit"] = audit_store.get_state()
    payload["assetmax_sections"] = split_assetmax_sections(am_parsed.records)
    return JSONResponse(payload)


@app.post("/api/reconciliation/manual-update")
def api_manual_update(req: ManualUpdateRequest) -> JSONResponse:
    """Save a confirmed manual reconciliation update with full audit trail without modifying source files."""
    _restore_session_if_needed()
    if not req.record_key:
        raise HTTPException(status_code=400, detail="record_key is required.")

    calc_diff = req.difference
    if req.sfx_balance is not None and req.amwpl_balance is not None:
        calc_diff = round(req.sfx_balance - req.amwpl_balance, 2)
    elif req.sfx_balance is not None:
        calc_diff = round(req.sfx_balance, 2)
    elif req.amwpl_balance is not None:
        calc_diff = round(-req.amwpl_balance, 2)

    old_rem = str((req.old_values or {}).get("remarks") or "").strip()
    new_rem = str(req.remarks or "").strip()
    new_rem1 = str(req.remarks1 or "").strip()
    effective_remarks = new_rem
    if (not effective_remarks or effective_remarks.lower() == old_rem.lower()) and new_rem1:
        if re.search(r"\badvance\b", new_rem1, re.IGNORECASE):
            effective_remarks = "Advance"
    if not effective_remarks:
        effective_remarks = old_rem or "Disputed"

    new_values = {
        "vendor_number": req.vendor_number,
        "vendor_name": req.vendor_name,
        "sfx_balance": req.sfx_balance,
        "amwpl_balance": req.amwpl_balance,
        "difference": calc_diff,
        "remarks": effective_remarks,
        "remarks1": new_rem1,
    }
    try:
        event = audit_store.record_manual_update(
            record_key=req.record_key,
            old_values=req.old_values,
            new_values=new_values,
            updated_by=req.updated_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sx_parsed: ParsedSource | None = _ACTIVE_SESSION.get("safexpress")
    am_parsed: ParsedSource | None = _ACTIVE_SESSION.get("assetmax") or _ACTIVE_SESSION.get("assetmax_live")
    if sx_parsed is None or am_parsed is None:
        return JSONResponse({"event": event, "audit": audit_store.get_state(), "updated_remarks": effective_remarks})

    result = reconcile_sources(
        sx_parsed,
        am_parsed,
        vendor_master_map=_ACTIVE_SESSION.get("vendor_master_map"),
        audit_store=audit_store,
    )
    payload = result.to_dict()
    payload["uploaded_at"] = _ACTIVE_SESSION.get("uploaded_at")
    payload["event"] = event
    payload["updated_remarks"] = effective_remarks
    payload["audit"] = audit_store.get_state()
    payload["assetmax_sections"] = split_assetmax_sections(am_parsed.records)
    return JSONResponse(payload)


class FetchNarrationsRequest(BaseModel):
    tally_url: str = "http://127.0.0.1:9000"
    company_name: str = ""
    overwrite_existing: bool = False


@app.post("/api/reconciliation/fetch-tally-narrations")
def api_fetch_tally_narrations(req: FetchNarrationsRequest) -> JSONResponse:
    """Fetch TallyPrime Ledger & Voucher Narrations into Remarks1 (preserving manual edits unless overwrite_existing)."""
    from vms.tally_connector import fetch_tally_vendor_narrations

    _restore_session_if_needed()
    sx_parsed: ParsedSource | None = _ACTIVE_SESSION.get("safexpress")
    am_parsed: ParsedSource | None = _ACTIVE_SESSION.get("assetmax") or _ACTIVE_SESSION.get("assetmax_live")
    if sx_parsed is None or am_parsed is None:
        raise HTTPException(status_code=400, detail="Run reconciliation first before fetching Tally narrations.")

    try:
        narr_map = fetch_tally_vendor_narrations(tally_url=req.tally_url, company_name=req.company_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Tally narrations fetch failed: {exc}") from exc

    try:
        base_res = reconcile_sources(
            sx_parsed,
            am_parsed,
            vendor_master_map=_ACTIVE_SESSION.get("vendor_master_map"),
            audit_store=audit_store,
        )
        updated_count = 0
        for row in base_res.rows:
            if row.manually_updated and not req.overwrite_existing:
                continue
            am_key = (row.assetmax_vendor_name or "").strip().lower()
            sx_key = (row.safexpress_vendor_name or "").strip().lower()
            narr = narr_map.get(am_key) or narr_map.get(sx_key) or ""
            if not narr:
                continue
            audit_store.record_manual_update(
                record_key=row.record_key,
                old_values={
                    "vendor_number": row.vendor_number,
                    "vendor_name": row.safexpress_vendor_name or row.assetmax_vendor_name,
                    "sfx_balance": row.safexpress_amount,
                    "amwpl_balance": row.assetmax_amount,
                    "difference": row.difference,
                    "remarks": row.remarks,
                    "remarks1": row.remarks1,
                },
                new_values={
                    "vendor_number": row.vendor_number,
                    "vendor_name": row.safexpress_vendor_name or row.assetmax_vendor_name,
                    "sfx_balance": row.safexpress_amount,
                    "amwpl_balance": row.assetmax_amount,
                    "difference": row.difference,
                    "remarks": row.remarks,
                    "remarks1": narr,
                },
                updated_by="TallyPrime Narration",
            )
            updated_count += 1

        final_res = reconcile_sources(
            sx_parsed,
            am_parsed,
            vendor_master_map=_ACTIVE_SESSION.get("vendor_master_map"),
            audit_store=audit_store,
        )
        payload = final_res.to_dict()
        payload["uploaded_at"] = _ACTIVE_SESSION.get("uploaded_at")
        payload["audit"] = audit_store.get_state()
        payload["assetmax_sections"] = split_assetmax_sections(am_parsed.records)
        payload["narrations_updated"] = updated_count
        return JSONResponse(payload)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Tally narrations update failed: {exc}") from exc


@app.post("/api/reconciliation/upload-bill")
async def api_upload_bill(
    record_key: str = Form(...),
    vendor_name: str = Form(default=""),
    file: UploadFile = File(...),
) -> JSONResponse:
    """Upload a supporting vendor bill (PDF/image/Excel) for a reconciliation record."""
    _restore_session_if_needed()
    orig_name = Path(file.filename or "bill.pdf").name
    key_hash = hashlib.sha1(record_key.encode("utf-8")).hexdigest()[:12]
    stored_name = f"{key_hash}_{orig_name}"
    BILLS_DIR.mkdir(parents=True, exist_ok=True)
    dest = BILLS_DIR / stored_name
    dest.write_bytes(await file.read())

    att = audit_store.record_bill_attachment(
        record_key=record_key,
        filename=orig_name,
        stored_name=stored_name,
        vendor_name=vendor_name,
    )

    sx_parsed: ParsedSource | None = _ACTIVE_SESSION.get("safexpress")
    am_parsed: ParsedSource | None = _ACTIVE_SESSION.get("assetmax")
    if sx_parsed is None or am_parsed is None:
        return JSONResponse({"attachment": att, "audit": audit_store.get_state()})

    result = reconcile_sources(
        sx_parsed,
        am_parsed,
        vendor_master_map=_ACTIVE_SESSION.get("vendor_master_map"),
        audit_store=audit_store,
    )
    payload = result.to_dict()
    payload["uploaded_at"] = _ACTIVE_SESSION.get("uploaded_at")
    payload["attachment"] = att
    payload["audit"] = audit_store.get_state()
    payload["assetmax_sections"] = split_assetmax_sections(am_parsed.records)
    return JSONResponse(payload)


@app.get("/api/reconciliation/bill/{stored_name}")
def api_download_bill(stored_name: str) -> FileResponse:
    """View or download an uploaded bill file."""
    safe_name = Path(stored_name).name
    target = BILLS_DIR / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Bill file not found.")
    return FileResponse(str(target), filename=safe_name)


@app.get("/api/vendor-ledger")
def api_vendor_ledger(
    vendor_name: str,
    live_tally: bool = False,
    tally_url: str = "http://127.0.0.1:9000",
    company_name: str = "",
    from_date: str = "",
    to_date: str = "",
    tally_ledger_name: str = "",
) -> JSONResponse:
    """Return full SafeXpress invoice/prepayment lines and Assetmax ledgers for a vendor."""
    from vms.reconciler import classify_ledger_type, extract_vendor_identity, normalize_name
    from vms.tally_connector import fetch_tally_sundry_creditors, fetch_tally_vendor_vouchers

    _restore_session_if_needed()
    sx_parsed: ParsedSource | None = _ACTIVE_SESSION.get("safexpress")
    am_parsed: ParsedSource | None = _ACTIVE_SESSION.get("assetmax") or _ACTIVE_SESSION.get("assetmax_live")

    tally_live_error = ""
    tally_vouchers: list[dict[str, Any]] = []
    if live_tally:
        try:
            am_parsed = fetch_tally_sundry_creditors(tally_url=tally_url, company_name=company_name)
            _ACTIVE_SESSION["assetmax_live"] = am_parsed
        except Exception as exc:
            tally_live_error = str(exc)

    target_norm = normalize_name(vendor_name)
    target_id = extract_vendor_identity(vendor_name)
    target_core = target_id["core_key"]

    sx_lines: list[dict[str, Any]] = []
    sx_total = 0.0
    sx_vno = ""
    if sx_parsed is not None:
        for r in sx_parsed.records:
            r_norm = normalize_name(r.vendor_name)
            r_core = extract_vendor_identity(r.vendor_name)["core_key"]
            if r_norm == target_norm or (target_core and r_core == target_core):
                if r.vendor_number and not sx_vno:
                    sx_vno = r.vendor_number
                if r.amount is not None:
                    sx_total += r.amount
                lines = r.invoice_lines or [
                    {
                        "row_index": r.row_index,
                        "vendor_site": "",
                        "invoice_number": "",
                        "invoice_amount": r.invoice_amount,
                        "prepayment_amount": r.prepayment_amount,
                        "applied_amount": r.applied_amount,
                        "balance_amount": r.amount,
                        "description": "",
                    }
                ]
                for ln in lines:
                    sx_lines.append({"vendor_name": r.vendor_name, "vendor_number": r.vendor_number or "", **ln})

    am_ledgers: list[dict[str, Any]] = []
    am_total = 0.0
    if am_parsed is not None:
        for r in am_parsed.records:
            r_norm = normalize_name(r.vendor_name)
            r_id = extract_vendor_identity(r.vendor_name)
            if r_norm == target_norm or (target_core and r_id["core_key"] == target_core):
                if r.amount is not None:
                    am_total += r.amount
                am_ledgers.append(
                    {
                        "row_index": r.row_index,
                        "vendor_name": r.vendor_name or "",
                        "ledger_type": classify_ledger_type(r_id["accounting_tags"]),
                        "closing_balance": r.amount,
                        "raw_amount": r.raw_amount,
                    }
                )

    manual_ledger = audit_store.get_vendor_ledger(vendor_name)
    if manual_ledger and manual_ledger.get("lines"):
        sx_lines = manual_ledger["lines"]
        sx_total = manual_ledger.get("total", sx_total)

    target_tally_ledger = tally_ledger_name.strip() or (am_ledgers[0]["vendor_name"] if am_ledgers else vendor_name)
    if live_tally and not tally_live_error:
        try:
            v_res = fetch_tally_vendor_vouchers(
                ledger_name=target_tally_ledger,
                tally_url=tally_url,
                company_name=company_name,
                from_date=from_date,
                to_date=to_date,
            )
            tally_vouchers = v_res.get("vouchers", [])
        except Exception as exc:
            if not tally_live_error:
                tally_live_error = str(exc)

    return JSONResponse(
        {
            "vendor_name": vendor_name,
            "active_tally_ledger": target_tally_ledger,
            "core_identity": target_id["core_identity"],
            "vendor_number": sx_vno,
            "safexpress_lines": sx_lines,
            "safexpress_total": round(sx_total, 2),
            "manual_ledger_filename": manual_ledger.get("filename", "") if manual_ledger else "",
            "manual_ledger_uploaded_at": manual_ledger.get("uploaded_at", "") if manual_ledger else "",
            "manual_ledger_updates": len(manual_ledger.get("history", [])) if manual_ledger else 0,
            "assetmax_ledgers": am_ledgers,
            "assetmax_total": round(am_total, 2),
            "tally_vouchers": tally_vouchers,
            "tally_live_error": tally_live_error,
            "net_difference": round(sx_total - am_total, 2),
        }
    )


@app.post("/api/vendor-ledger/upload")
async def api_upload_vendor_ledger(
    vendor_name: str = Form(...),
    merge: bool = Form(True),
    file: UploadFile = File(...),
) -> JSONResponse:
    """Manually upload an Oracle SFX Supplier Ledger or Excel/CSV ledger for a SafeXpress vendor."""
    try:
        content = await file.read()
        fname = file.filename or "vendor_ledger.xlsx"
        parsed = parse_sfx_supplier_ledger(content, fname, fallback_vendor_name=vendor_name)
        audit_store.record_vendor_ledger(
            vendor_name=vendor_name,
            filename=fname,
            lines=parsed["lines"],
            total=parsed["closing_balance"],
            meta=parsed["meta"],
            total_dr=parsed["total_dr"],
            total_cr=parsed["total_cr"],
            merge=merge,
        )
        return api_vendor_ledger(vendor_name=vendor_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Vendor ledger upload failed: {exc}") from exc


class SaveVendorLedgerPayload(BaseModel):
    vendor_name: str
    lines: list[dict[str, Any]]
    total: float = 0.0
    filename: str = "Saved SafeXpress Ledger"


@app.post("/api/vendor-ledger/save")
def api_save_vendor_ledger(payload: SaveVendorLedgerPayload) -> JSONResponse:
    """Explicitly save/persist the current vendor ledger data to AuditStore."""
    if not payload.vendor_name.strip():
        raise HTTPException(status_code=400, detail="Vendor name is required.")
    audit_store.record_vendor_ledger(
        vendor_name=payload.vendor_name.strip(),
        filename=payload.filename,
        lines=payload.lines,
        total=payload.total,
        merge=False,
    )
    return api_vendor_ledger(vendor_name=payload.vendor_name.strip())


@app.get("/api/vendor-ledger/download")
def api_download_vendor_ledger(vendor_name: str) -> Response:
    """Download the vendor's SafeXpress / Oracle Supplier Ledger in a clean, readable Excel format."""
    import re as _re

    _restore_session_if_needed()
    manual_ledger = audit_store.get_vendor_ledger(vendor_name)
    if manual_ledger:
        ledger_data = {
            "meta": manual_ledger.get("meta") or {"supplier_name": vendor_name},
            "lines": manual_ledger.get("lines", []),
            "total_dr": manual_ledger.get("total_dr", 0.0),
            "total_cr": manual_ledger.get("total_cr", 0.0),
            "closing_balance": manual_ledger.get("closing_balance", manual_ledger.get("total", 0.0)),
        }
    else:
        sx: ParsedSource | None = _ACTIVE_SESSION.get("safexpress")
        if sx is None:
            raise HTTPException(status_code=404, detail="No active SafeXpress data or uploaded ledger found.")
        from vms.matcher import extract_vendor_identity

        target_norm = vendor_name.strip().lower()
        target_core = extract_vendor_identity(vendor_name)["core_identity"].lower()
        lines = []
        vno = ""
        total_bal = 0.0
        for rec in sx.records:
            rec_core = extract_vendor_identity(rec.vendor_name)["core_identity"].lower()
            if rec.vendor_name.strip().lower() == target_norm or (target_core and rec_core == target_core):
                vno = vno or rec.vendor_number
                for row in (rec.raw_rows or []):
                    bal = float(row.get("balance_amount") or 0.0)
                    total_bal += bal
                    lines.append(row)
        if not lines:
            raise HTTPException(status_code=404, detail=f"No SafeXpress ledger lines found for '{vendor_name}'.")
        ledger_data = {
            "meta": {"supplier_name": vendor_name, "vendor_number": vno},
            "lines": lines,
            "total_dr": sum(float(l.get("dr_val") or l.get("invoice_amount") or 0.0) for l in lines),
            "total_cr": sum(float(l.get("cr_val") or l.get("applied_amount") or 0.0) for l in lines),
            "closing_balance": round(total_bal, 2),
        }

    xlsx_bytes = export_sfx_supplier_ledger_excel(ledger_data)
    safe_name = _re.sub(r"[^A-Za-z0-9_-]+", "_", vendor_name).strip("_")[:40] or "Vendor"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="SFX_Supplier_Ledger_{safe_name}.xlsx"'},
    )


@app.get("/api/session")
def api_session() -> JSONResponse:
    """Restore the last active reconciliation session on page refresh (cached for instant load)."""
    _restore_session_if_needed()
    sx_parsed: ParsedSource | None = _ACTIVE_SESSION.get("safexpress")
    am_parsed: ParsedSource | None = _ACTIVE_SESSION.get("assetmax") or _ACTIVE_SESSION.get("assetmax_live")
    if sx_parsed is None or am_parsed is None:
        if not _ACTIVE_SESSION.get("_explicitly_cleared"):
            latest_reports = report_store.list_reports()
            if latest_reports:
                snap = report_store.get_report(latest_reports[0]["report_id"])
                if isinstance(snap, dict) and snap.get("rows"):
                    snap["has_session"] = True
                    snap["audit"] = audit_store.get_state()
                    return JSONResponse(snap)
        return JSONResponse({"has_session": False, "audit": audit_store.get_state()})

    cached = _load_reconciled_cache()
    if cached is not None:
        return JSONResponse(cached)

    result = reconcile_sources(
        sx_parsed,
        am_parsed,
        vendor_master_map=_ACTIVE_SESSION.get("vendor_master_map"),
        audit_store=audit_store,
    )
    payload = result.to_dict()
    payload["has_session"] = True
    payload["uploaded_at"] = _ACTIVE_SESSION.get("uploaded_at")
    payload["audit"] = audit_store.get_state()
    payload["assetmax_sections"] = split_assetmax_sections(am_parsed.records)
    _save_reconciled_cache(payload)
    return JSONResponse(payload)


@app.post("/api/session/clear")
def api_clear_session() -> JSONResponse:
    """Clear the active reconciliation session and remove persisted pre-filled session file."""
    _ACTIVE_SESSION["safexpress"] = None
    _ACTIVE_SESSION["assetmax"] = None
    _ACTIVE_SESSION["vendor_master_map"] = None
    _ACTIVE_SESSION["safexpress_converted_xlsx"] = None
    _ACTIVE_SESSION["assetmax_converted_xlsx"] = None
    _ACTIVE_SESSION["uploaded_at"] = None
    _ACTIVE_SESSION["reconciled_payload"] = None
    _ACTIVE_SESSION["reconciled_audit_sig"] = None
    _ACTIVE_SESSION["_explicitly_cleared"] = True
    if SESSION_FILE.exists():
        SESSION_FILE.unlink()
    if SESSION_RESULT_FILE.exists():
        SESSION_RESULT_FILE.unlink()
    return JSONResponse({"cleared": True, "audit": audit_store.get_state()})


@app.get("/api/audit")
def api_audit() -> JSONResponse:
    """Return historical approved mappings and audit log."""
    return JSONResponse(audit_store.get_state())


class TallyFetchRequest(BaseModel):
    tally_url: str = "http://localhost:9000"
    company_name: str = ""
    from_date: str = ""
    to_date: str = ""


@app.get("/api/tally/status")
def api_tally_status(url: str = "http://localhost:9000") -> JSONResponse:
    """Check if TallyPrime XML Gateway is reachable."""
    return JSONResponse(test_tally_connection(url))


@app.post("/api/tally/fetch")
def api_tally_fetch(req: TallyFetchRequest) -> JSONResponse:
    """Auto-fetch Sundry Creditors directly from TallyPrime XML/HTTP Gateway."""
    try:
        am_parsed = fetch_tally_sundry_creditors(
            tally_url=req.tally_url.strip() or "http://localhost:9000",
            company_name=req.company_name.strip(),
            from_date=req.from_date.strip(),
            to_date=req.to_date.strip(),
        )
        sections = split_assetmax_sections(am_parsed.records)
        _ACTIVE_SESSION["assetmax_live"] = am_parsed
        _ACTIVE_SESSION["assetmax_converted_xlsx"] = export_assetmax_amwpl_excel(
            am_parsed.records, am_parsed.skipped_summary_rows
        )
        return JSONResponse(
            {
                "filename": am_parsed.filename,
                "record_count": len(am_parsed.records),
                "validation": am_parsed.validation,
                "assetmax_sections": sections,
                "download_ready": True,
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"TallyPrime fetch failed: {exc}") from exc


@app.post("/api/safexpress/convert")
async def api_safexpress_convert(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(default=None),
) -> JSONResponse:
    """Auto-convert an uploaded SafeXpress Oracle report into standardized SFX Balance format."""
    try:
        content = await file.read()
        sx_parsed = parse_source_file(
            file_bytes=content,
            filename=file.filename or "Book1.xlsx",
            source_name="SafeXpress",
            sheet_name=sheet_name or None,
        )
        sections = split_assetmax_sections(sx_parsed.records)
        xlsx_bytes = export_safexpress_sfx_excel(
            sx_parsed.records, sx_parsed.skipped_summary_rows
        )
        _ACTIVE_SESSION["safexpress_converted_xlsx"] = xlsx_bytes
        return JSONResponse(
            {
                "filename": sx_parsed.filename,
                "record_count": len(sx_parsed.records),
                "validation": sx_parsed.validation,
                "skipped_summary_rows": sx_parsed.skipped_summary_rows,
                "safexpress_sections": sections,
                "download_ready": True,
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SafeXpress conversion failed: {exc}") from exc


@app.get("/api/safexpress/download-converted")
def api_safexpress_download_converted() -> Response:
    """Download the standardized SafeXpress SFX Balance Excel workbook."""
    _restore_session_if_needed()
    data = _ACTIVE_SESSION.get("safexpress_converted_xlsx")
    if not data:
        raise HTTPException(
            status_code=404, detail="No converted SafeXpress file available yet. Upload a SafeXpress file first."
        )
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="SafeXpress_SFX_Balance.xlsx"'},
    )


@app.post("/api/assetmax/convert")
async def api_assetmax_convert(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(default=None),
) -> JSONResponse:
    """Auto-convert an uploaded Assetmax Tally report into standardized AMWPL Balance format."""
    try:
        content = await file.read()
        am_parsed = parse_source_file(
            file_bytes=content,
            filename=file.filename or "VMS19.xlsx",
            source_name="Assetmax",
            sheet_name=sheet_name or None,
        )
        sections = split_assetmax_sections(am_parsed.records)
        xlsx_bytes = export_assetmax_amwpl_excel(
            am_parsed.records, am_parsed.skipped_summary_rows
        )
        _ACTIVE_SESSION["assetmax_converted_xlsx"] = xlsx_bytes
        return JSONResponse(
            {
                "filename": am_parsed.filename,
                "record_count": len(am_parsed.records),
                "validation": am_parsed.validation,
                "skipped_summary_rows": am_parsed.skipped_summary_rows,
                "assetmax_sections": sections,
                "download_ready": True,
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Tally conversion failed: {exc}") from exc


@app.get("/api/assetmax/download-converted")
def api_assetmax_download_converted() -> Response:
    """Download the standardized Assetmax AMWPL Balance Excel workbook."""
    _restore_session_if_needed()
    data = _ACTIVE_SESSION.get("assetmax_converted_xlsx")
    if not data:
        raise HTTPException(
            status_code=404, detail="No converted Assetmax file available yet. Upload a Tally file first."
        )
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="Assetmax_AMWPL_Balance.xlsx"'},
    )


class SaveReportRequest(BaseModel):
    report_date: str
    title: str = ""
    payload: dict[str, Any]


@app.post("/api/reports/save")
def api_save_report(req: SaveReportRequest) -> JSONResponse:
    """Save a reconciliation report snapshot indexed by date and month."""
    meta = report_store.save_report(
        payload=req.payload,
        report_date=req.report_date,
        title=req.title,
    )
    return JSONResponse({"saved": meta, "reports": report_store.list_reports()})


@app.get("/api/reports")
def api_list_reports(month: str | None = None, date: str | None = None) -> JSONResponse:
    """List saved reports filtered by month (YYYY-MM) or date (YYYY-MM-DD)."""
    return JSONResponse({"reports": report_store.list_reports(month=month, date=date)})


@app.get("/api/reports/{report_id}")
def api_get_report(report_id: str) -> JSONResponse:
    """Load a previously saved report snapshot."""
    data = report_store.get_report(report_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Saved report not found.")
    return JSONResponse(data)


@app.get("/api/reports/{report_id}/excel")
def api_download_saved_report_excel(report_id: str) -> Response:
    """Download Excel workbook for a previously saved report."""
    data = report_store.get_report(report_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Saved report not found.")
    xlsx_bytes = export_reconciliation_excel(data)
    fname = f"VMS_Report_{report_id}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.delete("/api/reports/{report_id}")
def api_delete_report(report_id: str) -> JSONResponse:
    """Delete a saved report."""
    ok = report_store.delete_report(report_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Saved report not found.")
    return JSONResponse({"deleted": report_id, "reports": report_store.list_reports()})


@app.post("/api/export")
async def api_export(payload: dict[str, Any]) -> Response:
    """Export reconciliation results JSON to a styled Excel (.xlsx) workbook."""
    try:
        xlsx_bytes = export_reconciliation_excel(payload)
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": 'attachment; filename="VMS_Sundry_Creditors_Reconciliation.xlsx"'
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Export failed: {exc}") from exc


@app.get("/api/sample")
def api_sample_reconcile() -> JSONResponse:
    """Run reconciliation on built-in sample SafeXpress and Assetmax data."""
    sx_bytes = generate_sample_safexpress_xlsx()
    am_bytes = generate_sample_assetmax_xlsx()
    sx_parsed = parse_source_file(sx_bytes, "Book1_Sample.xlsx", "SafeXpress")
    am_parsed = parse_source_file(am_bytes, "VMS19_Sample.xlsx", "Assetmax")

    _ACTIVE_SESSION["safexpress"] = sx_parsed
    _ACTIVE_SESSION["assetmax"] = am_parsed
    _ACTIVE_SESSION["vendor_master_map"] = None
    _ACTIVE_SESSION["safexpress_converted_xlsx"] = export_safexpress_sfx_excel(
        sx_parsed.records, sx_parsed.skipped_summary_rows
    )
    _ACTIVE_SESSION["assetmax_converted_xlsx"] = export_assetmax_amwpl_excel(
        am_parsed.records, am_parsed.skipped_summary_rows
    )
    _ACTIVE_SESSION["uploaded_at"] = datetime.now(timezone.utc).isoformat()
    _persist_session()

    result = reconcile_sources(sx_parsed, am_parsed, audit_store=audit_store)
    payload = result.to_dict()
    payload["uploaded_at"] = _ACTIVE_SESSION["uploaded_at"]
    payload["audit"] = audit_store.get_state()
    payload["assetmax_sections"] = split_assetmax_sections(am_parsed.records)
    return JSONResponse(payload)


@app.get("/api/sample/{source}")
def api_sample_file(source: str) -> Response:
    """Download sample SafeXpress or Assetmax Excel file."""
    low = source.lower()
    if low == "safexpress":
        data = generate_sample_safexpress_xlsx()
        fname = "Book1_Sample.xlsx"
    elif low == "assetmax":
        data = generate_sample_assetmax_xlsx()
        fname = "VMS19_Sample.xlsx"
    else:
        raise HTTPException(status_code=404, detail="Unknown sample source.")

    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/payment-master/tally-bank")
def api_payment_master_tally_bank(
    ledger_name: str = "Axis Bank Ltd ( Corporate Office )",
    tally_url: str = "http://localhost:9000",
    company_name: str = "",
    from_date: str = "",
    to_date: str = "",
) -> JSONResponse:
    """Fetch live Bank Ledger vouchers & balance from TallyPrime for Payment Master."""
    from vms.tally_connector import fetch_tally_bank_ledger

    try:
        bank_data = fetch_tally_bank_ledger(
            ledger_name=ledger_name,
            tally_url=tally_url,
            company_name=company_name,
            from_date=from_date,
            to_date=to_date,
        )
        _ACTIVE_SESSION["payment_master"] = bank_data
        try:
            _pm_p = dict(bank_data)
            _pm_p["saved_at"] = datetime.now(timezone.utc).isoformat()
            SAVED_PM_FILE.parent.mkdir(parents=True, exist_ok=True)
            SAVED_PM_FILE.write_text(json.dumps(_pm_p, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        return JSONResponse(bank_data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"TallyPrime bank ledger fetch failed: {exc}") from exc


@app.get("/api/payment-master/tally-banks")
def api_payment_master_tally_all_banks(
    tally_url: str = "http://localhost:9000",
    company_name: str = "",
    from_date: str = "",
    to_date: str = "",
) -> JSONResponse:
    """Fetch ALL Bank Accounts & Closing Balances from TallyPrime (like Sundry Creditors)."""
    from vms.tally_connector import fetch_tally_bank_accounts

    try:
        return JSONResponse(
            fetch_tally_bank_accounts(
                tally_url=tally_url,
                company_name=company_name,
                from_date=from_date,
                to_date=to_date,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"TallyPrime bank accounts fetch failed: {exc}") from exc


@app.post("/api/payment-master/upload")
async def api_payment_master_upload(
    file: UploadFile = File(...),
    ledger_name: str = Form("Uploaded Payment Bank"),
) -> JSONResponse:
    """Upload a Tally Bank Book or Excel/CSV file into Payment Master."""
    from vms.parser import parse_tally_bank_book
    from vms.tally_connector import save_bank_ledger_cache

    try:
        content = await file.read()
        fname = file.filename or "payment_bank.xlsx"
        bank_data = parse_tally_bank_book(
            file_bytes=content,
            filename=fname,
            fallback_ledger_name=ledger_name.strip() or fname,
        )
        _ACTIVE_SESSION["payment_master"] = bank_data
        save_bank_ledger_cache(bank_data.get("ledger_name") or ledger_name, bank_data)
        try:
            _pm_p = dict(bank_data)
            _pm_p["saved_at"] = datetime.now(timezone.utc).isoformat()
            SAVED_PM_FILE.parent.mkdir(parents=True, exist_ok=True)
            SAVED_PM_FILE.write_text(json.dumps(_pm_p, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        return JSONResponse(bank_data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Payment bank upload failed: {exc}") from exc


@app.get("/api/payment-master/download")
def api_payment_master_download() -> Response:
    """Download the last fetched Payment Master bank ledger as Excel (.xlsx)."""
    import re as _re

    bank_data = _ACTIVE_SESSION.get("payment_master")
    if not bank_data:
        raise HTTPException(status_code=404, detail="No Payment Master bank ledger fetched yet.")
    xlsx_bytes = export_payment_master_excel(bank_data)
    safe_name = _re.sub(r"[^A-Za-z0-9_-]+", "_", bank_data.get("ledger_name") or "Bank_Ledger").strip("_")[:40]
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="Payment_Master_{safe_name}.xlsx"'},
    )


@app.get("/api/cashflow/fetch")
def api_cashflow_fetch(
    tally_url: str = "http://127.0.0.1:9000",
    company_name: str = "",
    from_date: str = "",
    to_date: str = "",
    bank_ledger: str = "Axis Bank Ltd ( Corporate Office )",
    tds_contractor_ledger: str = "TDS on Contractor",
    tds_194q_ledger: str = "TDS U/s 194Q@0.10%",
    tds_professional_ledger: str = "Tds Professional",
) -> JSONResponse:
    """Fetch combined Cashflow Report from Axis Bank + TDS on Contractor + TDS U/s 194Q@0.10% + Tds Professional."""
    from vms.tally_connector import fetch_tally_cashflow_report

    _restore_session_if_needed()
    sx_sites: dict[str, str] = {}
    sx_parsed: ParsedSource | None = _ACTIVE_SESSION.get("safexpress")
    if sx_parsed is not None:
        for rec in sx_parsed.records:
            for ln in (rec.invoice_lines or []):
                site = (ln.get("vendor_site") or "").strip()
                if site:
                    sx_sites[rec.vendor_name.strip().lower()] = site
                    break

    try:
        cf_data = fetch_tally_cashflow_report(
            ledgers=[bank_ledger, tds_contractor_ledger, tds_194q_ledger, tds_professional_ledger],
            tally_url=tally_url,
            company_name=company_name,
            from_date=from_date,
            to_date=to_date,
            sx_sites=sx_sites,
        )
        _ACTIVE_SESSION["cashflow"] = cf_data
        try:
            _cf_p = dict(cf_data)
            _cf_p["saved_at"] = datetime.now(timezone.utc).isoformat()
            _atomic_write_cf_json(SAVED_CF_FILE, _cf_p)
            _save_cf_snapshot(_cf_p)
        except Exception:
            pass
        return JSONResponse(cf_data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Cashflow fetch failed: {exc}") from exc


CASHFLOW_HIST_DIR = DATA_DIR / "cashflow_history"


def _cf_hist_index_path() -> Path:
    return CASHFLOW_HIST_DIR / "index.json"


def _load_cf_hist_index() -> list[dict[str, Any]]:
    p = _cf_hist_index_path()
    if not p.exists():
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except Exception:
        return []


def _atomic_write_cf_json(path: Path, payload: Any) -> None:
    import os

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _save_cf_snapshot(cf_data: dict[str, Any], report_date: str = "") -> dict[str, Any]:
    import uuid

    clean_date = (report_date or "").strip()
    if len(clean_date) != 10:
        ts_raw = str(cf_data.get("saved_at") or "")
        clean_date = ts_raw[:10] if len(ts_raw) >= 10 else datetime.now().strftime("%Y-%m-%d")
    snap_id = f"{clean_date}_{uuid.uuid4().hex[:8]}"
    vouchers = cf_data.get("vouchers") or []
    total_cr = round(sum(float(v.get("credit") or 0.0) for v in vouchers), 2)
    meta = {
        "snapshot_id": snap_id,
        "report_date": clean_date,
        "from_date": cf_data.get("from_date") or "",
        "to_date": cf_data.get("to_date") or "",
        "voucher_count": len(vouchers),
        "total_credit": total_cr,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    snap_payload = {**cf_data, "snapshot_meta": meta}
    _atomic_write_cf_json(CASHFLOW_HIST_DIR / f"{snap_id}.json", snap_payload)
    items = _load_cf_hist_index()
    items.insert(0, meta)
    items.sort(key=lambda x: (x.get("report_date", ""), x.get("saved_at", "")), reverse=True)
    _atomic_write_cf_json(_cf_hist_index_path(), items)
    return meta


def _list_cf_snapshots() -> list[dict[str, Any]]:
    items = _load_cf_hist_index()
    if not items and SAVED_CF_FILE.exists():
        try:
            cur = json.loads(SAVED_CF_FILE.read_text(encoding="utf-8"))
            if cur and cur.get("vouchers"):
                _save_cf_snapshot(cur)
                items = _load_cf_hist_index()
        except Exception:
            pass
    return items


@app.get("/api/cashflow/snapshots")
def api_cf_list_snapshots() -> JSONResponse:
    return JSONResponse({"snapshots": _list_cf_snapshots()})


@app.get("/api/cashflow/snapshots/{snapshot_id}")
def api_cf_get_snapshot(snapshot_id: str) -> JSONResponse:
    safe = Path(snapshot_id).name
    fpath = CASHFLOW_HIST_DIR / f"{safe}.json"
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="Cashflow snapshot not found.")
    data = json.loads(fpath.read_text(encoding="utf-8"))
    _ACTIVE_SESSION["cashflow"] = data
    return JSONResponse({"has_data": True, **data, "snapshots": _list_cf_snapshots()})


@app.post("/api/cashflow/snapshots/save")
def api_cf_save_snapshot(report_date: str = "") -> JSONResponse:
    cf_data = _ACTIVE_SESSION.get("cashflow")
    if not cf_data and SAVED_CF_FILE.exists():
        cf_data = json.loads(SAVED_CF_FILE.read_text(encoding="utf-8"))
    if not cf_data or not cf_data.get("vouchers"):
        raise HTTPException(status_code=400, detail="Fetch Cashflow data first.")
    meta = _save_cf_snapshot(cf_data, report_date=report_date)
    return JSONResponse({"ok": True, "snapshot": meta, "snapshots": _list_cf_snapshots()})


@app.delete("/api/cashflow/snapshots/{snapshot_id}")
def api_cf_delete_snapshot(snapshot_id: str) -> JSONResponse:
    safe = Path(snapshot_id).name
    items = _load_cf_hist_index()
    new_items = [x for x in items if x.get("snapshot_id") != safe]
    if len(new_items) == len(items):
        raise HTTPException(status_code=404, detail="Snapshot not found.")
    _atomic_write_cf_json(_cf_hist_index_path(), new_items)
    fpath = CASHFLOW_HIST_DIR / f"{safe}.json"
    if fpath.exists():
        try:
            fpath.unlink()
        except Exception:
            pass
    return JSONResponse({"ok": True, "snapshots": new_items})


@app.get("/api/cashflow/download")
def api_cashflow_download() -> Response:
    """Download the Combined FY 2026-27 Cashflow Presentation Excel (Dashboard + all 6 views + separate monthly vendor sheets)."""
    cf_data = _ACTIVE_SESSION.get("cashflow")
    if not cf_data and SAVED_CF_FILE.exists():
        try:
            cf_data = json.loads(SAVED_CF_FILE.read_text(encoding="utf-8"))
            _ACTIVE_SESSION["cashflow"] = cf_data
        except Exception:
            cf_data = None
    if not cf_data:
        raise HTTPException(status_code=404, detail="No Cashflow Report fetched yet.")
    xlsx_bytes = export_cashflow_combined_presentation_excel(cf_data)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="VMS_Cashflow_FY2026-27_Combined_Presentation.xlsx"'},
    )


@app.get("/api/cashflow/download-view")
def api_cashflow_download_view(tab: str = "vendor-monthly") -> Response:
    """Download a single Cashflow popup view in modern executive presentation Excel format with chart."""
    cf_data = _ACTIVE_SESSION.get("cashflow")
    if not cf_data:
        raise HTTPException(status_code=404, detail="No Cashflow Report fetched yet.")
    xlsx_bytes = export_cashflow_presentation_excel(cf_data, tab=tab)
    safe_names = {
        "pagewise": "Cashflow_Transactions_Presentation.xlsx",
        "monthwise": "Cashflow_Monthwise_Presentation.xlsx",
        "vendorwise": "Cashflow_Vendorwise_Presentation.xlsx",
        "statewise": "Cashflow_Statewise_Presentation.xlsx",
        "vendor-monthly": "Cashflow_Vendorwise_Monthly_Pivot.xlsx",
        "state-monthly": "Cashflow_Statewise_Monthly_Pivot.xlsx",
    }
    fname = safe_names.get(tab, "Cashflow_Presentation.xlsx")
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/vendor-statements")
def api_list_vendor_statements() -> JSONResponse:
    """List all uploaded vendor statements grouped by vendor."""
    items = audit_store.list_vendor_statements()
    return JSONResponse({"statements": items, "count": len(items)})


@app.post("/api/vendor-statements/upload")
async def api_upload_vendor_statement(
    file: UploadFile = File(...),
    vendor_name: str = Form(""),
) -> JSONResponse:
    """Upload a vendor statement in any format (.xlsx, .xls, .csv, .pdf, image, etc.)."""
    import re as _re
    from vms.parser import parse_tally_bank_book

    content = await file.read()
    fname = file.filename or "statement.xlsx"
    ext = Path(fname).suffix.lower()
    safe_stem = _re.sub(r"[^A-Za-z0-9_-]+", "_", Path(fname).stem).strip("_") or "statement"
    stored_name = f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{safe_stem}{ext}"
    (STATEMENTS_DIR / stored_name).write_bytes(content)

    vname = vendor_name.strip()
    lines: list[dict[str, Any]] = []
    total_dr = 0.0
    total_cr = 0.0
    closing = 0.0
    fmt_label = ext.lstrip(".").upper() or "FILE"

    if ext in {".xlsx", ".xlsm", ".xls", ".csv"}:
        try:
            parsed = parse_sfx_supplier_ledger(content, fname, fallback_vendor_name=vname or Path(fname).stem)
            vname = vname or parsed["meta"].get("supplier_name") or Path(fname).stem
            lines = parsed["lines"]
            total_dr = parsed["total_dr"]
            total_cr = parsed["total_cr"]
            closing = parsed["closing_balance"]
            fmt_label = f"Oracle/Excel ({ext.lstrip('.').upper()})"
        except Exception:
            try:
                bank_p = parse_tally_bank_book(content, fname, fallback_ledger_name=vname or Path(fname).stem)
                vname = vname or bank_p.get("ledger_name") or Path(fname).stem
                lines = [
                    {
                        "row_index": i,
                        "accounting_date": v.get("date") or "",
                        "invoice_type": v.get("voucher_type") or "",
                        "invoice_number": v.get("voucher_no") or "",
                        "description": v.get("particulars") or "",
                        "dr_val": v.get("debit"),
                        "cr_val": v.get("credit"),
                        "balance_amount": (v.get("debit") or 0.0) - (v.get("credit") or 0.0),
                    }
                    for i, v in enumerate(bank_p.get("vouchers") or [], start=1)
                ]
                total_dr = bank_p.get("total_debit", 0.0)
                total_cr = bank_p.get("total_credit", 0.0)
                closing = bank_p.get("closing_balance", 0.0)
                fmt_label = f"Tally/Excel ({ext.lstrip('.').upper()})"
            except Exception:
                vname = vname or Path(fname).stem
                fmt_label = f"Attachment ({ext.lstrip('.').upper()})"
    else:
        vname = vname or Path(fname).stem

    entry = audit_store.record_vendor_statement(
        vendor_name=vname,
        filename=fname,
        file_format=fmt_label,
        stored_filename=stored_name,
        lines=lines,
        total_dr=total_dr,
        total_cr=total_cr,
        closing_balance=closing,
    )
    return JSONResponse({"ok": True, "statement": entry, "statements": audit_store.list_vendor_statements()})


@app.get("/api/vendor-statements/file/{stored_name}")
def api_get_vendor_statement_file(stored_name: str) -> FileResponse:
    """Download/view a stored vendor statement file."""
    safe = Path(stored_name).name
    target = STATEMENTS_DIR / safe
    if not target.exists():
        raise HTTPException(status_code=404, detail="Statement file not found.")
    return FileResponse(str(target), filename=safe)


@app.delete("/api/vendor-statements/{vendor_key}")
def api_delete_vendor_statement(vendor_key: str) -> JSONResponse:
    """Delete a saved vendor statement entry."""
    ok = audit_store.delete_vendor_statement(vendor_key)
    if not ok:
        raise HTTPException(status_code=404, detail="Vendor statement not found.")
    return JSONResponse({"ok": True, "statements": audit_store.list_vendor_statements()})


class VendorContactRequest(BaseModel):
    vendor_name: str
    vendor_number: str = ""
    contact_person: str = ""
    contact_no: str = ""
    email_id: str = ""
    gstin: str = ""
    concern_person: str = ""
    concern_mobile: str = ""
    concern_email: str = ""


@app.post("/api/vendor-master/contact")
def api_update_vendor_contact(req: VendorContactRequest) -> JSONResponse:
    """Save editable Contact Person, Contact No., Email ID, GSTIN, and Concern Person for a SafeXpress Vendor Master row."""
    try:
        updated = audit_store.update_vendor_contact(
            vendor_name=req.vendor_name,
            vendor_number=req.vendor_number,
            contact_person=req.contact_person,
            contact_no=req.contact_no,
            email_id=req.email_id,
            gstin=req.gstin,
            concern_person=req.concern_person,
            concern_mobile=req.concern_mobile,
            concern_email=req.concern_email,
        )
        return JSONResponse({"ok": True, "vendor": updated})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class EmailExtractTextRequest(BaseModel):
    text: str
    source: str = "Pasted Email"


class OutlookScanRequest(BaseModel):
    folder_name: str = "Inbox"
    max_messages: int = 150
    search_filter: str = ""


class SaveExtractedContactsRequest(BaseModel):
    contacts: list[dict[str, Any]]


def _known_vendor_names() -> list[str]:
    names: set[str] = set()
    for entry in (audit_store.data.get("safexpress_vendor_master") or {}).values():
        if isinstance(entry, dict) and entry.get("vendor_name"):
            names.add(str(entry["vendor_name"]).strip())
    sx = _ACTIVE_SESSION.get("safexpress")
    if sx and hasattr(sx, "records"):
        for r in sx.records:
            if getattr(r, "vendor_name", None):
                names.add(str(r.vendor_name).strip())
    return sorted(names)


@app.post("/api/vendor-master/extract-email-text")
def api_extract_email_text(req: EmailExtractTextRequest) -> JSONResponse:
    """Extract vendor Name, Mobile, Email, and GSTIN from pasted email text or signature."""
    from vms.email_contact_extractor import extract_contacts_from_text

    contacts = extract_contacts_from_text(req.text, known_vendors=_known_vendor_names(), source=req.source)
    return JSONResponse({"ok": True, "found": len(contacts), "contacts": contacts})


@app.post("/api/vendor-master/extract-email-file")
async def api_extract_email_file(file: UploadFile = File(...)) -> JSONResponse:
    """Extract vendor Name, Mobile, Email, and GSTIN from an uploaded .eml or .txt file."""
    from vms.email_contact_extractor import extract_contacts_from_eml_bytes

    content = await file.read()
    fname = file.filename or "email.eml"
    contacts = extract_contacts_from_eml_bytes(content, filename=fname, known_vendors=_known_vendor_names())
    return JSONResponse({"ok": True, "found": len(contacts), "contacts": contacts})


@app.post("/api/vendor-master/scan-outlook")
def api_scan_outlook_contacts(req: OutlookScanRequest) -> JSONResponse:
    """Read-only scan of local Microsoft Outlook desktop mailbox for vendor contacts."""
    from vms.email_contact_extractor import scan_outlook_contacts

    try:
        res = scan_outlook_contacts(
            known_vendors=_known_vendor_names(),
            max_messages=req.max_messages,
            folder_name=req.folder_name,
            search_filter=req.search_filter,
        )
        return JSONResponse(res)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Outlook scan failed: {exc}") from exc


@app.post("/api/vendor-master/save-extracted-contacts")
def api_save_extracted_contacts(req: SaveExtractedContactsRequest) -> JSONResponse:
    """Save selected extracted email contacts into SafeXpress Vendor Master."""
    saved_count = 0
    for item in req.contacts or []:
        v_name = str(item.get("vendor_name") or "").strip()
        if not v_name:
            continue
        audit_store.update_vendor_contact(
            vendor_name=v_name,
            vendor_number=str(item.get("vendor_number") or ""),
            contact_person=str(item.get("contact_person") or ""),
            contact_no=str(item.get("contact_no") or ""),
            email_id=str(item.get("email_id") or ""),
            gstin=str(item.get("gstin") or ""),
        )
        saved_count += 1
    return JSONResponse({
        "ok": True,
        "saved_count": saved_count,
        "audit": audit_store.get_state(),
    })


GST_MISMATCH_FILE = DATA_DIR / "gst_mismatch.json"
GST_FOLLOWUPS_FILE = DATA_DIR / "gst_followups.json"
GST_MISMATCH_HIST_DIR = DATA_DIR / "gst_mismatch_history"


@app.get("/api/gst-mismatch")
def api_get_gst_mismatch() -> JSONResponse:
    """Return the last uploaded Oracle GST Mismatch report, follow-ups, and saved date-wise snapshots."""
    from vms.gst_mismatch import list_gst_snapshots, load_gst_followups, load_gst_mismatch_store

    data = load_gst_mismatch_store(GST_MISMATCH_FILE)
    followups = load_gst_followups(GST_FOLLOWUPS_FILE)
    snapshots = list_gst_snapshots(GST_MISMATCH_HIST_DIR, GST_MISMATCH_FILE, GST_FOLLOWUPS_FILE)
    if not data:
        return JSONResponse({"has_data": False, "rows": [], "followups": followups, "snapshots": snapshots})
    return JSONResponse({"has_data": True, **data, "followups": followups, "snapshots": snapshots})


@app.post("/api/gst-mismatch/upload")
async def api_upload_gst_mismatch(
    file: UploadFile = File(...),
    report_date: str = Form(""),
) -> JSONResponse:
    """Upload and parse an Oracle GST Mismatch Excel/CSV sheet and archive it as a dated snapshot."""
    from vms.gst_mismatch import (
        list_gst_snapshots,
        load_gst_followups,
        parse_oracle_gst_mismatch,
        save_gst_mismatch_store,
        save_gst_snapshot,
    )

    try:
        content = await file.read()
        fname = file.filename or "gst_mismatch.xlsx"
        parsed = parse_oracle_gst_mismatch(content, fname)
        save_gst_mismatch_store(GST_MISMATCH_FILE, parsed)
        followups = load_gst_followups(GST_FOLLOWUPS_FILE)
        snap_meta = save_gst_snapshot(GST_MISMATCH_HIST_DIR, parsed, followups=followups, report_date=report_date)
        snapshots = list_gst_snapshots(GST_MISMATCH_HIST_DIR)
        return JSONResponse({"has_data": True, **parsed, "followups": followups, "snapshot_meta": snap_meta, "snapshots": snapshots})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"GST Mismatch upload failed: {exc}") from exc


@app.get("/api/gst-mismatch/snapshots")
def api_list_gst_snapshots() -> JSONResponse:
    from vms.gst_mismatch import list_gst_snapshots

    return JSONResponse({"snapshots": list_gst_snapshots(GST_MISMATCH_HIST_DIR, GST_MISMATCH_FILE, GST_FOLLOWUPS_FILE)})


@app.get("/api/gst-mismatch/snapshots/{snapshot_id}")
def api_get_gst_snapshot(snapshot_id: str) -> JSONResponse:
    from vms.gst_mismatch import list_gst_snapshots, load_gst_followups, load_gst_snapshot

    snap = load_gst_snapshot(GST_MISMATCH_HIST_DIR, snapshot_id)
    if not snap:
        raise HTTPException(status_code=404, detail="GST Mismatch snapshot not found.")
    live_followups = load_gst_followups(GST_FOLLOWUPS_FILE)
    snapshots = list_gst_snapshots(GST_MISMATCH_HIST_DIR)
    # Merge follow-up snapshot as fallback, preferring live latest follow-ups
    merged_fu = dict(snap.get("followups_snapshot") or {})
    merged_fu.update(live_followups)
    return JSONResponse({"has_data": True, **snap, "followups": merged_fu, "snapshots": snapshots})


@app.post("/api/gst-mismatch/snapshots/save")
def api_save_current_gst_snapshot(report_date: str = "") -> JSONResponse:
    from vms.gst_mismatch import list_gst_snapshots, load_gst_followups, load_gst_mismatch_store, save_gst_snapshot

    cur = load_gst_mismatch_store(GST_MISMATCH_FILE)
    if not cur or not cur.get("rows"):
        raise HTTPException(status_code=400, detail="No GST Mismatch sheet uploaded yet.")
    followups = load_gst_followups(GST_FOLLOWUPS_FILE)
    meta = save_gst_snapshot(GST_MISMATCH_HIST_DIR, cur, followups=followups, report_date=report_date)
    return JSONResponse({"ok": True, "snapshot": meta, "snapshots": list_gst_snapshots(GST_MISMATCH_HIST_DIR)})


@app.delete("/api/gst-mismatch/snapshots/{snapshot_id}")
def api_delete_gst_snapshot(snapshot_id: str) -> JSONResponse:
    from vms.gst_mismatch import delete_gst_snapshot, list_gst_snapshots

    ok = delete_gst_snapshot(GST_MISMATCH_HIST_DIR, snapshot_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Snapshot not found.")
    return JSONResponse({"ok": True, "snapshots": list_gst_snapshots(GST_MISMATCH_HIST_DIR)})


class GstFollowupRequest(BaseModel):
    supplier_key: str
    supplier_name: str
    gstin: str = ""
    status: str = "Pending Follow-up"
    remarks: str = ""


@app.post("/api/gst-mismatch/followup")
def api_save_gst_followup(req: GstFollowupRequest) -> JSONResponse:
    """Save vendor follow-up status and remarks for GST Mismatch tracking."""
    from vms.gst_mismatch import save_gst_followup

    if not req.supplier_key.strip():
        raise HTTPException(status_code=400, detail="Supplier key is required.")
    followups = save_gst_followup(
        GST_FOLLOWUPS_FILE,
        supplier_key=req.supplier_key,
        supplier_name=req.supplier_name,
        gstin=req.gstin,
        status=req.status,
        remarks=req.remarks,
    )
    return JSONResponse({"ok": True, "followups": followups})


@app.get("/api/gst-mismatch/download")
def api_download_gst_mismatch() -> Response:
    """Download the stored Oracle GST Mismatch report as formatted Excel."""
    from vms.gst_mismatch import export_gst_mismatch_excel, load_gst_followups, load_gst_mismatch_store

    data = load_gst_mismatch_store(GST_MISMATCH_FILE)
    if not data:
        raise HTTPException(status_code=404, detail="No GST Mismatch report uploaded yet.")
    followups = load_gst_followups(GST_FOLLOWUPS_FILE)
    xlsx_bytes = export_gst_mismatch_excel(data, followups=followups)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="Oracle_GST_Mismatch_Report.xlsx"'},
    )


def _build_gstin_lookup_data(gstin: str) -> dict[str, Any]:
    """Build GSTIN validation, GSTR-2B mismatch summary, and Vendor Master contact data."""
    from vms.gst_mismatch import load_gst_mismatch_store, parse_gstin_info

    info = parse_gstin_info(gstin)
    g = info["gstin"]
    store = load_gst_mismatch_store(GST_MISMATCH_FILE)
    matching_rows = []
    if store and store.get("rows"):
        for r in store["rows"]:
            if (r.get("supplier_gstin") or "").strip().upper() == g:
                matching_rows.append(r)

    not_filed_count = sum(
        1
        for r in matching_rows
        if "not filed" in (r.get("sub_category") or "").lower()
        or "not in gstn" in (r.get("category") or "").lower()
    )
    cancelled_msgs = [
        r.get("error_message")
        for r in matching_rows
        if "cancelled" in (r.get("error_message") or "").lower()
    ]
    mismatch_count = len(matching_rows) - not_filed_count

    if cancelled_msgs:
        return_status = "GSTIN Cancelled (Flagged in GSTR-2B)"
    elif not_filed_count > 0:
        return_status = f"Returns Not Filed / Not in GSTR-2B ({not_filed_count} doc(s))"
    elif mismatch_count > 0:
        return_status = f"Return Filed with Parameter Mismatch ({mismatch_count} doc(s))"
    else:
        return_status = "Check Live on Official GST Portal"

    suppliers = sorted({r.get("supplier_name") for r in matching_rows if r.get("supplier_name")})
    sup_norms = {s.strip().lower() for s in suppliers}
    vm_matches: list[dict[str, Any]] = []
    for entry in (audit_store.data.get("safexpress_vendor_master") or {}).values():
        if not isinstance(entry, dict):
            continue
        eg = (entry.get("gstin") or "").strip().upper()
        en = (entry.get("vendor_name") or "").strip().lower()
        if (g and eg == g) or (en and en in sup_norms):
            vm_matches.append(
                {
                    "vendor_number": entry.get("vendor_number") or "",
                    "vendor_name": entry.get("vendor_name") or "",
                    "contact_person": entry.get("contact_person") or "",
                    "contact_no": entry.get("contact_no") or "",
                    "email_id": entry.get("email_id") or "",
                    "gstin": entry.get("gstin") or "",
                    "concern_person": entry.get("concern_person") or "",
                    "concern_mobile": entry.get("concern_mobile") or "",
                    "concern_email": entry.get("concern_email") or "",
                }
            )
    total_taxable = round(sum(float(r.get("taxable_value") or 0) for r in matching_rows), 2)
    total_gst = round(
        sum(
            float(r.get("igst_amt") or 0) + float(r.get("cgst_amt") or 0) + float(r.get("sgst_amt") or 0)
            for r in matching_rows
        ),
        2,
    )
    return {
        **info,
        "return_status": return_status,
        "not_filed_count": not_filed_count,
        "mismatch_count": mismatch_count,
        "doc_count": len(matching_rows),
        "suppliers": suppliers,
        "vendor_master_contacts": vm_matches,
        "total_taxable": total_taxable,
        "total_gst": total_gst,
        "cancelled_notes": cancelled_msgs[:3],
        "evidence": audit_store.list_gst_evidence(g),
        "docs": [
            {
                "doc_type": r.get("doc_type") or "",
                "invoice_no": r.get("invoice_no") or "",
                "invoice_date": r.get("invoice_date") or "",
                "category": r.get("category") or "",
                "sub_category": r.get("sub_category") or "",
                "error_message": r.get("error_message") or "",
                "taxable_value": r.get("taxable_value") or 0.0,
                "gst_amt": round(
                    float(r.get("igst_amt") or 0) + float(r.get("cgst_amt") or 0) + float(r.get("sgst_amt") or 0),
                    2,
                ),
            }
            for r in matching_rows
        ],
    }


@app.get("/api/gstin/lookup/{gstin}")
def api_gstin_lookup(gstin: str) -> JSONResponse:
    """Validate GSTIN, summarize GSTR-2B return-filing/mismatch status, and link to GST Portal."""
    data = _build_gstin_lookup_data(gstin)
    data["docs"] = data["docs"][:50]
    return JSONResponse(data)


@app.get("/api/gstin/download/{gstin}")
def api_gstin_download_excel(gstin: str) -> Response:
    """Download a professional Excel follow-up notice for a specific supplier GSTIN."""
    import re as _re

    data = _build_gstin_lookup_data(gstin)
    xlsx_bytes = export_gstin_followup_excel(data)
    raw_sup = (data.get("suppliers") or ["Supplier"])[0]
    safe_sup = _re.sub(r"[^A-Za-z0-9]+", "_", raw_sup).strip("_")[:35] or "Supplier"
    safe_gstin = _re.sub(r"[^A-Za-z0-9]+", "", data.get("gstin") or "GSTIN")
    fname = f"GST_Followup_{safe_sup}_{safe_gstin}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


GST_EVIDENCE_DIR = DATA_DIR / "gst_evidence"


@app.post("/api/gstin/evidence/upload")
async def api_upload_gst_evidence(
    gstin: str = Form(...),
    note: str = Form(""),
    file: UploadFile = File(...),
) -> JSONResponse:
    """Upload GSTR-1 / GSTR-3B return filing evidence for a supplier GSTIN."""
    import re as _re

    g = (gstin or "").strip().upper()
    if not g:
        raise HTTPException(status_code=400, detail="GSTIN is required.")
    raw_name = file.filename or "evidence.pdf"
    safe_name = _re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name).strip("_") or "evidence.pdf"
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    stored_name = f"{ts}_{g}_{safe_name}"
    GST_EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    (GST_EVIDENCE_DIR / stored_name).write_bytes(content)
    evidence = audit_store.add_gst_evidence(g, raw_name, stored_name, note=note)
    return JSONResponse({"ok": True, "evidence": evidence})


@app.get("/api/gstin/evidence/file/{stored_filename}")
def api_get_gst_evidence_file(stored_filename: str) -> Response:
    """Download/view an uploaded GST return filing evidence file."""
    safe = Path(stored_filename).name
    fpath = GST_EVIDENCE_DIR / safe
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="Evidence file not found.")
    return FileResponse(path=str(fpath), filename=safe)


@app.delete("/api/gstin/evidence/{gstin}/{stored_filename}")
def api_delete_gst_evidence(gstin: str, stored_filename: str) -> JSONResponse:
    """Delete an uploaded GST return filing evidence file."""
    safe = Path(stored_filename).name
    ok, evidence = audit_store.delete_gst_evidence(gstin, safe)
    if not ok:
        raise HTTPException(status_code=404, detail="Evidence record not found.")
    fpath = GST_EVIDENCE_DIR / safe
    if fpath.exists():
        try:
            fpath.unlink()
        except Exception:
            pass
    return JSONResponse({"ok": True, "evidence": evidence})


class SafeXpressEmailRequest(BaseModel):
    gstin: str
    to_email: str = ""
    cc_email: str = ""
    mark_resolved: bool = True


@app.post("/api/gstin/draft-vendor-followup-email")
def api_draft_vendor_followup_email(req: SafeXpressEmailRequest) -> JSONResponse:
    """Draft an Outlook follow-up email to the Vendor requesting GSTR-1 filing & snapshot if already filed (auto-attaches GST Follow-Up Excel)."""
    import re as _re
    import tempfile
    from vms.gst_mismatch import save_gst_followup

    data = _build_gstin_lookup_data(req.gstin)
    g = (data.get("gstin") or req.gstin or "").strip().upper()
    suppliers = data.get("suppliers") or []
    supplier_name = suppliers[0] if suppliers else "Vendor"
    contacts = data.get("vendor_master_contacts") or []
    primary = contacts[0] if contacts else {}
    contact_person = (primary.get("contact_person") or "").strip()
    to_email = (req.to_email or primary.get("email_id") or "").strip()
    cc_email = (req.cc_email or primary.get("concern_email") or "").strip()
    docs = data.get("docs") or []

    greeting = f"Dear {contact_person} ({supplier_name})," if contact_person else f"Dear {supplier_name} Team,"
    subject = f"Urgent Follow-up: GST Return (GSTR-1) Filing & Snapshot Required — {supplier_name} ({g})"

    doc_lines = []
    for idx, d in enumerate(docs, start=1):
        doc_lines.append(
            f"  {idx}. Invoice No: {d.get('invoice_no') or '—'} | Date: {d.get('invoice_date') or '—'} | "
            f"Category: {d.get('sub_category') or d.get('category') or '—'} | "
            f"Taxable: Rs. {float(d.get('taxable_value') or 0):,.2f} | GST: Rs. {float(d.get('gst_amt') or 0):,.2f}"
        )

    clean_status = _re.sub(r"\s*\(\d+\s*doc\(s\)\)", "", (data.get("return_status") or "Pending in GSTR-2B")).strip()
    body_lines = [
        greeting,
        "",
        "This is a gentle reminder regarding the following invoice(s) showing as GST Return Not Filed / Mismatch in our GSTR-2B reconciliation:",
        "",
        f"  GSTIN          : {g}",
        f"  Registered St. : {data.get('state_name') or '—'} ({data.get('state_code') or '—'})",
        f"  GSTR-2B Status : {clean_status}",
        f"  Total Taxable  : Rs. {float(data.get('total_taxable') or 0):,.2f}",
        f"  Total GST      : Rs. {float(data.get('total_gst') or 0):,.2f}",
        "",
        "Invoice Details:",
        *(doc_lines or ["  - See attached Excel notice"]),
        "",
        "Action Required:",
        "  1. If GSTR-1 is NOT filed yet, kindly file/rectify the above invoice(s) immediately so our Input Tax Credit (ITC) reflects in GSTR-2B.",
        "  2. If GSTR-1 is ALREADY filed, kindly share the GSTR-1 filed snapshot / screenshot (with ARN / filing period) for the above invoice(s) for our verification.",
        "",
        "We have attached the detailed GST Follow-Up Notice Excel sheet for your ready reference.",
        "",
        "Regards,",
        "Accounts & Finance Team",
    ]
    body_text = "\n".join(body_lines)

    # Generate Excel follow-up notice into a temp file for attachment
    safe_sup = _re.sub(r"[^A-Za-z0-9]+", "_", supplier_name).strip("_")[:35] or "Supplier"
    safe_gstin = _re.sub(r"[^A-Za-z0-9]+", "", g or "GSTIN")
    xlsx_fname = f"GST_Followup_{safe_sup}_{safe_gstin}.xlsx"
    xlsx_path = Path(tempfile.gettempdir()) / xlsx_fname
    xlsx_bytes = export_gstin_followup_excel(data)
    xlsx_path.write_bytes(xlsx_bytes)

    # Record follow-up automatically as Email/Call Sent
    followups = None
    if req.mark_resolved:
        skey = f"{supplier_name.strip().lower()}|{g}"
        followups = save_gst_followup(
            GST_FOLLOWUPS_FILE,
            supplier_key=skey,
            supplier_name=supplier_name,
            gstin=g,
            status="Email/Call Sent",
            remarks="Follow-up email sent to vendor requesting GSTR-1 filing / filed snapshot.",
        )

    attached_files: list[str] = []
    mode = "mailto"
    outlook_error = ""
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            outlook = win32com.client.Dispatch("Outlook.Application")
            mail = outlook.CreateItem(0)
            if to_email:
                mail.To = to_email
            if cc_email:
                mail.CC = cc_email
            mail.Subject = subject
            mail.Body = body_text
            if xlsx_path.exists():
                mail.Attachments.Add(str(xlsx_path.resolve()))
                attached_files.append(xlsx_fname)
            mail.Display(False)
            mode = "outlook"
        finally:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass
    except Exception as exc:
        outlook_error = str(exc)

    return JSONResponse({
        "ok": True,
        "mode": mode,
        "to_email": to_email,
        "cc_email": cc_email,
        "subject": subject,
        "body": body_text,
        "attached_count": len(attached_files),
        "attached_files": attached_files,
        "outlook_error": outlook_error,
        "followups": followups,
    })


@app.post("/api/gstin/draft-safexpress-email")
def api_draft_safexpress_email(req: SafeXpressEmailRequest) -> JSONResponse:
    """Draft an Outlook email to SafeXpress with GST return evidence attached, requesting removal from GST Mismatch."""
    from vms.gst_mismatch import save_gst_followup

    data = _build_gstin_lookup_data(req.gstin)
    g = (data.get("gstin") or req.gstin or "").strip().upper()
    suppliers = data.get("suppliers") or []
    supplier_name = suppliers[0] if suppliers else "Vendor"
    contacts = data.get("vendor_master_contacts") or []
    primary = contacts[0] if contacts else {}
    v_no = primary.get("vendor_number") or "—"
    docs = data.get("docs") or []
    evidence = data.get("evidence") or []

    subject = f"Request to Clear GST Mismatch — {supplier_name} ({g}) | GST Return Evidence Attached"

    doc_lines = []
    for idx, d in enumerate(docs, start=1):
        doc_lines.append(
            f"  {idx}. Invoice No: {d.get('invoice_no') or '—'} | Date: {d.get('invoice_date') or '—'} | "
            f"Category: {d.get('sub_category') or d.get('category') or '—'} | "
            f"Taxable: Rs. {float(d.get('taxable_value') or 0):,.2f} | GST: Rs. {float(d.get('gst_amt') or 0):,.2f}"
        )

    ev_names = [str(ev.get("filename") or ev.get("stored_filename") or "Evidence") for ev in evidence]
    ev_block = (
        "Attached Evidence File(s):\n" + "\n".join(f"  - {n}" for n in ev_names)
        if ev_names
        else "Attached Evidence: Please find the GST return filing evidence attached for your reference."
    )

    body_lines = [
        "Dear SafeXpress Team,",
        "",
        "We have received the GST Return filing evidence from the vendor below and are attaching the same for your reference:",
        "",
        f"  Vendor Name    : {supplier_name}",
        f"  Vendor Number  : {v_no}",
        f"  GSTIN          : {g}",
        f"  Registered St. : {data.get('state_name') or '—'} ({data.get('state_code') or '—'})",
        f"  Return Status  : {data.get('return_status') or '—'}",
        f"  Total Taxable  : Rs. {float(data.get('total_taxable') or 0):,.2f}",
        f"  Total GST      : Rs. {float(data.get('total_gst') or 0):,.2f}",
        "",
        "Invoice Details:",
        *(doc_lines or ["  - See attached evidence"]),
        "",
        ev_block,
        "",
        "Kindly remove this vendor from the GST Mismatch report and clear this account at the earliest.",
        "",
        "Regards,",
        "Accounts & Finance Team",
    ]
    body_text = "\n".join(body_lines)

    # Optionally mark vendor follow-up as Resolved / Corrected
    followups = None
    if req.mark_resolved:
        skey = f"{supplier_name.strip().lower()}|{g}"
        ev_label = ", ".join(ev_names) if ev_names else "GST Return evidence"
        followups = save_gst_followup(
            GST_FOLLOWUPS_FILE,
            supplier_key=skey,
            supplier_name=supplier_name,
            gstin=g,
            status="Resolved / Corrected",
            remarks=f"Mailed SafeXpress with evidence ({ev_label}) to remove from GST Mismatch & clear account.",
        )

    attached_files: list[str] = []
    mode = "mailto"
    outlook_error = ""
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            outlook = win32com.client.Dispatch("Outlook.Application")
            mail = outlook.CreateItem(0)  # olMailItem
            if req.to_email.strip():
                mail.To = req.to_email.strip()
            if req.cc_email.strip():
                mail.CC = req.cc_email.strip()
            mail.Subject = subject
            mail.Body = body_text
            for ev in evidence:
                sf = Path(str(ev.get("stored_filename") or "")).name
                if sf:
                    fpath = (GST_EVIDENCE_DIR / sf).resolve()
                    if fpath.exists():
                        mail.Attachments.Add(str(fpath))
                        attached_files.append(str(ev.get("filename") or sf))
            mail.Display(False)
            mode = "outlook"
        finally:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass
    except Exception as exc:
        outlook_error = str(exc)

    return JSONResponse({
        "ok": True,
        "mode": mode,
        "to_email": req.to_email.strip(),
        "cc_email": req.cc_email.strip(),
        "subject": subject,
        "body": body_text,
        "attached_count": len(attached_files),
        "attached_files": attached_files,
        "outlook_error": outlook_error,
        "followups": followups,
    })


class VendorGroupRequest(BaseModel):
    sx_name: str
    group_name: str = ""
    am_names: list[str]


@app.post("/api/vendor-groups/save")
def api_save_vendor_group(req: VendorGroupRequest) -> JSONResponse:
    """Group multiple Tally ledgers under one Group Name and match to a SafeXpress vendor."""
    _restore_session_if_needed()
    try:
        grp = audit_store.save_vendor_group(
            sx_name=req.sx_name,
            am_names=req.am_names,
            group_name=req.group_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sx_parsed: ParsedSource | None = _ACTIVE_SESSION.get("safexpress")
    am_parsed: ParsedSource | None = _ACTIVE_SESSION.get("assetmax") or _ACTIVE_SESSION.get("assetmax_live")
    if sx_parsed is None or am_parsed is None:
        return JSONResponse({"ok": True, "group": grp, "audit": audit_store.get_state()})

    final_res = reconcile_sources(
        sx_parsed,
        am_parsed,
        vendor_master_map=_ACTIVE_SESSION.get("vendor_master_map"),
        audit_store=audit_store,
    )
    payload = final_res.to_dict()
    payload["uploaded_at"] = _ACTIVE_SESSION.get("uploaded_at")
    payload["audit"] = audit_store.get_state()
    payload["assetmax_sections"] = split_assetmax_sections(am_parsed.records)
    _save_reconciled_cache(payload)
    return JSONResponse({"ok": True, "group": grp, **payload})


@app.delete("/api/vendor-groups/{group_key}")
def api_delete_vendor_group(group_key: str) -> JSONResponse:
    """Remove a saved Vendor Group mapping."""
    ok = audit_store.delete_vendor_group(group_key)
    if not ok:
        raise HTTPException(status_code=404, detail="Vendor group not found.")
    _ACTIVE_SESSION["reconciled_payload"] = None
    return JSONResponse({"ok": True, "audit": audit_store.get_state()})


SAVED_PM_FILE = DATA_DIR / "saved_payment_master.json"
SAVED_CF_FILE = DATA_DIR / "saved_cashflow.json"


@app.post("/api/payment-master/save")
def api_save_payment_master() -> JSONResponse:
    """Persist the currently fetched/uploaded Payment Master data to disk."""
    from vms.tally_connector import save_bank_ledger_cache

    pm_data = _ACTIVE_SESSION.get("payment_master")
    if not pm_data:
        raise HTTPException(status_code=400, detail="Fetch or upload Payment Master data first.")
    if not (pm_data.get("vouchers") or []) and SAVED_PM_FILE.exists():
        try:
            existing = json.loads(SAVED_PM_FILE.read_text(encoding="utf-8"))
            if existing.get("vouchers"):
                return JSONResponse({"ok": True, "skipped_empty": True, "saved_at": existing.get("saved_at"), "voucher_count": len(existing.get("vouchers") or [])})
        except Exception:
            pass
    payload = dict(pm_data)
    payload["saved_at"] = datetime.now(timezone.utc).isoformat()
    SAVED_PM_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SAVED_PM_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, SAVED_PM_FILE)
    save_bank_ledger_cache(payload.get("ledger_name") or "Axis Bank Ltd ( Corporate Office )", payload)
    return JSONResponse({"ok": True, "saved_at": payload["saved_at"], "voucher_count": payload.get("voucher_count", 0)})


@app.get("/api/payment-master/saved")
def api_get_saved_payment_master() -> JSONResponse:
    """Load the last explicitly saved Payment Master data."""
    if not SAVED_PM_FILE.exists():
        return JSONResponse({"has_data": False})
    try:
        data = json.loads(SAVED_PM_FILE.read_text(encoding="utf-8"))
        _ACTIVE_SESSION["payment_master"] = data
        return JSONResponse({"has_data": True, **data})
    except Exception:
        return JSONResponse({"has_data": False})


@app.post("/api/cashflow/save")
def api_save_cashflow() -> JSONResponse:
    """Persist the currently fetched Cashflow Report data to disk."""
    cf_data = _ACTIVE_SESSION.get("cashflow")
    if not cf_data:
        raise HTTPException(status_code=400, detail="Fetch Cashflow data first.")
    if not (cf_data.get("vouchers") or []) and SAVED_CF_FILE.exists():
        try:
            existing = json.loads(SAVED_CF_FILE.read_text(encoding="utf-8"))
            if existing.get("vouchers"):
                return JSONResponse({"ok": True, "skipped_empty": True, "saved_at": existing.get("saved_at"), "voucher_count": len(existing.get("vouchers") or [])})
        except Exception:
            pass
    payload = dict(cf_data)
    payload["saved_at"] = datetime.now(timezone.utc).isoformat()
    SAVED_CF_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SAVED_CF_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, SAVED_CF_FILE)
    return JSONResponse({"ok": True, "saved_at": payload["saved_at"], "voucher_count": payload.get("voucher_count", 0)})


@app.get("/api/cashflow/saved")
def api_get_saved_cashflow() -> JSONResponse:
    """Load the last explicitly saved Cashflow Report data."""
    if not SAVED_CF_FILE.exists():
        return JSONResponse({"has_data": False})
    try:
        data = json.loads(SAVED_CF_FILE.read_text(encoding="utf-8"))
        _ACTIVE_SESSION["cashflow"] = data
        return JSONResponse({"has_data": True, **data})
    except Exception:
        return JSONResponse({"has_data": False})


@app.get("/api/creditors/download")
def api_download_sundry_creditors() -> Response:
    """Download all Sundry Creditors Report sections in a presentation-ready Excel workbook."""
    _restore_session_if_needed()
    cached = _load_reconciled_cache()
    rows = (cached or {}).get("rows") or []
    sections = (cached or {}).get("assetmax_sections") or {}
    if not rows and _ACTIVE_SESSION.get("safexpress") and (_ACTIVE_SESSION.get("assetmax") or _ACTIVE_SESSION.get("assetmax_live")):
        res = reconcile_sources(
            _ACTIVE_SESSION["safexpress"],
            _ACTIVE_SESSION.get("assetmax") or _ACTIVE_SESSION["assetmax_live"],
            vendor_master_map=_ACTIVE_SESSION.get("vendor_master_map"),
            audit_store=audit_store,
        )
        rows = res.to_dict().get("rows") or []
        sections = split_assetmax_sections((_ACTIVE_SESSION.get("assetmax") or _ACTIVE_SESSION["assetmax_live"]).records)
    vm_list = list((audit_store.data.get("safexpress_vendor_master") or {}).values())
    xlsx_bytes = export_sundry_creditors_excel(rows, sections, vm_list)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="VMS_Sundry_Creditors_Report.xlsx"'},
    )


@app.get("/api/consolidated-presentation/download")
def api_download_consolidated_presentation() -> Response:
    """Download a modern boardroom-ready Consolidated Executive Presentation Excel workbook."""
    from vms.gst_mismatch import load_gst_followups, load_gst_mismatch_store

    reconcile_rows: list[dict[str, Any]] = []
    sx_parsed = _ACTIVE_SESSION.get("safexpress")
    am_parsed = _ACTIVE_SESSION.get("assetmax")
    if sx_parsed and am_parsed:
        res = reconcile_sources(
            sx_parsed,
            am_parsed,
            vendor_master_map=_ACTIVE_SESSION.get("vendor_master_map"),
            audit_store=audit_store,
        )
        reconcile_rows = [r.to_dict() for r in res.rows]

    cf_data = _ACTIVE_SESSION.get("cashflow")
    if not cf_data and SAVED_CF_FILE.exists():
        try:
            cf_data = json.loads(SAVED_CF_FILE.read_text(encoding="utf-8"))
        except Exception:
            cf_data = None

    gst_data = load_gst_mismatch_store(GST_MISMATCH_FILE)
    gst_followups = load_gst_followups(GST_FOLLOWUPS_FILE)
    vm_list = list((audit_store.data.get("safexpress_vendor_master") or {}).values())
    stmts_cnt = len(audit_store.list_vendor_statements())

    xlsx_bytes = export_consolidated_presentation_excel(
        reconcile_rows=reconcile_rows,
        cashflow_data=cf_data,
        gst_data=gst_data,
        gst_followups=gst_followups,
        vendor_master_list=vm_list,
        statements_count=stmts_cnt,
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="VMS_Consolidated_Executive_Presentation.xlsx"'},
    )


@app.get("/api/vendor-statements/download")
def api_download_vendor_statements() -> Response:
    """Download Vendor Statements directory as a formatted Excel workbook."""
    stmts = audit_store.list_vendor_statements()
    xlsx_bytes = export_vendor_statements_excel(stmts)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="VMS_Vendor_Statements.xlsx"'},
    )


class FixedDepositPayload(BaseModel):
    company_name: str
    bank_name: str
    branch: str = ""
    fd_number: str = ""
    fd_type: str = "Cumulative"
    principal_amount: float = 0.0
    interest_rate: float = 0.0
    start_date: str = ""
    maturity_date: str = ""
    maturity_amount: float | None = None
    tds_deducted: float = 0.0
    status: str = "Active"
    lien_or_purpose: str = ""
    remarks: str = ""
    scan_filename: str = ""
    scan_stored_name: str = ""
    scan_url: str = ""
    financial_year: str = ""
    cid: str = ""
    rate_source: str = ""


@app.get("/api/fds")
def api_list_fds() -> JSONResponse:
    return JSONResponse(fd_store.list_fds())


@app.post("/api/fds")
def api_add_fd(payload: FixedDepositPayload) -> JSONResponse:
    try:
        created = fd_store.add_fd(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse({"ok": True, "fd": created, **fd_store.list_fds()})


@app.put("/api/fds/{fd_id}")
def api_update_fd(fd_id: str, payload: FixedDepositPayload) -> JSONResponse:
    updated = fd_store.update_fd(fd_id, payload.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Fixed Deposit not found.")
    return JSONResponse({"ok": True, "fd": updated, **fd_store.list_fds()})


@app.delete("/api/fds/{fd_id}")
def api_delete_fd(fd_id: str) -> JSONResponse:
    ok = fd_store.delete_fd(fd_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Fixed Deposit not found.")
    return JSONResponse({"ok": True, **fd_store.list_fds()})


@app.post("/api/fds/upload")
async def api_upload_fds_excel(
    file: UploadFile | None = File(None),
    files: list[UploadFile] | None = File(None),
) -> JSONResponse:
    """Upload one or multiple yearly Fixed Deposit workbooks (.xlsx, .xlsm, .xls, .csv) and auto-calculate interest rates."""
    upload_list: list[UploadFile] = []
    if file is not None:
        upload_list.append(file)
    if files:
        upload_list.extend(files)
    if not upload_list:
        raise HTTPException(status_code=400, detail="Please select at least one FD Excel/CSV file.")

    allowed_exts = (".xlsx", ".xlsm", ".xls", ".csv")
    agg_imported: list[str] = []
    agg_skipped: list[str] = []
    agg_created_cos: list[str] = []
    total_added = 0
    total_updated = 0
    total_processed = 0
    total_rates = 0
    file_names: list[str] = []
    last_result: dict[str, Any] = {}

    for uf in upload_list:
        fname = uf.filename or ""
        if not fname.lower().endswith(allowed_exts):
            raise HTTPException(
                status_code=400,
                detail=f'"{fname}" is not supported. Allowed formats: .xlsx, .xlsm, .xls, .csv',
            )
        content = await uf.read()
        try:
            res = fd_store.import_from_excel(content, filename=fname)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"{fname}: {exc}") from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to parse {fname}: {exc}") from exc
        sm = res.get("import_summary") or {}
        file_names.append(fname)
        agg_imported.extend(sm.get("sheets_imported") or [])
        agg_skipped.extend(sm.get("sheets_skipped") or [])
        agg_created_cos.extend(sm.get("companies_created") or [])
        total_added += int(sm.get("added") or 0)
        total_updated += int(sm.get("updated") or 0)
        total_processed += int(sm.get("total_processed") or 0)
        total_rates += int(sm.get("rates_calculated") or 0)
        last_result = res

    last_result["import_summary"] = {
        "filename": ", ".join(file_names),
        "files_count": len(file_names),
        "sheets_imported": agg_imported,
        "sheets_skipped": agg_skipped,
        "added": total_added,
        "updated": total_updated,
        "total_processed": total_processed,
        "rates_calculated": total_rates,
        "companies_created": sorted(set(agg_created_cos)),
        "companies_total": len(last_result.get("companies") or []),
    }
    return JSONResponse({"ok": True, **last_result})


FD_SCANS_DIR = DATA_DIR / "fd_scans"


def _save_fd_scan_file(raw_name: str, content: bytes) -> tuple[str, str, str]:
    import uuid as _uuid

    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name or "fd_scan.pdf").strip("_") or "fd_scan.pdf"
    ext = Path(safe_name).suffix.lower()
    if ext not in {".pdf", ".png", ".jpg", ".jpeg", ".webp"}:
        raise ValueError("Allowed scan formats: PDF, PNG, JPG, JPEG, WebP.")
    FD_SCANS_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"{_uuid.uuid4().hex[:12]}_{safe_name}"
    (FD_SCANS_DIR / stored_name).write_bytes(content)
    return raw_name or safe_name, stored_name, f"/api/fds/scan/{stored_name}"


@app.post("/api/fds/scan-extract")
async def api_scan_extract_fd(file: UploadFile = File(...)) -> JSONResponse:
    """Store a bank FD scanned copy (PDF/Image) and auto-extract figures using Gemini AI."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        orig_name, stored_name, scan_url = _save_fd_scan_file(file.filename or "fd_scan.pdf", content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    extracted, mode = extract_fd_from_scan(content, orig_name)
    return JSONResponse({
        "ok": True,
        "scan_filename": orig_name,
        "scan_stored_name": stored_name,
        "scan_url": scan_url,
        "extracted": extracted,
        "extractor_mode": mode,
    })


@app.post("/api/fds/{fd_id}/scan")
async def api_attach_fd_scan(
    fd_id: str,
    file: UploadFile = File(...),
    auto_fill: bool = Form(True),
) -> JSONResponse:
    """Attach/replace a scanned copy on an existing FD record and optionally auto-fill extracted figures."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        orig_name, stored_name, scan_url = _save_fd_scan_file(file.filename or "fd_scan.pdf", content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    update_payload: dict[str, Any] = {
        "scan_filename": orig_name,
        "scan_stored_name": stored_name,
        "scan_url": scan_url,
    }
    mode = "Stored Only"
    extracted: dict[str, Any] | None = None
    if auto_fill:
        extracted, mode = extract_fd_from_scan(content, orig_name)
        for k in ("cid", "branch", "fd_number", "start_date", "maturity_date", "lien_or_purpose"):
            if extracted.get(k):
                update_payload[k] = extracted[k]
        for nk in ("principal_amount", "interest_rate", "tds_deducted"):
            if float(extracted.get(nk) or 0.0) > 0:
                update_payload[nk] = float(extracted[nk])
                if nk == "interest_rate":
                    update_payload["rate_source"] = mode
        if extracted.get("maturity_amount") and float(extracted["maturity_amount"]) > 0:
            update_payload["maturity_amount"] = float(extracted["maturity_amount"])

    updated = fd_store.update_fd(fd_id, update_payload)
    if not updated:
        raise HTTPException(status_code=404, detail="Fixed Deposit not found.")
    return JSONResponse({
        "ok": True,
        "fd": updated,
        "extractor_mode": mode,
        "extracted": extracted,
        **fd_store.list_fds(),
    })


@app.get("/api/fds/scan/{stored_filename}")
def api_get_fd_scan(stored_filename: str) -> Response:
    """View or download a stored bank FD scan copy."""
    safe = Path(stored_filename).name
    fpath = FD_SCANS_DIR / safe
    if not fpath.exists() or not fpath.is_file():
        raise HTTPException(status_code=404, detail="FD scan file not found.")
    return FileResponse(path=str(fpath), filename=safe)


@app.delete("/api/fds/{fd_id}/scan")
def api_delete_fd_scan(fd_id: str) -> JSONResponse:
    """Detach scan copy reference from an FD record."""
    updated = fd_store.update_fd(fd_id, {"scan_filename": "", "scan_stored_name": "", "scan_url": ""})
    if not updated:
        raise HTTPException(status_code=404, detail="Fixed Deposit not found.")
    return JSONResponse({"ok": True, **fd_store.list_fds()})


@app.get("/api/fds/download")
def api_download_fds_excel(company: str = "all", fy: str = "all") -> Response:
    data = fd_store.list_fds()
    if company and company != "all":
        data["fds"] = [x for x in data["fds"] if (x.get("company_name") or "") == company]
    if fy and fy != "all":
        data["fds"] = [x for x in data["fds"] if (x.get("financial_year") or "") == fy]
    xlsx_bytes = export_fixed_deposits_excel(data)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="VMS_Fixed_Deposits_Report.xlsx"'},
    )


@app.get("/api/fds/download-pdf")
def api_download_fds_pdf(company: str = "all", fy: str = "all") -> Response:
    pdf_bytes = export_fixed_deposits_pdf(fd_store.list_fds(), company_filter=company, fy_filter=fy)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="VMS_Fixed_Deposits_Report.pdf"'},
    )


# ---------------------------------------------------------------------------
# GST Reco - Group Companies (TallyPrime vs GSTR-1 vs GSTR-3B Statutory Audit)
# ---------------------------------------------------------------------------

class GstRecoGroupPayload(BaseModel):
    reco_id: str = ""
    company_name: str
    gstin: str = ""
    period: str
    tally: dict[str, Any] = {}
    gstr1: dict[str, Any] = {}
    gstr3b: dict[str, Any] = {}


def _all_group_companies() -> list[str]:
    seen: dict[str, str] = {}
    sources: list[str] = []
    sources.extend(fd_store.list_fds().get("companies") or [])
    sources.extend(gst_login_store.list_all().get("companies") or [])
    sources.extend(gst_reco_group_store.list_all().get("companies") or [])
    for c in sources:
        cl = re.sub(r"\s+", " ", str(c or "").strip())
        if cl and cl.lower() not in seen:
            seen[cl.lower()] = cl
    return sorted(seen.values(), key=lambda s: s.lower())


@app.get("/api/gst-reco-group")
def api_list_gst_reco_group() -> JSONResponse:
    return JSONResponse(gst_reco_group_store.list_all(extra_companies=_all_group_companies()))


@app.post("/api/gst-reco-group/upload")
async def api_upload_gst_reco_doc(
    doc_type: str = Form(...),
    file: UploadFile = File(...),
) -> JSONResponse:
    """Upload & parse Tally Duties & Taxes, GSTR-1, or GSTR-3B (.json, .xlsx, .xls, .csv, .pdf, image)."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        parsed, mode = parse_gst_document(content, file.filename or "upload.xlsx", doc_type.strip().lower())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse {file.filename}: {exc}") from exc
    return JSONResponse({"ok": True, "doc_type": doc_type, "data": parsed, "mode": mode})


@app.post("/api/gst-reco-group/save")
def api_save_gst_reco_group(payload: GstRecoGroupPayload) -> JSONResponse:
    try:
        rec = gst_reco_group_store.upsert(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    fd_companies = fd_store.list_fds().get("companies") or []
    return JSONResponse({"ok": True, "record": rec, **gst_reco_group_store.list_all(extra_companies=fd_companies)})


@app.delete("/api/gst-reco-group/{reco_id}")
def api_delete_gst_reco_group(reco_id: str) -> JSONResponse:
    ok = gst_reco_group_store.delete(reco_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Reconciliation record not found.")
    fd_companies = fd_store.list_fds().get("companies") or []
    return JSONResponse({"ok": True, **gst_reco_group_store.list_all(extra_companies=fd_companies)})


@app.get("/api/gst-reco-group/{reco_id}/download")
def api_download_gst_reco_excel(reco_id: str) -> Response:
    rec = gst_reco_group_store.get(reco_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Reconciliation record not found.")
    xlsx_bytes = export_gst_reco_excel(rec)
    safe_co = re.sub(r"[^A-Za-z0-9_-]+", "_", rec.get("company_name") or "Company")[:30]
    safe_per = re.sub(r"[^A-Za-z0-9_-]+", "_", rec.get("period") or "Period")[:16]
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="GST_Reco_{safe_co}_{safe_per}.xlsx"'},
    )


class GstRecoMonthlyPayload(BaseModel):
    company_name: str
    fy: str = "2026-27"
    gstin: str = ""
    book_rows: list[dict[str, Any]] = []
    portal_rows: list[dict[str, Any]] = []
    input_rows: list[dict[str, Any]] = []
    itc_invoices: list[dict[str, Any]] = []


@app.get("/api/gst-reco-monthly")
def api_get_gst_reco_monthly(company: str = "", fy: str = "2026-27") -> JSONResponse:
    meta = gst_reco_monthly_store.list_companies_and_keys(extra_companies=_all_group_companies())
    target_co = company.strip() or (meta["companies"][0] if meta["companies"] else "")
    rec = gst_reco_monthly_store.get(target_co, fy) if target_co else None
    return JSONResponse({**meta, "active": rec})


@app.post("/api/gst-reco-monthly/save")
def api_save_gst_reco_monthly(payload: GstRecoMonthlyPayload) -> JSONResponse:
    try:
        rec = gst_reco_monthly_store.upsert(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    meta = gst_reco_monthly_store.list_companies_and_keys(extra_companies=_all_group_companies())
    return JSONResponse({"ok": True, **meta, "active": rec})


@app.post("/api/gst-reco-monthly/upload")
async def api_upload_gst_reco_monthly(
    file: UploadFile = File(...),
    company: str = Form(""),
    fy: str = Form("2026-27"),
) -> JSONResponse:
    """Upload a GST-RECO Excel workbook (.xlsx/.xls/.csv) to auto-fill OUTPUT, INPUT & ITC Invoices."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        res = gst_reco_monthly_store.import_from_excel(content, file.filename or "gst_reco.xlsx", company=company, fy=fy)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse Excel: {exc}") from exc
    meta = gst_reco_monthly_store.list_companies_and_keys(extra_companies=_all_group_companies())
    return JSONResponse({"ok": True, **meta, "active": res["record"], "parsed_counts": res["parsed_counts"]})


@app.get("/api/gst-reco-monthly/download")
def api_download_gst_reco_monthly_excel(company: str = "", fy: str = "2026-27") -> Response:
    rec = gst_reco_monthly_store.get(company, fy)
    xlsx_bytes = export_gst_reco_monthly_excel(rec)
    safe_co = re.sub(r"[^A-Za-z0-9_-]+", "_", company or "Company")[:30]
    safe_fy = re.sub(r"[^A-Za-z0-9_-]+", "_", fy or "FY")[:16]
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="GST_RECO_{safe_co}_FY_{safe_fy}.xlsx"'},
    )


class GstLoginPayload(BaseModel):
    login_id: str = ""
    company_name: str
    state: str = ""
    gstin: str = ""
    gst_username: str = ""
    gst_password: str = ""
    remarks: str = ""


@app.get("/api/ai/status")
def api_ai_status() -> JSONResponse:
    """Report live Gemini AI integration status across all VMS modules."""
    configured = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    return JSONResponse({
        "ok": True,
        "provider": "Google Gemini",
        "model": "gemini-2.5-flash",
        "configured": configured,
        "sections": [
            {"section": "Vendor Reconciliation (SafeXpress vs Assetmax)", "capability": "AI fuzzy vendor name matching & confidence scoring (0–100%)", "mode": "Built-in AI"},
            {"section": "Fixed Deposit (FD)", "capability": "Scan FD Copy (AI) — extracts Company, Bank, FD No., Principal, Rate %, Dates, Maturity, TDS", "mode": "Gemini Vision + PDF Fallback"},
            {"section": "GST Reco — OUTPUT / INPUT / ITC Invoices", "capability": "Upload / AI Fill — extracts monthly Book & Portal tables + ITC invoice register", "mode": "Gemini Vision + Excel Parser"},
            {"section": "GST Reco — Statutory 3-Way Audit", "capability": "Extracts Tally Duties & Taxes, GSTR-1, GSTR-3B (3.1, 4, 6.1) + exact JV fixes", "mode": "Gemini Vision + Portal JSON"},
            {"section": "GST Reco — GST Logins Vault", "capability": "Upload Excel / AI — extracts Company, State, GSTIN, Login ID, Password, Remarks", "mode": "Gemini Vision + Excel Parser"},
            {"section": "GST Mismatch & Vendor Statements", "capability": "Smart format detection, Excel/CSV/PDF parsing & reconciliation", "mode": "Smart Parser"},
        ],
    })


@app.get("/api/gst-logins")
def api_list_gst_logins() -> JSONResponse:
    return JSONResponse(gst_login_store.list_all())


@app.post("/api/gst-logins")
def api_save_gst_login(payload: GstLoginPayload) -> JSONResponse:
    try:
        rec = gst_login_store.upsert(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse({"ok": True, "record": rec, **gst_login_store.list_all()})


@app.post("/api/gst-logins/upload")
async def api_upload_gst_logins(file: UploadFile = File(...)) -> JSONResponse:
    """Import GST Portal Logins & Passwords from Excel (.xlsx/.xls) or CSV."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        data = gst_login_store.import_from_excel(content, file.filename or "logins.xlsx")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse Excel: {exc}") from exc
    return JSONResponse({"ok": True, **data})


@app.delete("/api/gst-logins/{login_id}")
def api_delete_gst_login(login_id: str) -> JSONResponse:
    ok = gst_login_store.delete(login_id)
    if not ok:
        raise HTTPException(status_code=404, detail="GST login entry not found.")
    return JSONResponse({"ok": True, **gst_login_store.list_all()})


# ---------------------------------------------------------------------------
# TDS of Group Companies (Master Data, AI Upload & Excel Export)
# ---------------------------------------------------------------------------

class TdsGroupPayload(BaseModel):
    company_name: str
    deductee_name: str
    pan: str = "NA"
    amount_credited: float = 0.0
    date_credited: str = ""
    month: str = ""
    payment_code: str = ""
    nature: str = ""
    tds_rate: str = ""
    tds_amount: float = 0.0
    section_code: str = ""


@app.get("/api/tds-group")
def api_list_tds_group() -> JSONResponse:
    return JSONResponse(tds_group_store.list_all(extra_companies=_all_group_companies()))


@app.post("/api/tds-group")
def api_add_tds_group(payload: TdsGroupPayload) -> JSONResponse:
    try:
        rec = tds_group_store.add(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse({"ok": True, "record": rec, **tds_group_store.list_all(extra_companies=_all_group_companies())})


@app.put("/api/tds-group/{tds_id}")
def api_update_tds_group(tds_id: str, payload: TdsGroupPayload) -> JSONResponse:
    try:
        rec = tds_group_store.update(tds_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not rec:
        raise HTTPException(status_code=404, detail="TDS entry not found.")
    return JSONResponse({"ok": True, "record": rec, **tds_group_store.list_all(extra_companies=_all_group_companies())})


class TdsClearPayload(BaseModel):
    ids: list[str] = []
    clear_all: bool = False


@app.post("/api/tds-group/clear")
def api_clear_tds_group(payload: TdsClearPayload) -> JSONResponse:
    removed = tds_group_store.delete_many(tds_ids=payload.ids, clear_all=payload.clear_all)
    return JSONResponse({"ok": True, "removed": removed, **tds_group_store.list_all(extra_companies=_all_group_companies())})


@app.delete("/api/tds-group/{tds_id}")
def api_delete_tds_group(tds_id: str) -> JSONResponse:
    ok = tds_group_store.delete(tds_id)
    if not ok:
        raise HTTPException(status_code=404, detail="TDS entry not found.")
    return JSONResponse({"ok": True, **tds_group_store.list_all(extra_companies=_all_group_companies())})


@app.post("/api/tds-group/upload")
async def api_upload_tds_group(file: UploadFile = File(...), replace: bool = Form(False)) -> JSONResponse:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        data = tds_group_store.import_from_file(content, file.filename or "tds.xlsx", replace=replace)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse TDS file: {exc}") from exc
    return JSONResponse({"ok": True, **data})


class TdsSuggestPayload(BaseModel):
    deductee_name: str = ""
    pan: str = ""
    nature: str = ""
    payment_code: str = ""
    section_code: str = ""
    use_ai: bool = True


@app.post("/api/tds-group/ai-suggest")
def api_suggest_tds_group(payload: TdsSuggestPayload) -> JSONResponse:
    res = suggest_tds_classification(
        deductee_name=payload.deductee_name,
        pan=payload.pan,
        nature=payload.nature,
        payment_code=payload.payment_code,
        section_code=payload.section_code,
        existing_records=tds_group_store.items,
        use_ai=payload.use_ai,
    )
    return JSONResponse(res)


@app.get("/api/tds-group/download-format")
def api_download_tds_group_format_excel(company: str = "all", month: str = "all", section: str = "all") -> Response:
    recs = tds_group_store.items
    if company and company != "all":
        recs = [x for x in recs if (x.get("company_name") or "") == company]
    if month and month != "all":
        recs = [x for x in recs if (x.get("month") or "") == month]
    if section and section != "all":
        recs = [x for x in recs if (x.get("section_code") or "") == section]
    xlsx_bytes = export_tds_group_format_excel(recs)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="VMS_TDS_Monthly_Yearly_Format.xlsx"'},
    )


@app.get("/api/tds-group/download")
def api_download_tds_group_excel(company: str = "all", month: str = "all", section: str = "all") -> Response:
    recs = tds_group_store.items
    if company and company != "all":
        recs = [x for x in recs if (x.get("company_name") or "") == company]
    if month and month != "all":
        recs = [x for x in recs if (x.get("month") or "") == month]
    if section and section != "all":
        recs = [x for x in recs if (x.get("section_code") or "") == section]
    xlsx_bytes = export_tds_group_excel(recs)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="VMS_TDS_Group_Companies.xlsx"'},
    )
