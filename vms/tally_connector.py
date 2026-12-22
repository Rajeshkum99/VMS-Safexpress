"""Direct XML/HTTP connector for TallyPrime Gateway (default http://localhost:9000)."""

from __future__ import annotations

from datetime import datetime
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from vms.parser import ParsedRecord, ParsedSource, parse_amount


_TALLY_CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "tally_cache"


def _cache_file(category: str, key: str) -> Path:
    _TALLY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
    return _TALLY_CACHE_DIR / f"{category}_{digest}.json"


def _save_tally_cache(category: str, key: str, payload: dict[str, Any]) -> None:
    try:
        data = dict(payload)
        data["cache_saved_at"] = datetime.now().isoformat(timespec="seconds")
        _cache_file(category, key).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        (_TALLY_CACHE_DIR / f"{category}_latest.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def _load_tally_cache(category: str, key: str, allow_latest: bool = True) -> dict[str, Any] | None:
    try:
        path = _cache_file(category, key)
        if not path.exists() and allow_latest:
            path = _TALLY_CACHE_DIR / f"{category}_latest.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data["cached"] = True
            return data
    except Exception:
        pass
    return None


def _parse_voucher_iso_date(date_str: str) -> str:
    s = str(date_str or "").strip()
    if not s:
        return ""
    for fmt in ("%d-%b-%y", "%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _filter_vouchers_by_dates(
    vouchers: list[dict[str, Any]], from_date: str, to_date: str
) -> list[dict[str, Any]]:
    if not from_date and not to_date:
        return vouchers
    out = []
    for v in vouchers:
        iso = _parse_voucher_iso_date(v.get("date") or "")
        if not iso:
            out.append(v)
            continue
        if from_date and iso < from_date:
            continue
        if to_date and iso > to_date:
            continue
        out.append(v)
    return out


def save_bank_ledger_cache(ledger_name: str, bank_data: dict[str, Any]) -> None:
    """Persist a bank ledger payload to local offline Tally cache."""
    if bank_data and bank_data.get("vouchers"):
        _save_tally_cache("bank_ledger", f"{ledger_name}||", bank_data)


_RESOLVED_TALLY_URLS: dict[str, str] = {}


def _tally_post(tally_url: str, content: bytes, timeout: float = 15.0) -> httpx.Response:
    """POST XML to TallyPrime with automatic IPv4 <-> IPv6 ([::1]) fallback and URL caching."""
    headers = {"Content-Type": "application/xml"}
    effective_url = _RESOLVED_TALLY_URLS.get(tally_url, tally_url)
    try:
        return httpx.post(effective_url, content=content, headers=headers, timeout=timeout)
    except httpx.ConnectError:
        alt_urls: list[str] = []
        if "127.0.0.1" in tally_url:
            alt_urls.append(tally_url.replace("127.0.0.1", "[::1]"))
            alt_urls.append(tally_url.replace("127.0.0.1", "localhost"))
        elif "localhost" in tally_url:
            alt_urls.append(tally_url.replace("localhost", "[::1]"))
            alt_urls.append(tally_url.replace("localhost", "127.0.0.1"))
        elif "[::1]" in tally_url:
            alt_urls.append(tally_url.replace("[::1]", "127.0.0.1"))
        last_exc: Exception | None = None
        for alt in alt_urls:
            try:
                resp = httpx.post(alt, content=content, headers=headers, timeout=timeout)
                _RESOLVED_TALLY_URLS[tally_url] = alt
                return resp
            except httpx.ConnectError as exc:
                last_exc = exc
        if last_exc:
            raise last_exc
        raise

TALLY_COMPANIES_XML = """<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>List of Companies</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="List of Companies" ISMODIFY="No">
            <TYPE>Company</TYPE>
            <FETCH>NAME</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""


def _build_sundry_creditors_xml(company_name: str = "", from_date: str = "", to_date: str = "") -> str:
    company_tag = f"<SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY>" if company_name else ""
    f_xml = _tally_xml_date(from_date)
    t_xml = _tally_xml_date(to_date)
    cur_tag = f"<SVCURRENTDATE>{t_xml or f_xml}</SVCURRENTDATE>" if (t_xml or f_xml) else ""
    from_tag = f"<SVFROMDATE>{f_xml}</SVFROMDATE>" if f_xml else ""
    to_tag = f"<SVTODATE>{t_xml}</SVTODATE>" if t_xml else ""
    return f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>VMS Sundry Creditors</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        {company_tag}
        {cur_tag}
        {from_tag}
        {to_tag}
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="VMS Sundry Creditors" ISMODIFY="No">
            <TYPE>Ledger</TYPE>
            <CHILDOF>$$GroupSundryCreditors</CHILDOF>
            <BELONGSTO>Yes</BELONGSTO>
            <FETCH>NAME, PARENT, CLOSINGBALANCE, OPENINGBALANCE</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""


def _clean_xml_text(raw_bytes: bytes) -> str:
    if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw_bytes.decode("utf-16", errors="replace")
    else:
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw_bytes.decode("utf-8", errors="replace")
    # Strip invalid XML 1.0 control characters and numeric character references
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", text)
    text = re.sub(r"&#(?:[0-8]|1[12]|1[4-9]|2[0-9]|3[01]|x0?[0-8bcdefBCDEF]|x1[0-9a-fA-F]);", "", text)
    return text


def parse_tally_creditors_xml(xml_text: str, source_label: str = "TallyPrime_Live") -> ParsedSource:
    """Parse TallyPrime XML response into a standardized ParsedSource."""
    root = ET.fromstring(xml_text)
    records: list[ParsedRecord] = []

    ledgers = root.findall(".//LEDGER")
    for idx, led in enumerate(ledgers, start=1):
        name = (led.attrib.get("NAME") or "").strip()
        if not name:
            name_el = led.find("NAME")
            if name_el is not None and name_el.text:
                name = name_el.text.strip()
        if not name:
            continue

        cb_el = led.find("CLOSINGBALANCE")
        raw_cb = cb_el.text.strip() if (cb_el is not None and cb_el.text) else ""
        amt_val, raw_amt, amt_invalid = parse_amount(raw_cb)
        if raw_cb == "":
            # Blank closing balance in Tally means 0.00
            amt_val = 0.0
            raw_amt = "0.00"
            amt_invalid = False
        elif amt_val is not None and amt_val != 0.0:
            # TallyPrime XML exports Dr as negative and Cr as positive;
            # flip sign so Dr is positive (+) and Cr is negative (-).
            amt_val = -amt_val

        records.append(
            ParsedRecord(
                row_index=idx,
                vendor_number=None,
                vendor_name=name,
                amount=amt_val,
                raw_amount=raw_amt,
                amount_invalid=amt_invalid,
            )
        )

    return ParsedSource(
        source_name="Assetmax",
        filename=source_label,
        sheet_name="TallyPrime XML",
        available_sheets=["TallyPrime XML"],
        columns=["VENDOR_NAME", "Closing Balance"],
        mapping={"vendor_number": None, "vendor_name": "VENDOR_NAME", "total_amount": "Closing Balance"},
        records=records,
        validation={
            "file_type": "TALLY_XML",
            "required_columns_ok": True,
            "record_count": len(records),
            "blank_records": 0,
            "duplicate_vendors": 0,
            "missing_balances": 0,
            "invalid_numerical_values": sum(1 for r in records if r.amount_invalid),
            "status": "Valid",
        },
    )


def test_tally_connection(tally_url: str = "http://localhost:9000") -> dict[str, Any]:
    """Check if TallyPrime XML/HTTP server is reachable and list open companies."""
    try:
        resp = _tally_post(
            tally_url,
            content=TALLY_COMPANIES_XML.encode("utf-8"),
            timeout=4.0,
        )
        resp.raise_for_status()
        text = _clean_xml_text(resp.content)
        root = ET.fromstring(text)
        companies = []
        for comp in root.findall(".//COMPANY"):
            cname = (comp.attrib.get("NAME") or "").strip()
            if not cname:
                n_el = comp.find("NAME")
                if n_el is not None and n_el.text:
                    cname = n_el.text.strip()
            if cname:
                companies.append(cname)
        return {"connected": True, "url": tally_url, "companies": companies}
    except Exception as exc:
        return {
            "connected": False,
            "url": tally_url,
            "companies": [],
            "error": str(exc),
        }


def fetch_tally_sundry_creditors(
    tally_url: str = "http://localhost:9000",
    company_name: str = "",
    to_date: str = "",
    from_date: str = "",
) -> ParsedSource:
    """Fetch Sundry Creditors ledgers and Closing Balances directly from TallyPrime (with offline cache fallback)."""
    cache_key = f"{from_date}|{to_date}"
    xml_req = _build_sundry_creditors_xml(company_name=company_name, from_date=from_date, to_date=to_date)
    try:
        resp = _tally_post(
            tally_url,
            content=xml_req.encode("utf-8"),
            timeout=15.0,
        )
        resp.raise_for_status()
        text = _clean_xml_text(resp.content)
        period_lbl = f" [{from_date or '...'} to {to_date or '...'}]" if (from_date or to_date) else ""
        parsed = parse_tally_creditors_xml(text, source_label=f"TallyPrime ({company_name or 'Active Company'}){period_lbl}")
        if not parsed.records:
            raise ValueError(
                "Connected to TallyPrime, but 0 Sundry Creditors ledgers were returned. "
                "Verify a company is open in TallyPrime or check the company name."
            )
        _save_tally_cache(
            "sundry_creditors",
            cache_key,
            asdict(parsed),
        )
        return parsed
    except Exception as exc:
        cached = _load_tally_cache("sundry_creditors", cache_key, allow_latest=True)
        if cached and cached.get("records"):
            recs = [ParsedRecord(**r) for r in cached["records"]]
            return ParsedSource(
                source_name=cached.get("source_name") or "Assetmax",
                filename=f"{cached.get('filename') or 'TallyPrime'} [Offline Cache]",
                sheet_name=cached.get("sheet_name"),
                available_sheets=cached.get("available_sheets") or [],
                columns=cached.get("columns") or [],
                mapping=cached.get("mapping") or {},
                records=recs,
                skipped_summary_rows=cached.get("skipped_summary_rows") or [],
                reported_grand_total=cached.get("reported_grand_total"),
                header_row_index=int(cached.get("header_row_index") or 0),
                validation=cached.get("validation") or {"status": "Valid", "record_count": len(recs)},
            )
        raise ValueError(
            f"Could not connect to TallyPrime at {tally_url}. "
            "Make sure TallyPrime is open and XML/ODBC Server is enabled on port 9000 "
            "(F1: Help -> Settings -> Connectivity -> Client/Server Configuration)."
        ) from exc
    return parsed


def _tally_xml_date(val: str) -> str:
    """Convert YYYY-MM-DD or YYYYMMDD to Tally XML YYYYMMDD string."""
    s = (val or "").strip()
    if not s:
        return ""
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s.replace("-", "")
    return s


_TALLY_MONTH_MAP = {
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
}


def _parse_ledger_vouchers_xml(xml_content: bytes) -> list[dict[str, Any]]:
    text = _clean_xml_text(xml_content)
    root = ET.fromstring(text)
    vouchers: list[dict[str, Any]] = []
    dates = [el.text.strip() if el.text else "" for el in root.findall(".//DSPVCHDATE")]
    vtypes = [el.text.strip() if el.text else "" for el in root.findall(".//DSPVCHTYPE")]
    accounts = [el.text.strip() if el.text else "" for el in root.findall(".//DSPVCHLEDACCOUNT")]
    dr_amts = [abs(v) if (v := parse_amount(el.text)[0]) is not None else None for el in root.findall(".//DSPVCHDRAMT")]
    cr_amts = [abs(v) if (v := parse_amount(el.text)[0]) is not None else None for el in root.findall(".//DSPVCHCRAMT")]

    for i in range(max(len(dates), len(accounts), len(dr_amts), len(cr_amts))):
        vouchers.append(
            {
                "date": dates[i] if i < len(dates) else "",
                "voucher_type": vtypes[i] if i < len(vtypes) else "",
                "particulars": accounts[i] if i < len(accounts) else "",
                "debit": dr_amts[i] if i < len(dr_amts) else None,
                "credit": cr_amts[i] if i < len(cr_amts) else None,
            }
        )
    return vouchers


def _query_tally_ledger_vouchers_period(
    escaped_name: str,
    tally_url: str,
    company_tag: str,
    from_xml: str = "",
    to_xml: str = "",
) -> list[dict[str, Any]]:
    from_tag = f"<SVFROMDATE>{from_xml}</SVFROMDATE>" if from_xml else ""
    to_tag = f"<SVTODATE>{to_xml}</SVTODATE>" if to_xml else ""
    cur_tag = f"<SVCURRENTDATE>{to_xml}</SVCURRENTDATE>" if to_xml else ""
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Ledger Vouchers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <LEDGERNAME>{escaped_name}</LEDGERNAME>
        {company_tag}
        {cur_tag}
        {from_tag}
        {to_tag}
      </STATICVARIABLES>
    </DESC>
  </BODY>
</ENVELOPE>"""
    resp = _tally_post(
        tally_url,
        content=xml_req.encode("utf-8"),
        timeout=15.0,
    )
    resp.raise_for_status()
    return _parse_ledger_vouchers_xml(resp.content)


def fetch_tally_vendor_vouchers(
    ledger_name: str,
    tally_url: str = "http://127.0.0.1:9000",
    company_name: str = "",
    from_date: str = "",
    to_date: str = "",
) -> dict[str, Any]:
    """Fetch live Closing Balance & Voucher transactions for a specific ledger from TallyPrime."""
    import calendar
    from datetime import date as _date

    company_tag = f"<SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY>" if company_name else ""
    escaped_name = (
        ledger_name.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    f_xml = _tally_xml_date(from_date)
    t_xml = _tally_xml_date(to_date)

    # Fast path: try direct single Ledger Vouchers query first (0.3-0.6s for active ledgers like Axis Bank).
    # Only scan multi-FY active months via Ledger Monthly Summary if:
    #   (a) an explicit multi-month / past date range was requested, OR
    #   (b) the fast path returned 0 vouchers (e.g. vendor with transactions only in prior FYs).
    try:
        explicit_past_range = bool(f_xml or t_xml)
        fast_vouchers: list[dict[str, Any]] = []
        if not explicit_past_range:
            fast_vouchers = _query_tally_ledger_vouchers_period(
                escaped_name=escaped_name,
                tally_url=tally_url,
                company_tag=company_tag,
                from_xml="",
                to_xml="",
            )
            if fast_vouchers:
                return {"ledger_name": ledger_name, "vouchers": fast_vouchers}

        today = _date.today()
        cur_fy_start = today.year if today.month >= 4 else today.year - 1
        if f_xml and len(f_xml) == 8:
            fy_s = int(f_xml[:4]) if int(f_xml[4:6]) >= 4 else int(f_xml[:4]) - 1
        else:
            fy_s = cur_fy_start - 2
        if t_xml and len(t_xml) == 8:
            fy_e = int(t_xml[:4]) if int(t_xml[4:6]) >= 4 else int(t_xml[:4]) - 1
        else:
            fy_e = cur_fy_start

        active_months: list[tuple[str, str]] = []
        summary_supported = False
        for fy in range(fy_s, fy_e + 1):
            fy_f = f"{fy}0401"
            fy_t = f"{fy + 1}0331"
            ms_xml = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Ledger Monthly Summary</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <LEDGERNAME>{escaped_name}</LEDGERNAME>
        {company_tag}
        <SVCURRENTDATE>{fy_t}</SVCURRENTDATE>
        <SVFROMDATE>{fy_f}</SVFROMDATE>
        <SVTODATE>{fy_t}</SVTODATE>
      </STATICVARIABLES>
    </DESC>
  </BODY>
</ENVELOPE>"""
            m_resp = _tally_post(
                tally_url,
                content=ms_xml.encode("utf-8"),
                timeout=10.0,
            )
            m_resp.raise_for_status()
            m_root = ET.fromstring(_clean_xml_text(m_resp.content))
            periods = m_root.findall(".//DSPPERIOD")
            infos = m_root.findall(".//DSPACCINFO")
            if periods and infos:
                summary_supported = True
            for p_el, info_el in zip(periods, infos):
                p_name = (p_el.text or "").strip().lower()
                mo = _TALLY_MONTH_MAP.get(p_name)
                if not mo:
                    continue
                dr_txt = info_el.findtext(".//DSPDRAMTA") or ""
                cr_txt = info_el.findtext(".//DSPCRAMTA") or ""
                dr_v = parse_amount(dr_txt)[0] if dr_txt.strip() else 0.0
                cr_v = parse_amount(cr_txt)[0] if cr_txt.strip() else 0.0
                if abs(dr_v or 0.0) > 0.001 or abs(cr_v or 0.0) > 0.001:
                    yr = fy if mo >= 4 else fy + 1
                    last_d = calendar.monthrange(yr, mo)[1]
                    m_start = f"{yr}{mo:02d}01"
                    m_end = f"{yr}{mo:02d}{last_d:02d}"
                    if f_xml and m_end < f_xml:
                        continue
                    if t_xml and m_start > t_xml:
                        continue
                    eff_s = max(m_start, f_xml) if f_xml else m_start
                    eff_e = min(m_end, t_xml) if t_xml else m_end
                    active_months.append((eff_s, eff_e))

        if summary_supported:
            if not active_months:
                return {"ledger_name": ledger_name, "vouchers": []}
            vouchers = []
            for ms, me in active_months:
                vouchers.extend(
                    _query_tally_ledger_vouchers_period(
                        escaped_name=escaped_name,
                        tally_url=tally_url,
                        company_tag=company_tag,
                        from_xml=ms,
                        to_xml=me,
                    )
                )
            return {"ledger_name": ledger_name, "vouchers": vouchers}

        vouchers = _query_tally_ledger_vouchers_period(
            escaped_name=escaped_name,
            tally_url=tally_url,
            company_tag=company_tag,
            from_xml=f_xml,
            to_xml=t_xml,
        )
        return {"ledger_name": ledger_name, "vouchers": vouchers}
    except Exception as exc:
        raise ValueError(f"Could not fetch live TallyPrime ledger for '{ledger_name}': {exc}") from exc


def fetch_tally_bank_ledger(
    ledger_name: str = "Axis Bank Ltd ( Corporate Office )",
    tally_url: str = "http://127.0.0.1:9000",
    company_name: str = "",
    from_date: str = "",
    to_date: str = "",
) -> dict[str, Any]:
    """Fetch live Bank Ledger vouchers & balance from TallyPrime (with offline cache fallback)."""
    cache_key = f"{ledger_name}|{from_date}|{to_date}"
    try:
        v_res = fetch_tally_vendor_vouchers(
            ledger_name=ledger_name,
            tally_url=tally_url,
            company_name=company_name,
            from_date=from_date,
            to_date=to_date,
        )
    except Exception as exc:
        cached = _load_tally_cache("bank_ledger", cache_key, allow_latest=False)
        if not cached:
            cached = _load_tally_cache("bank_ledger", f"{ledger_name}||", allow_latest=False)
            if cached and (from_date or to_date):
                f_v = _filter_vouchers_by_dates(cached.get("vouchers") or [], from_date, to_date)
                cached["vouchers"] = f_v
                cached["voucher_count"] = len(f_v)
                cached["total_debit"] = round(sum(float(v.get("debit") or 0.0) for v in f_v), 2)
                cached["total_credit"] = round(sum(float(v.get("credit") or 0.0) for v in f_v), 2)
        if cached:
            cached["cached"] = True
            cached["cache_note"] = f"Offline Cache (TallyPrime unavailable: {exc})"
            return cached
        raise

    vouchers = v_res.get("vouchers", [])
    if vouchers:
        vch_cities = fetch_tally_voucher_cities(
            tally_url=tally_url,
            company_name=company_name,
            from_date=from_date,
            to_date=to_date,
        )
        for v in vouchers:
            if not (v.get("voucher_no") or "").strip():
                p_low = (v.get("particulars") or "").strip().lower()
                iso_ymd = _parse_voucher_iso_date(v.get("date") or "").replace("-", "")
                vno = vch_cities.get(f"{iso_ymd}|{p_low}") or vch_cities.get(p_low) or ""
                if vno:
                    v["voucher_no"] = vno
    total_dr = round(sum(float(v.get("debit") or 0.0) for v in vouchers), 2)
    total_cr = round(sum(float(v.get("credit") or 0.0) for v in vouchers), 2)
    net_flow = round(total_dr - total_cr, 2)

    # Also try fetching exact Ledger ClosingBalance from TallyPrime XML Collection
    closing_balance: float | None = None
    company_tag = f"<SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY>" if company_name else ""
    escaped_name = (
        ledger_name.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    bal_xml = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>VMS_Bank_Ledger_Info</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        {company_tag}
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="VMS_Bank_Ledger_Info" ISMODIFY="No">
            <TYPE>Ledger</TYPE>
            <NATIVEMETHOD>Name</NATIVEMETHOD>
            <NATIVEMETHOD>Parent</NATIVEMETHOD>
            <NATIVEMETHOD>ClosingBalance</NATIVEMETHOD>
            <FILTERS>VMS_ExactBankFilter</FILTERS>
          </COLLECTION>
          <SYSTEM TYPE="Formulae" NAME="VMS_ExactBankFilter">$Name = "{escaped_name}"</SYSTEM>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    try:
        resp = _tally_post(
            tally_url,
            content=bal_xml.encode("utf-8"),
            timeout=10.0,
        )
        if resp.status_code == 200:
            b_root = ET.fromstring(_clean_xml_text(resp.content))
            for led in b_root.findall(".//LEDGER"):
                cb_el = led.find("CLOSINGBALANCE")
                if cb_el is not None and cb_el.text:
                    val, _ = parse_amount(cb_el.text)
                    if val is not None:
                        # Tally XML: negative = Dr (asset/bank balance), positive = Cr (overdraft)
                        closing_balance = round(-val, 2)
                        break
    except Exception:
        pass

    res_payload = {
        "ledger_name": ledger_name,
        "company_name": company_name,
        "from_date": from_date,
        "to_date": to_date,
        "vouchers": vouchers,
        "voucher_count": len(vouchers),
        "total_debit": total_dr,
        "total_credit": total_cr,
        "net_flow": net_flow,
        "closing_balance": closing_balance if closing_balance is not None else net_flow,
    }
    _save_tally_cache("bank_ledger", cache_key, res_payload)
    if vouchers:
        _save_tally_cache("bank_ledger", f"{ledger_name}||", res_payload)
    return res_payload


def fetch_tally_ledger_states(
    tally_url: str = "http://127.0.0.1:9000",
    company_name: str = "",
) -> dict[str, str]:
    """Best-effort fetch of Ledger -> State Name mapping from TallyPrime."""
    company_tag = f"<SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY>" if company_name else ""
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>VMS_Ledger_States</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        {company_tag}
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="VMS_Ledger_States" ISMODIFY="No">
            <TYPE>Ledger</TYPE>
            <NATIVEMETHOD>Name</NATIVEMETHOD>
            <NATIVEMETHOD>LedStateName</NATIVEMETHOD>
            <NATIVEMETHOD>StateName</NATIVEMETHOD>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    state_map: dict[str, str] = {}
    try:
        resp = _tally_post(
            tally_url,
            content=xml_req.encode("utf-8"),
            timeout=10.0,
        )
        if resp.status_code == 200:
            root = ET.fromstring(_clean_xml_text(resp.content))
            for led in root.findall(".//LEDGER"):
                name = (led.attrib.get("NAME") or "").strip()
                if not name:
                    nel = led.find("NAME")
                    if nel is not None and nel.text:
                        name = nel.text.strip()
                st_el = led.find("LEDSTATENAME")
                if st_el is None or not (st_el.text or "").strip():
                    st_el = led.find("STATENAME")
                st = (st_el.text or "").strip() if st_el is not None else ""
                if name and st and st.lower() not in {"not applicable", "none", "india"}:
                    state_map[name.lower()] = st
    except Exception:
        pass
    return state_map


_SITE_STATE_HINTS = {
    "DLI": "Delhi",
    "DEL": "Delhi",
    "GGN": "Haryana",
    "GUR": "Haryana",
    "FBD": "Haryana",
    "NOI": "Uttar Pradesh",
    "LKO": "Uttar Pradesh",
    "KAN": "Uttar Pradesh",
    "MUM": "Maharashtra",
    "BOM": "Maharashtra",
    "PUN": "Maharashtra",
    "NGP": "Maharashtra",
    "NAS": "Maharashtra",
    "BLR": "Karnataka",
    "MYS": "Karnataka",
    "HYD": "Telangana",
    "CHE": "Tamil Nadu",
    "MAA": "Tamil Nadu",
    "CBE": "Tamil Nadu",
    "KOL": "West Bengal",
    "CCU": "West Bengal",
    "AHM": "Gujarat",
    "AMD": "Gujarat",
    "SRT": "Gujarat",
    "BRD": "Gujarat",
    "JAI": "Rajasthan",
    "UDR": "Rajasthan",
    "CHD": "Chandigarh",
    "LDH": "Punjab",
    "BPL": "Madhya Pradesh",
    "IDR": "Madhya Pradesh",
    "PAT": "Bihar",
    "BBI": "Odisha",
    "GAU": "Assam",
    "COK": "Kerala",
    "TVM": "Kerala",
}


def infer_state_name(vendor_name: str, tally_states: dict[str, str], sx_sites: dict[str, str]) -> str:
    """Resolve Indian state from TallyPrime ledger state, SafeXpress site code, or vendor name."""
    key = (vendor_name or "").strip().lower()
    if key in tally_states:
        return tally_states[key]
    site = (sx_sites.get(key) or "").strip().upper()
    for prefix, state in _SITE_STATE_HINTS.items():
        if site.startswith(prefix):
            return state
    upper_v = (vendor_name or "").upper()
    for prefix, state in _SITE_STATE_HINTS.items():
        if f" {prefix}" in upper_v or f"({prefix}" in upper_v or state.upper() in upper_v:
            return state
    return "Unspecified"


def infer_city_name(vendor_name: str, sx_sites: dict[str, str]) -> str:
    """Resolve city/hub from SafeXpress site or trailing '- City' suffix in vendor name."""
    key = (vendor_name or "").strip().lower()
    site = (sx_sites.get(key) or "").strip()
    if site:
        return site
    m = re.search(r"[-–]\s*([A-Za-z][A-Za-z\s]{2,25})$", (vendor_name or "").strip())
    if m:
        cand = m.group(1).strip()
        if cand.lower() not in {"pvt ltd", "private limited", "ltd", "llp", "emd", "retention", "india"}:
            return cand
    return "General"


def fetch_tally_voucher_cities(
    tally_url: str = "http://127.0.0.1:9000",
    company_name: str = "",
    from_date: str = "",
    to_date: str = "",
) -> dict[str, str]:
    """Fetch (YYYYMMDD|party_lower) -> VoucherNumber (City/Hub) map from TallyPrime."""
    cache_key = f"{company_name}|{from_date}|{to_date}"
    company_tag = f"<SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY>" if company_name else ""
    f_xml = _tally_xml_date(from_date)
    t_xml = _tally_xml_date(to_date)
    from_tag = f"<SVFROMDATE>{f_xml}</SVFROMDATE>" if f_xml else ""
    to_tag = f"<SVTODATE>{t_xml}</SVTODATE>" if t_xml else ""
    xml_req = f"""<ENVELOPE>
  <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>VMS_Vch_Cities</ID></HEADER>
  <BODY><DESC>
    <STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>{company_tag}{from_tag}{to_tag}</STATICVARIABLES>
    <TDL><TDLMESSAGE>
      <COLLECTION NAME="VMS_Vch_Cities" ISMODIFY="No">
        <TYPE>Voucher</TYPE>
        <NATIVEMETHOD>Date</NATIVEMETHOD>
        <NATIVEMETHOD>VoucherNumber</NATIVEMETHOD>
        <NATIVEMETHOD>PartyLedgerName</NATIVEMETHOD>
      </COLLECTION>
    </TDLMESSAGE></TDL>
  </DESC></BODY>
</ENVELOPE>"""
    city_map: dict[str, str] = {}
    try:
        resp = _tally_post(tally_url, content=xml_req.encode("utf-8"), timeout=20.0)
        if resp.status_code == 200:
            root = ET.fromstring(_clean_xml_text(resp.content))
            for v in root.findall(".//VOUCHER"):
                dt = (v.findtext("DATE") or "").strip()
                vno = (v.findtext("VOUCHERNUMBER") or "").strip()
                party = (v.findtext("PARTYLEDGERNAME") or "").strip().lower()
                if vno and party:
                    if dt:
                        city_map[f"{dt}|{party}"] = vno
                    city_map.setdefault(party, vno)
            if city_map:
                _save_tally_cache("voucher_cities", cache_key, {"city_map": city_map})
    except Exception:
        cached = _load_tally_cache("voucher_cities", cache_key, allow_latest=True)
        if cached and isinstance(cached.get("city_map"), dict):
            return cached["city_map"]
    return city_map


def fetch_tally_cashflow_report(
    ledgers: list[str] | None = None,
    tally_url: str = "http://127.0.0.1:9000",
    company_name: str = "",
    from_date: str = "",
    to_date: str = "",
    sx_sites: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Fetch and combine Cashflow vouchers from Axis Bank + TDS on Contractor + TDS U/s 194Q@0.10% (with offline cache fallback)."""
    target_ledgers = ledgers or [
        "Axis Bank Ltd ( Corporate Office )",
        "TDS on Contractor",
        "TDS U/s 194Q@0.10%",
        "Tds Professional",
    ]
    cf_cache_key = f"{','.join(target_ledgers)}|{from_date}|{to_date}"
    tally_states = fetch_tally_ledger_states(tally_url=tally_url, company_name=company_name)
    vch_cities = fetch_tally_voucher_cities(
        tally_url=tally_url,
        company_name=company_name,
        from_date=from_date,
        to_date=to_date,
    )
    sites_map = sx_sites or {}

    ledger_summaries: list[dict[str, Any]] = []
    all_vouchers: list[dict[str, Any]] = []
    errors: list[str] = []

    for led in target_ledgers:
        led_clean = led.strip()
        if not led_clean:
            continue
        try:
            res = fetch_tally_bank_ledger(
                ledger_name=led_clean,
                tally_url=tally_url,
                company_name=company_name,
                from_date=from_date,
                to_date=to_date,
            )
            ledger_summaries.append(
                {
                    "ledger_name": led_clean,
                    "voucher_count": res["voucher_count"],
                    "total_debit": res["total_debit"],
                    "total_credit": res["total_credit"],
                    "closing_balance": res["closing_balance"],
                }
            )
            for v in res["vouchers"]:
                part = v.get("particulars") or ""
                dt_raw = v.get("date") or ""
                iso_ymd = _parse_voucher_iso_date(dt_raw).replace("-", "")
                p_low = part.strip().lower()
                vno_city = (
                    vch_cities.get(f"{iso_ymd}|{p_low}")
                    or vch_cities.get(p_low)
                    or v.get("voucher_no")
                    or ""
                )
                all_vouchers.append(
                    {
                        "source_ledger": led_clean,
                        "date": dt_raw,
                        "voucher_type": v.get("voucher_type") or "",
                        "voucher_no": vno_city,
                        "particulars": part,
                        "state": infer_state_name(part, tally_states, sites_map),
                        "city": vno_city or infer_city_name(part, sites_map),
                        "debit": float(v.get("debit") or 0.0),
                        "credit": float(v.get("credit") or 0.0),
                    }
                )
        except Exception as exc:
            errors.append(f"{led_clean}: {exc}")
            ledger_summaries.append(
                {
                    "ledger_name": led_clean,
                    "voucher_count": 0,
                    "total_debit": 0.0,
                    "total_credit": 0.0,
                    "closing_balance": 0.0,
                    "error": str(exc),
                }
            )
            # If TallyPrime timed out or refused connection on the first ledger, skip remaining live retries
            err_low = str(exc).lower()
            if not all_vouchers and ("timed out" in err_low or "connect" in err_low):
                break

    if errors and not all_vouchers:
        cached = _load_tally_cache("cashflow", cf_cache_key, allow_latest=True)
        if cached:
            cached["cached"] = True
            cached["warnings"] = [
                f"TallyPrime offline/busy — showing cached Cashflow saved at {cached.get('cache_saved_at', '')}"
            ]
            return cached
        raise ValueError("; ".join(errors))

    total_dr = round(sum(v["debit"] for v in all_vouchers), 2)
    total_cr = round(sum(v["credit"] for v in all_vouchers), 2)
    cf_payload = {
        "ledgers": target_ledgers,
        "ledger_summaries": ledger_summaries,
        "company_name": company_name,
        "from_date": from_date,
        "to_date": to_date,
        "vouchers": all_vouchers,
        "voucher_count": len(all_vouchers),
        "total_debit": total_dr,
        "total_credit": total_cr,
        "net_cashflow": round(total_dr - total_cr, 2),
        "warnings": errors,
    }
    if all_vouchers:
        _save_tally_cache("cashflow", cf_cache_key, cf_payload)
    return cf_payload


def fetch_tally_bank_accounts(
    tally_url: str = "http://localhost:9000",
    company_name: str = "",
    from_date: str = "",
    to_date: str = "",
) -> dict[str, Any]:
    """Fetch ALL Bank Accounts ledgers & Closing Balances from TallyPrime (like Sundry Creditors)."""
    company_tag = f"<SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY>" if company_name else ""
    f_xml = _tally_xml_date(from_date)
    t_xml = _tally_xml_date(to_date)
    cur_tag = f"<SVCURRENTDATE>{t_xml or f_xml}</SVCURRENTDATE>" if (t_xml or f_xml) else ""
    from_tag = f"<SVFROMDATE>{f_xml}</SVFROMDATE>" if f_xml else ""
    to_tag = f"<SVTODATE>{t_xml}</SVTODATE>" if t_xml else ""
    xml_req = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>VMS_Bank_Accounts</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        {company_tag}
        {cur_tag}
        {from_tag}
        {to_tag}
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="VMS_Bank_Accounts" ISMODIFY="No">
            <TYPE>Ledger</TYPE>
            <CHILDOF>$$GroupBankAccounts</CHILDOF>
            <BELONGSTO>Yes</BELONGSTO>
            <FETCH>NAME, PARENT, OPENINGBALANCE, CLOSINGBALANCE</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    banks_cache_key = f"{from_date}|{to_date}"
    try:
        resp = _tally_post(tally_url, content=xml_req.encode("utf-8"), timeout=15.0)
        resp.raise_for_status()
    except Exception as exc:
        cached = _load_tally_cache("bank_accounts", banks_cache_key, allow_latest=True)
        if cached:
            cached["cached"] = True
            return cached
        raise ValueError(f"Could not fetch TallyPrime Bank Accounts at {tally_url}: {exc}") from exc

    root = ET.fromstring(_clean_xml_text(resp.content))
    banks: list[dict[str, Any]] = []
    for led in root.findall(".//LEDGER"):
        name = (led.attrib.get("NAME") or led.findtext("NAME") or "").strip()
        if not name:
            continue
        parent = (led.findtext("PARENT") or "").strip()
        if "bank" not in parent.lower() and "bank" not in name.lower():
            continue
        op_raw = (led.findtext("OPENINGBALANCE") or "").strip()
        cb_raw = (led.findtext("CLOSINGBALANCE") or "").strip()
        op_val = parse_amount(op_raw)[0] if op_raw else 0.0
        cb_val = parse_amount(cb_raw)[0] if cb_raw else 0.0
        # Tally XML: negative = Dr (Bank balance), positive = Cr (OD/Credit)
        banks.append(
            {
                "ledger_name": name,
                "parent": parent,
                "opening_balance": round(-(op_val or 0.0), 2),
                "closing_balance": round(-(cb_val or 0.0), 2),
            }
        )
    banks.sort(key=lambda x: abs(x["closing_balance"]), reverse=True)
    res_banks = {
        "company_name": company_name or "Active Company",
        "bank_count": len(banks),
        "total_closing": round(sum(b["closing_balance"] for b in banks), 2),
        "banks": banks,
    }
    if banks:
        _save_tally_cache("bank_accounts", banks_cache_key, res_banks)
    return res_banks


def fetch_tally_vendor_narrations(
    tally_url: str = "http://127.0.0.1:9000",
    company_name: str = "",
) -> dict[str, str]:
    """Fetch Ledger master Narration and latest Voucher Narration per vendor from TallyPrime."""
    company_tag = f"<SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY>" if company_name else ""
    narr_map: dict[str, str] = {}

    # 1. Ledger master Narration
    led_xml = f"""<ENVELOPE>
  <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>VMS_LedNarr</ID></HEADER>
  <BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>{company_tag}</STATICVARIABLES>
    <TDL><TDLMESSAGE>
      <COLLECTION NAME="VMS_LedNarr" ISMODIFY="No">
        <TYPE>Ledger</TYPE>
        <NATIVEMETHOD>Name</NATIVEMETHOD>
        <NATIVEMETHOD>Narration</NATIVEMETHOD>
      </COLLECTION>
    </TDLMESSAGE></TDL>
  </DESC></BODY>
</ENVELOPE>"""
    try:
        resp = _tally_post(tally_url, content=led_xml.encode("utf-8"), timeout=10.0)
        resp.raise_for_status()
        root = ET.fromstring(_clean_xml_text(resp.content))
        for led in root.findall(".//LEDGER"):
            name = (led.attrib.get("NAME") or led.findtext("NAME") or "").strip()
            narr = (led.findtext("NARRATION") or "").strip()
            if name and narr:
                narr_map[name.lower()] = narr
    except Exception as exc:
        cached = _load_tally_cache("narrations", company_name or "active", allow_latest=True)
        if cached and isinstance(cached.get("narr_map"), dict):
            return cached["narr_map"]
        raise ValueError(f"Could not connect to TallyPrime at {tally_url}: {exc}") from exc

    # 2. Latest Voucher Narration per ledger (current FY)
    vch_xml = f"""<ENVELOPE>
  <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>VMS_VchNarr</ID></HEADER>
  <BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>{company_tag}</STATICVARIABLES>
    <TDL><TDLMESSAGE>
      <COLLECTION NAME="VMS_VchNarr" ISMODIFY="No">
        <TYPE>Voucher</TYPE>
        <NATIVEMETHOD>Date</NATIVEMETHOD>
        <NATIVEMETHOD>Narration</NATIVEMETHOD>
        <NATIVEMETHOD>AllLedgerEntries.LedgerName</NATIVEMETHOD>
      </COLLECTION>
    </TDLMESSAGE></TDL>
  </DESC></BODY>
</ENVELOPE>"""
    try:
        vresp = _tally_post(tally_url, content=vch_xml.encode("utf-8"), timeout=15.0)
        if vresp.status_code == 200:
            vroot = ET.fromstring(_clean_xml_text(vresp.content))
            for vch in vroot.findall(".//VOUCHER"):
                narr = (vch.findtext("NARRATION") or "").strip()
                if not narr:
                    continue
                dt = (vch.findtext("DATE") or "").strip()
                entry_str = f"[{dt}] {narr}" if dt else narr
                for ent in vch.findall(".//ALLLEDGERENTRIES.LIST"):
                    lname = (ent.findtext("LEDGERNAME") or "").strip().lower()
                    if lname:
                        narr_map[lname] = entry_str
    except Exception:
        pass

    if narr_map:
        _save_tally_cache("narrations", company_name or "active", {"narr_map": narr_map})
    return narr_map
