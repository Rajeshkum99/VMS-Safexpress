"""AI-powered Fixed Deposit (FD) receipt / advice extractor using Gemini Vision with PDF fallback."""

from __future__ import annotations

import io
import json
import os
import re
from typing import Any


_PROMPT = """You are a senior Indian corporate finance & banking analyst.
Extract all Fixed Deposit (FD / TDR / Term Deposit Advice / Receipt) details from the attached bank document or scanned image.

Return ONLY valid JSON with these exact keys (use null if a field is genuinely not visible, never invent numbers):
{
  "company_name": string | null,
  "bank_name": string | null,
  "branch": string | null,
  "cid": string | null,
  "fd_number": string | null,
  "fd_type": "Cumulative" | "Non-Cumulative" | "Auto-Renewal" | "Tax Saver" | null,
  "principal_amount": number | null,
  "interest_rate": number | null,
  "start_date": "YYYY-MM-DD" | null,
  "maturity_date": "YYYY-MM-DD" | null,
  "maturity_amount": number | null,
  "tds_deducted": number | null,
  "lien_or_purpose": string | null,
  "remarks": string | null,
  "confidence_note": string | null
}

Rules:
- Convert Indian dates like 31/03/2026 or 31-Mar-2026 strictly to YYYY-MM-DD.
- Strip commas and currency symbols from numeric fields (e.g. 2500000.00).
- interest_rate must be the annual % p.a. number (e.g. 7.25, not 0.0725).
- For bank_name, use standard bank name (e.g. State Bank of India, Jana Small Finance Bank, Equitas Small Finance Bank, AU Small Finance Bank, Axis Bank Ltd, RBL Bank Ltd, HDFC Bank Ltd).
- If tenure or auto-renewal instructions appear, put them briefly in remarks.
"""


def _mime_for_filename(filename: str) -> str:
    low = (filename or "").lower()
    if low.endswith(".pdf"):
        return "application/pdf"
    if low.endswith(".png"):
        return "image/png"
    if low.endswith(".webp"):
        return "image/webp"
    if low.endswith(".jpg") or low.endswith(".jpeg"):
        return "image/jpeg"
    return "application/octet-stream"


def _compute_fy_from_date(date_str: str | None) -> str:
    if not date_str:
        return ""
    m = re.match(r"^(20\d{2})-(\d{2})-(\d{2})$", str(date_str).strip())
    if not m:
        return ""
    yr, mo = int(m.group(1)), int(m.group(2))
    if mo >= 4:
        return f"{yr}-{str(yr + 1)[-2:]}"
    return f"{yr - 1}-{str(yr)[-2:]}"


