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
