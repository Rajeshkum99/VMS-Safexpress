"""Persistent local GST Portal Login ID & Password Vault for Group Companies."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class GstLoginStore:
    """Atomic local JSON store for Company GSTIN login credentials & remarks."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.items: list[dict[str, Any]] = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, list) else []
        except Exception:
            return []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def list_all(self) -> dict[str, Any]:
        rows = sorted(
            self.items,
            key=lambda x: ((x.get("company_name") or "").lower(), (x.get("state") or "").lower()),
        )
        companies = sorted({(x.get("company_name") or "").strip() for x in rows if (x.get("company_name") or "").strip()})
        states = sorted({(x.get("state") or "").strip() for x in rows if (x.get("state") or "").strip()})
        return {
            "logins": rows,
            "companies": companies,
            "states": states,
            "count": len(rows),
        }

    def upsert(self, payload: dict[str, Any]) -> dict[str, Any]:
        login_id = str(payload.get("login_id") or "").strip()
        company = re.sub(r"\s+", " ", str(payload.get("company_name") or "").strip())
        state = str(payload.get("state") or "").strip().upper()
        gstin = str(payload.get("gstin") or "").strip().upper()
        username = str(payload.get("gst_username") or "").strip()
        password = str(payload.get("gst_password") or "")
        remarks = str(payload.get("remarks") or "").strip()
        if not company:
            raise ValueError("Company Name is required.")
        if not gstin and not username:
            raise ValueError("Provide at least GSTIN or GST Login ID.")

        rec = {
            "login_id": login_id or uuid.uuid4().hex[:10],
            "company_name": company,
            "state": state,
            "gstin": gstin,
            "gst_username": username,
            "gst_password": password,
            "remarks": remarks,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        idx = None
        for i, it in enumerate(self.items):
            if login_id and it.get("login_id") == login_id:
                idx = i
                break
            if gstin and (it.get("gstin") or "").upper() == gstin:
                idx = i
                break
        if idx is not None:
            rec["login_id"] = self.items[idx].get("login_id") or rec["login_id"]
            self.items[idx] = rec
        else:
            self.items.append(rec)
        self._save()
        return rec

    def delete(self, login_id: str) -> bool:
        before = len(self.items)
        self.items = [x for x in self.items if x.get("login_id") != login_id]
        if len(self.items) < before:
            self._save()
            return True
        return False

    def import_from_excel(self, file_bytes: bytes, filename: str) -> dict[str, Any]:
        """Import GST Portal Logins from .xlsx, .xlsm, .xls, .csv, .pdf, or image (with Gemini AI fallback)."""
        import csv
        import io

        low = (filename or "").lower()
        rows: list[list[Any]] = []
        is_media = low.endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp"))
        if low.endswith((".xlsx", ".xlsm")):
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
            for sn in wb.sheetnames:
                rows.extend([list(r) for r in wb[sn].iter_rows(values_only=True)])
        elif low.endswith(".xls"):
            import xlrd
            wb = xlrd.open_workbook(file_contents=file_bytes)
            for si in range(wb.nsheets):
                sh = wb.sheet_by_index(si)
                rows.extend([[sh.cell_value(r, c) for c in range(sh.ncols)] for r in range(sh.nrows)])
        elif low.endswith(".csv"):
            rows = [r for r in csv.reader(io.StringIO(file_bytes.decode("utf-8-sig", errors="replace")))]
        elif not is_media:
            raise ValueError("Unsupported file format. Please upload .xlsx, .xlsm, .xls, .csv, .pdf, or image.")

        hdr_idx = None
        cols: dict[str, int] = {}
        for r_idx in range(min(15, len(rows))):
            vals = [str(c or "").strip().lower() for c in rows[r_idx]]
            joined = " | ".join(vals)
            if ("gstin" in joined or "login" in joined) and ("name" in joined or "company" in joined):
                hdr_idx = r_idx
                for ci, h in enumerate(vals):
                    if not h:
                        continue
                    if "company" in h or h == "name":
                        cols["company_name"] = ci
                    elif "state" in h:
                        cols["state"] = ci
                    elif "gstin" in h:
                        cols["gstin"] = ci
                    elif "login" in h or "user" in h or "id" == h:
                        cols["gst_username"] = ci
                    elif "password" in h or "pwd" in h or "pass" in h:
                        cols["gst_password"] = ci
                    elif "remark" in h or "status" in h or "done" in h:
                        cols["remarks"] = ci
                break

        added = 0
        updated = 0
        if not is_media and hdr_idx is not None and "company_name" in cols:
            for r_idx in range(hdr_idx + 1, len(rows)):
                r = rows[r_idx]
                def _g(k: str) -> str:
                    ci = cols.get(k)
                    if ci is None or ci >= len(r) or r[ci] is None:
                        return ""
                    return str(r[ci]).strip()
                comp = _g("company_name")
                gstin = _g("gstin").upper()
                uname = _g("gst_username")
                if not comp or (not gstin and not uname):
                    continue
                rem = _g("remarks")
                if not rem:
                    for ci, v in enumerate(r):
                        if ci not in cols.values() and v and str(v).strip().lower() in {"done", "ok", "active", "verified"}:
                            rem = str(v).strip()
                            break
                existed = any(gstin and (x.get("gstin") or "").upper() == gstin for x in self.items)
                self.upsert({
                    "company_name": comp,
                    "state": _g("state"),
                    "gstin": gstin,
                    "gst_username": uname,
                    "gst_password": _g("gst_password"),
                    "remarks": rem,
                })
                if existed:
                    updated += 1
                else:
                    added += 1
        else:
            # Gemini AI extraction fallback for PDF / Image / non-standard Excel layouts
            ai_rows = self._ai_extract_logins(file_bytes, filename, rows)
            for item in ai_rows:
                comp = str(item.get("company_name") or "").strip()
                gstin = str(item.get("gstin") or "").strip().upper()
                uname = str(item.get("gst_username") or "").strip()
                if not comp or (not gstin and not uname):
                    continue
                existed = any(gstin and (x.get("gstin") or "").upper() == gstin for x in self.items)
                self.upsert({
                    "company_name": comp,
                    "state": str(item.get("state") or "").strip().upper(),
                    "gstin": gstin,
                    "gst_username": uname,
                    "gst_password": str(item.get("gst_password") or ""),
                    "remarks": str(item.get("remarks") or "").strip(),
                })
                if existed:
                    updated += 1
                else:
                    added += 1

        if added == 0 and updated == 0:
            raise ValueError("No valid GST login rows found. Ensure file contains Company/Name, State, GSTIN, Login ID, and Password.")

        data = self.list_all()
        data["import_summary"] = {"filename": filename, "added": added, "updated": updated, "total": added + updated}
        return data

    @staticmethod
    def _ai_extract_logins(file_bytes: bytes, filename: str, rows: list[list[Any]]) -> list[dict[str, Any]]:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
        if not api_key:
            return []
        prompt = (
            "Extract all company GST portal login credentials from this file. "
            "Return ONLY a JSON array of objects with exact keys:\n"
            '[{"company_name":"","state":"","gstin":"","gst_username":"","gst_password":"","remarks":""}]\n'
            "Use exact text as shown; do not invent credentials."
        )
        low = (filename or "").lower()
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=api_key)
            if low.endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
                mime = "application/pdf" if low.endswith(".pdf") else ("image/png" if low.endswith(".png") else "image/jpeg")
                contents = [types.Part.from_bytes(data=file_bytes, mime_type=mime), prompt]
            else:
                text_dump = "\n".join(" | ".join(str(c or "") for c in r) for r in rows[:200])
                contents = [prompt + "\n\nDATA:\n" + text_dump[:24000]]
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=contents,
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
            )
            txt = (resp.text or "").strip()
            if txt.startswith("```"):
                txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.I)
                txt = re.sub(r"\s*```$", "", txt)
            parsed = json.loads(txt.strip())
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