def _clean_json_text(raw: str) -> str:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\s*```$", "", txt)
    return txt.strip()


def _normalize_extracted(data: dict[str, Any]) -> dict[str, Any]:
    def _num(v: Any) -> float | None:
        if v is None or v == "":
            return None
        try:
            return round(float(str(v).replace(",", "").replace("₹", "").strip()), 2)
        except Exception:
            return None

    def _str(v: Any) -> str:
        return "" if v is None else str(v).strip()

    start_d = _str(data.get("start_date"))
    mat_d = _str(data.get("maturity_date"))
    fy = _compute_fy_from_date(start_d) or _compute_fy_from_date(mat_d)
    fd_type = _str(data.get("fd_type")) or "Cumulative"
    if fd_type not in {"Cumulative", "Non-Cumulative", "Auto-Renewal", "Tax Saver"}:
        fd_type = "Cumulative"

    return {
        "financial_year": fy,
        "company_name": _str(data.get("company_name")),
        "bank_name": _str(data.get("bank_name")),
        "branch": _str(data.get("branch")),
        "cid": _str(data.get("cid")),
        "fd_number": _str(data.get("fd_number")),
        "fd_type": fd_type,
        "principal_amount": _num(data.get("principal_amount")) or 0.0,
        "interest_rate": _num(data.get("interest_rate")) or 0.0,
        "start_date": start_d,
        "maturity_date": mat_d,
        "maturity_amount": _num(data.get("maturity_amount")),
        "tds_deducted": _num(data.get("tds_deducted")) or 0.0,
        "lien_or_purpose": _str(data.get("lien_or_purpose")),
        "remarks": _str(data.get("remarks")),
        "confidence_note": _str(data.get("confidence_note")),
    }


def _fallback_pdf_regex(file_bytes: bytes, filename: str) -> dict[str, Any]:
    """Offline fallback extraction for text-based PDFs when Gemini API is unavailable."""
    text = ""
    if (filename or "").lower().endswith(".pdf"):
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(file_bytes))
            text = "\n".join((p.extract_text() or "") for p in reader.pages[:4])
        except Exception:
            text = ""

    out: dict[str, Any] = {
        "company_name": "",
        "bank_name": "",
        "branch": "",
        "cid": "",
        "fd_number": "",
        "fd_type": "Cumulative",
        "principal_amount": 0.0,
        "interest_rate": 0.0,
        "start_date": "",
        "maturity_date": "",
        "maturity_amount": None,
        "tds_deducted": 0.0,
        "lien_or_purpose": "",
        "remarks": "",
        "confidence_note": "Extracted via offline PDF text fallback — please review carefully.",
    }
    if not text:
        out["confidence_note"] = "Scan saved. Could not extract text offline; please fill figures manually."
        return _normalize_extracted(out)

    for b in ("State Bank of India", "Jana Small Finance Bank", "Equitas Small Finance Bank", "AU Small Finance Bank", "Axis Bank", "RBL Bank", "HDFC Bank", "ICICI Bank"):
        if b.lower() in text.lower():
            out["bank_name"] = b
            break
    m_fd = re.search(r"(?:FD|FDR|TDR|Deposit|Account)\s*(?:No\.?|Number|#)\s*[:\-]?\s*([A-Za-z0-9/]{6,26})", text, re.I)
    if m_fd:
        out["fd_number"] = m_fd.group(1).strip()
    m_cid = re.search(r"(?:CID|CIF|Customer\s*ID)\s*[:\-]?\s*([0-9]{6,16})", text, re.I)
    if m_cid:
        out["cid"] = m_cid.group(1).strip()
    m_rate = re.search(r"(?:Rate\s*of\s*Interest|Interest\s*Rate|ROI)\s*[:\-]?\s*(\d{1,2}(?:\.\d{1,2})?)\s*%", text, re.I)
    if m_rate:
        out["interest_rate"] = float(m_rate.group(1))
    m_prin = re.search(r"(?:Principal|Deposit\s*Amount)\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)", text, re.I)
    if m_prin:
        out["principal_amount"] = float(m_prin.group(1).replace(",", ""))
    m_mat = re.search(r"(?:Maturity\s*Amount|Maturity\s*Value)\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)", text, re.I)
    if m_mat:
        out["maturity_amount"] = float(m_mat.group(1).replace(",", ""))
    return _normalize_extracted(out)


def extract_fd_from_scan(file_bytes: bytes, filename: str) -> tuple[dict[str, Any], str]:
    """Extract structured FD figures from a bank scan copy using Gemini Vision with offline fallback."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    if api_key:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            mime_type = _mime_for_filename(filename)
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
                    _PROMPT,
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.0,
                ),
            )
            raw_json = _clean_json_text(resp.text or "")
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                return _normalize_extracted(parsed), "AI (Gemini Vision)"
        except Exception as exc:
            fb = _fallback_pdf_regex(file_bytes, filename)
            fb["confidence_note"] = f"AI fallback ({type(exc).__name__}): {fb.get('confidence_note', '')}".strip()
            return fb, "Offline Fallback"

    return _fallback_pdf_regex(file_bytes, filename), "Offline Fallback"
