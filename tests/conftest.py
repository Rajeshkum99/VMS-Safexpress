"""Isolate pytest from the live VMS `data/` directory so tests never overwrite user data."""
from __future__ import annotations

import shutil
import pytest


@pytest.fixture(autouse=True, scope="session")
def _isolate_test_data_dir(tmp_path_factory):
    import app as vms_app
    import vms.tally_connector as tc
    import vms.report_store as rs

    tmp_data = tmp_path_factory.mktemp("vms_test_data")
    orig_data_dir = vms_app.DATA_DIR
    orig_session_file = getattr(vms_app, "SESSION_FILE", None)
    orig_session_result_file = getattr(vms_app, "SESSION_RESULT_FILE", None)
    orig_saved_pm = getattr(vms_app, "SAVED_PM_FILE", None)
    orig_saved_cf = getattr(vms_app, "SAVED_CF_FILE", None)
    orig_cf_hist = getattr(vms_app, "CASHFLOW_HISTORY_DIR", None)
    orig_tc_cache = getattr(tc, "CACHE_DIR", None)
    orig_rs_dir = getattr(rs, "REPORTS_DIR", None)
    orig_audit_path = vms_app.audit_store.path

    vms_app.DATA_DIR = tmp_data
    if orig_session_file is not None:
        vms_app.SESSION_FILE = tmp_data / "last_session.json"
    if orig_session_result_file is not None:
        vms_app.SESSION_RESULT_FILE = tmp_data / "last_session_reconciled.json"
    vms_app.SAVED_PM_FILE = tmp_data / "saved_payment_master.json"
    vms_app.SAVED_CF_FILE = tmp_data / "saved_cashflow.json"
    if orig_cf_hist is not None:
        vms_app.CASHFLOW_HISTORY_DIR = tmp_data / "cashflow_history"
    if orig_tc_cache is not None:
        tc.CACHE_DIR = tmp_data / "tally_cache"
    if orig_rs_dir is not None:
        rs.REPORTS_DIR = tmp_data / "reports"
    vms_app.audit_store.path = tmp_data / "audit_store.json"

    try:
        yield tmp_data
    finally:
        vms_app.DATA_DIR = orig_data_dir
        if orig_session_file is not None:
            vms_app.SESSION_FILE = orig_session_file
        if orig_session_result_file is not None:
            vms_app.SESSION_RESULT_FILE = orig_session_result_file
        if orig_saved_pm is not None:
            vms_app.SAVED_PM_FILE = orig_saved_pm
        if orig_saved_cf is not None:
            vms_app.SAVED_CF_FILE = orig_saved_cf
        if orig_cf_hist is not None:
            vms_app.CASHFLOW_HISTORY_DIR = orig_cf_hist
        if orig_tc_cache is not None:
            tc.CACHE_DIR = orig_tc_cache
        if orig_rs_dir is not None:
            rs.REPORTS_DIR = orig_rs_dir
        vms_app.audit_store.path = orig_audit_path
        shutil.rmtree(tmp_data, ignore_errors=True)
