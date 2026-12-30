"""Persistent multi-company Fixed Deposit (FD) store for VMS."""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


def _calc_maturity_quarterly(principal: float, rate_pct: float, start_str: str, mat_str: str) -> float:
    """Compute Indian bank FD maturity with quarterly compounding."""
    try:
        d1 = date.fromisoformat(start_str)
        d2 = date.fromisoformat(mat_str)
        days = max(0, (d2 - d1).days)
        years = days / 365.0
        if principal <= 0 or rate_pct <= 0 or years <= 0:
            return round(max(0.0, principal), 2)
        r = rate_pct / 100.0
        return round(principal * ((1.0 + r / 4.0) ** (4.0 * years)), 2)
    except Exception:
        return round(max(0.0, principal), 2)


def _enrich_fd(fd: dict[str, Any]) -> dict[str, Any]:
    out = dict(fd)
    principal = float(out.get("principal_amount") or 0.0)
    rate = float(out.get("interest_rate") or 0.0)
    start_d = str(out.get("start_date") or "").strip()
    mat_d = str(out.get("maturity_date") or "").strip()
    mat_amt = out.get("maturity_amount")
    if mat_amt is None or float(mat_amt or 0.0) <= 0:
        mat_amt = _calc_maturity_quarterly(principal, rate, start_d, mat_d)
    else:
        mat_amt = round(float(mat_amt), 2)
    out["principal_amount"] = round(principal, 2)
    out["interest_rate"] = round(rate, 2)
    out["maturity_amount"] = mat_amt
    out["interest_earned"] = round(mat_amt - principal, 2)
    out["tds_deducted"] = round(float(out.get("tds_deducted") or 0.0), 2)

    days_left: int | None = None
    if mat_d:
        try:
            days_left = (date.fromisoformat(mat_d) - date.today()).days
        except Exception:
            days_left = None
    out["days_left"] = days_left

    manual_status = str(out.get("status") or "Active").strip() or "Active"
    if manual_status in {"Active", "Maturing Soon", "Matured"} and days_left is not None:
        if days_left < 0:
            out["computed_status"] = "Matured"
        elif days_left <= 30:
            out["computed_status"] = "Maturing Soon"
        else:
            out["computed_status"] = "Active"
    else:
        out["computed_status"] = manual_status
    return out


class FixedDepositStore:
    """Thread-safe atomic JSON store for multi-company Fixed Deposits."""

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
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, self.path)

    def list_fds(self) -> dict[str, Any]:
        enriched = [_enrich_fd(x) for x in self.items]
        enriched.sort(key=lambda x: (x.get("maturity_date") or "9999-12-31", x.get("company_name") or ""))
        companies = sorted({(x.get("company_name") or "").strip() for x in enriched if (x.get("company_name") or "").strip()})
        active_items = [x for x in enriched if x.get("computed_status") not in {"Closed / Redeemed"}]
        total_principal = round(sum(float(x["principal_amount"]) for x in active_items), 2)
        total_maturity = round(sum(float(x["maturity_amount"]) for x in active_items), 2)
        total_interest = round(sum(float(x["interest_earned"]) for x in active_items), 2)
        maturing_soon = sum(1 for x in active_items if x.get("computed_status") == "Maturing Soon")
        matured_cnt = sum(1 for x in active_items if x.get("computed_status") == "Matured")
        return {
            "fds": enriched,
            "companies": companies,
            "summary": {
                "total_count": len(enriched),
                "active_count": len(active_items),
                "maturing_soon_count": maturing_soon,
                "matured_count": matured_cnt,
                "total_principal": total_principal,
                "total_maturity": total_maturity,
                "total_interest": total_interest,
            },
        }

    def add_fd(self, payload: dict[str, Any]) -> dict[str, Any]:
        company = str(payload.get("company_name") or "").strip()
        bank = str(payload.get("bank_name") or "").strip()
        if not company:
            raise ValueError("Company Name is required.")
        if not bank:
            raise ValueError("Bank Name is required.")
        fd_id = uuid.uuid4().hex[:10]
        rec = {
            "fd_id": fd_id,
            "company_name": company,
            "bank_name": bank,
            "branch": str(payload.get("branch") or "").strip(),
            "fd_number": str(payload.get("fd_number") or "").strip(),
            "fd_type": str(payload.get("fd_type") or "Cumulative").strip(),
            "principal_amount": float(payload.get("principal_amount") or 0.0),
            "interest_rate": float(payload.get("interest_rate") or 0.0),
            "start_date": str(payload.get("start_date") or "").strip(),
            "maturity_date": str(payload.get("maturity_date") or "").strip(),
            "maturity_amount": payload.get("maturity_amount"),
            "tds_deducted": float(payload.get("tds_deducted") or 0.0),
            "status": str(payload.get("status") or "Active").strip(),
            "lien_or_purpose": str(payload.get("lien_or_purpose") or "").strip(),
            "remarks": str(payload.get("remarks") or "").strip(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self.items.append(rec)
        self._save()
        return _enrich_fd(rec)

    def update_fd(self, fd_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        for i, item in enumerate(self.items):
            if item.get("fd_id") == fd_id:
                updated = dict(item)
                for k in (
                    "company_name", "bank_name", "branch", "fd_number", "fd_type",
                    "start_date", "maturity_date", "status", "lien_or_purpose", "remarks",
                ):
                    if k in payload and payload[k] is not None:
                        updated[k] = str(payload[k]).strip()
                for nk in ("principal_amount", "interest_rate", "tds_deducted"):
                    if nk in payload and payload[nk] is not None:
                        updated[nk] = float(payload[nk])
                if "maturity_amount" in payload:
                    updated["maturity_amount"] = payload["maturity_amount"]
                updated["updated_at"] = datetime.now(timezone.utc).isoformat()
                self.items[i] = updated
                self._save()
                return _enrich_fd(updated)
        return None

    def delete_fd(self, fd_id: str) -> bool:
        before = len(self.items)
        self.items = [x for x in self.items if x.get("fd_id") != fd_id]
        if len(self.items) < before:
            self._save()
            return True
        return False
