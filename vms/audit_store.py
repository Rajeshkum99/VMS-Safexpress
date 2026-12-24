"""Persistent historical vendor mapping and audit trail store for VMS."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_STORE_PATH = Path(__file__).resolve().parent.parent / "data" / "audit_store.json"


def _norm_key(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip()).casefold()


def _pair_key(sx_name: str, am_name: str) -> str:
    return f"{_norm_key(sx_name)}|||{_norm_key(am_name)}"


class AuditStore:
    """Stores historical approved/rejected vendor mappings and audit log events."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or DEFAULT_STORE_PATH
        self.data: dict[str, Any] = {
            "approved_mappings": {},  # norm(sx_name) -> {sx_name, am_name, confidence, updated_at}
            "vendor_groups": {},  # norm(sx_name) -> {sx_name, group_name, am_names: [...], updated_at}
            "rejected_pairs": {},  # pair_key -> {sx_name, am_name, updated_at}
            "safexpress_vendor_master": {},  # norm(sx_name) -> {vendor_number, vendor_name, updated_at}
            "manual_overrides": {},  # record_key -> {...}
            "bill_attachments": {},  # record_key -> {filename, stored_name, uploaded_at}
            "vendor_ledgers": {},  # norm(vendor_name) -> {filename, uploaded_at, lines: [...], total: float}
            "vendor_statements": {},  # norm(vendor_name) -> statement metadata
            "gst_evidence": {},  # GSTIN -> list of {filename, stored_filename, note, uploaded_at}
            "audit_log": [],  # list of audit events
        }
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data["approved_mappings"] = loaded.get("approved_mappings", {})
                    self.data["vendor_groups"] = loaded.get("vendor_groups", {})
                    self.data["rejected_pairs"] = loaded.get("rejected_pairs", {})
                    self.data["safexpress_vendor_master"] = loaded.get("safexpress_vendor_master", {})
                    self.data["manual_overrides"] = loaded.get("manual_overrides", {})
                    self.data["bill_attachments"] = loaded.get("bill_attachments", {})
                    self.data["vendor_ledgers"] = loaded.get("vendor_ledgers", {})
                    self.data["vendor_statements"] = loaded.get("vendor_statements", {})
                    self.data["gst_evidence"] = loaded.get("gst_evidence", {})
                    self.data["audit_log"] = loaded.get("audit_log", [])
            except Exception:
                pass

    def _save(self) -> None:
        import os

        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(self.data, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.path)

    def is_approved(self, sx_name: str, am_name: str) -> bool:
        entry = self.data["approved_mappings"].get(_norm_key(sx_name))
        if not entry:
            return False
        return _norm_key(entry.get("am_name", "")) == _norm_key(am_name)

    def get_approved_target(self, sx_name: str) -> str | None:
        entry = self.data["approved_mappings"].get(_norm_key(sx_name))
        return entry.get("am_name") if entry else None

    def is_rejected(self, sx_name: str, am_name: str) -> bool:
        return _pair_key(sx_name, am_name) in self.data["rejected_pairs"]

    def record_decision(
        self,
        action: str,
        sx_name: str,
        am_name: str,
        confidence: int = 0,
        note: str = "",
    ) -> dict[str, Any]:
        ts = datetime.now(timezone.utc).isoformat()
        act = action.upper()
        pk = _pair_key(sx_name, am_name)

        if act == "APPROVED":
            self.data["approved_mappings"][_norm_key(sx_name)] = {
                "sx_name": sx_name,
                "am_name": am_name,
                "confidence": confidence,
                "updated_at": ts,
            }
            self.data["rejected_pairs"].pop(pk, None)
        elif act == "REJECTED":
            self.data["rejected_pairs"][pk] = {
                "sx_name": sx_name,
                "am_name": am_name,
                "updated_at": ts,
            }
            existing = self.data["approved_mappings"].get(_norm_key(sx_name))
            if existing and _norm_key(existing.get("am_name", "")) == _norm_key(am_name):
                self.data["approved_mappings"].pop(_norm_key(sx_name), None)

        event = {
            "timestamp": ts,
            "action": act,
            "safexpress_vendor_name": sx_name,
            "assetmax_vendor_name": am_name,
            "confidence": confidence,
            "note": note,
        }
        self.data["audit_log"].insert(0, event)
        self.data["audit_log"] = self.data["audit_log"][:500]
        self._save()
        return event

    def update_safexpress_master(self, records: list[Any]) -> int:
        """Store SafeXpress Vendor Name and Vendor Number pairs for future lookups."""
        ts = datetime.now(timezone.utc).isoformat()
        master = self.data.setdefault("safexpress_vendor_master", {})
        added_or_updated = 0
        for r in records:
            v_name = getattr(r, "vendor_name", None)
            v_num = getattr(r, "vendor_number", None)
            if v_name and v_num:
                key = _norm_key(v_name)
                existing = master.get(key) if isinstance(master.get(key), dict) else {}
                master[key] = {
                    "vendor_number": v_num,
                    "vendor_name": v_name,
                    "contact_person": existing.get("contact_person", ""),
                    "contact_no": existing.get("contact_no", ""),
                    "email_id": existing.get("email_id", ""),
                    "gstin": existing.get("gstin", ""),
                    "updated_at": ts,
                }
                added_or_updated += 1
        if added_or_updated:
            self._save()
        return added_or_updated

    def update_vendor_contact(
        self,
        vendor_name: str,
        vendor_number: str = "",
        contact_person: str = "",
        contact_no: str = "",
        email_id: str = "",
        gstin: str = "",
        concern_person: str = "",
        concern_mobile: str = "",
        concern_email: str = "",
    ) -> dict[str, Any]:
        """Update Contact Person, Contact No., Email ID, GSTIN, and Related/Concern Person for a SafeXpress vendor in master."""
        key = _norm_key(vendor_name)
        if not key:
            raise ValueError("Vendor Name is required.")
        ts = datetime.now(timezone.utc).isoformat()
        master = self.data.setdefault("safexpress_vendor_master", {})
        existing = master.get(key) if isinstance(master.get(key), dict) else {}
        entry = {
            "vendor_number": vendor_number.strip() or existing.get("vendor_number", ""),
            "vendor_name": vendor_name.strip() or existing.get("vendor_name", vendor_name),
            "contact_person": contact_person.strip(),
            "contact_no": contact_no.strip(),
            "email_id": email_id.strip(),
            "gstin": gstin.strip().upper(),
            "concern_person": concern_person.strip() if concern_person != "" else existing.get("concern_person", ""),
            "concern_mobile": concern_mobile.strip() if concern_mobile != "" else existing.get("concern_mobile", ""),
            "concern_email": concern_email.strip() if concern_email != "" else existing.get("concern_email", ""),
            "updated_at": ts,
        }
        master[key] = entry
        self._save()
        return entry

    def get_vendor_master_map(self) -> dict[str, str]:
        """Return {normalized_vendor_name: vendor_number} from stored SafeXpress master."""
        master = self.data.get("safexpress_vendor_master", {})
        return {
            k: v["vendor_number"]
            for k, v in master.items()
            if isinstance(v, dict) and v.get("vendor_number")
        }

    def record_manual_update(
        self,
        record_key: str,
        old_values: dict[str, Any],
        new_values: dict[str, Any],
        updated_by: str = "Finance User",
    ) -> dict[str, Any]:
        """Persist a manual reconciliation override and log field-level old/new audit trail."""
        ts = datetime.now(timezone.utc).isoformat()
        changes: list[dict[str, Any]] = []
        tracked = [
            "vendor_number",
            "vendor_name",
            "sfx_balance",
            "amwpl_balance",
            "difference",
            "remarks",
            "remarks1",
        ]
        for f in tracked:
            old_v = old_values.get(f)
            new_v = new_values.get(f)
            if old_v != new_v:
                changes.append({"field": f, "old_value": old_v, "new_value": new_v})

        if not changes:
            raise ValueError("No changes detected; manual update requires at least one modified field.")

        overrides = self.data.setdefault("manual_overrides", {})
        overrides[record_key] = {
            "record_key": record_key,
            "vendor_number": new_values.get("vendor_number", ""),
            "vendor_name": new_values.get("vendor_name", ""),
            "sfx_balance": new_values.get("sfx_balance"),
            "amwpl_balance": new_values.get("amwpl_balance"),
            "difference": new_values.get("difference"),
            "remarks": new_values.get("remarks", ""),
            "remarks1": new_values.get("remarks1", ""),
            "updated_by": updated_by or "Finance User",
            "updated_at": ts,
        }

        event = {
            "timestamp": ts,
            "action": "MANUAL_UPDATE",
            "record_key": record_key,
            "safexpress_vendor_name": new_values.get("vendor_name", ""),
            "assetmax_vendor_name": "",
            "confidence": 100,
            "updated_by": updated_by or "Finance User",
            "changes": changes,
            "note": "; ".join(f"{c['field']}: '{c['old_value']}' -> '{c['new_value']}'" for c in changes),
        }
        self.data["audit_log"].insert(0, event)
        self.data["audit_log"] = self.data["audit_log"][:500]
        self._save()
        return event

    def get_manual_overrides(self) -> dict[str, Any]:
        return self.data.get("manual_overrides", {})

    def record_bill_attachment(
        self,
        record_key: str,
        filename: str,
        stored_name: str,
        vendor_name: str = "",
    ) -> dict[str, Any]:
        ts = datetime.now(timezone.utc).isoformat()
        att = {
            "record_key": record_key,
            "filename": filename,
            "stored_name": stored_name,
            "uploaded_at": ts,
        }
        self.data.setdefault("bill_attachments", {})[record_key] = att
        self.data["audit_log"].insert(
            0,
            {
                "timestamp": ts,
                "action": "BILL_UPLOADED",
                "record_key": record_key,
                "safexpress_vendor_name": vendor_name,
                "assetmax_vendor_name": "",
                "confidence": 100,
                "note": f"Bill attached: {filename}",
            },
        )
        self.data["audit_log"] = self.data["audit_log"][:500]
        self._save()
        return att

    def get_bill_attachments(self) -> dict[str, Any]:
        return self.data.get("bill_attachments", {})

    def record_vendor_ledger(
        self,
        vendor_name: str,
        filename: str,
        lines: list[dict[str, Any]],
        total: float,
        meta: dict[str, Any] | None = None,
        total_dr: float | None = None,
        total_cr: float | None = None,
        merge: bool = False,
    ) -> dict[str, Any]:
        ts = datetime.now(timezone.utc).isoformat()
        key = _norm_key(vendor_name)
        existing = self.data.get("vendor_ledgers", {}).get(key)
        history = list(existing.get("history", [])) if existing else []

        final_lines = list(lines)
        final_total = total
        final_dr = total_dr if total_dr is not None else 0.0
        final_cr = total_cr if total_cr is not None else 0.0
        action_name = "VENDOR_LEDGER_UPLOADED"

        if merge and existing and existing.get("lines"):
            action_name = "VENDOR_LEDGER_UPDATED"
            merged: list[dict[str, Any]] = [dict(x) for x in existing["lines"]]

            def _line_sig(ln: dict[str, Any]) -> tuple[Any, ...]:
                return (
                    str(ln.get("accounting_date") or ln.get("invoice_date") or "").strip().lower(),
                    str(ln.get("invoice_number") or "").strip().lower(),
                    str(ln.get("invoice_type") or "").strip().lower(),
                    round(float(ln.get("dr_val") or ln.get("invoice_amount") or 0.0), 2),
                    round(float(ln.get("cr_val") or ln.get("applied_amount") or 0.0), 2),
                )

            sig_to_idx = {_line_sig(ln): idx for idx, ln in enumerate(merged)}
            for new_ln in lines:
                sig = _line_sig(new_ln)
                if sig in sig_to_idx:
                    merged[sig_to_idx[sig]] = dict(new_ln)
                else:
                    sig_to_idx[sig] = len(merged)
                    merged.append(dict(new_ln))

            for idx, ln in enumerate(merged, start=1):
                ln["row_index"] = idx
            final_lines = merged

            # Recompute totals from merged lines
            has_drcr = any("dr_val" in ln or "cr_val" in ln for ln in final_lines)
            if has_drcr:
                final_dr = round(sum(float(ln.get("dr_val") or 0.0) for ln in final_lines), 2)
                final_cr = round(sum(float(ln.get("cr_val") or 0.0) for ln in final_lines), 2)
                # Prefer the latest uploaded closing balance if new lines were appended, else Dr - Cr
                final_total = round(total, 2) if lines else round(final_dr - final_cr, 2)
            else:
                final_total = round(sum(float(ln.get("balance_amount") or 0.0) for ln in final_lines), 2)

        history.append({"filename": filename, "uploaded_at": ts, "line_count": len(lines), "merged": merge})
        entry = {
            "vendor_name": vendor_name,
            "filename": filename,
            "uploaded_at": ts,
            "lines": final_lines,
            "total": round(final_total, 2),
            "closing_balance": round(final_total, 2),
            "total_dr": round(final_dr, 2),
            "total_cr": round(final_cr, 2),
            "meta": meta or (existing.get("meta", {}) if existing else {}),
            "history": history[-20:],
        }
        self.data.setdefault("vendor_ledgers", {})[key] = entry
        self.data["audit_log"].insert(
            0,
            {
                "timestamp": ts,
                "action": action_name,
                "safexpress_vendor_name": vendor_name,
                "assetmax_vendor_name": "",
                "confidence": 100,
                "note": f"SafeXpress ledger {'updated/merged' if action_name == 'VENDOR_LEDGER_UPDATED' else 'saved'}: {filename} ({len(final_lines)} total lines)",
            },
        )
        self.data["audit_log"] = self.data["audit_log"][:500]
        self._save()
        return entry

    def get_vendor_ledger(self, vendor_name: str) -> dict[str, Any] | None:
        return self.data.get("vendor_ledgers", {}).get(_norm_key(vendor_name))

    def record_vendor_statement(
        self,
        vendor_name: str,
        filename: str,
        file_format: str,
        stored_filename: str,
        lines: list[dict[str, Any]],
        total_dr: float = 0.0,
        total_cr: float = 0.0,
        closing_balance: float = 0.0,
    ) -> dict[str, Any]:
        ts = datetime.now(timezone.utc).isoformat()
        key = _norm_key(vendor_name) or _norm_key(filename)
        entry = {
            "vendor_key": key,
            "vendor_name": vendor_name,
            "filename": filename,
            "file_format": file_format,
            "stored_filename": stored_filename,
            "uploaded_at": ts,
            "line_count": len(lines),
            "lines": lines,
            "total_dr": round(total_dr, 2),
            "total_cr": round(total_cr, 2),
            "closing_balance": round(closing_balance, 2),
        }
        self.data.setdefault("vendor_statements", {})[key] = entry
        if lines:
            # Also sync into vendor_ledgers so Vendor Ledger modal sees it automatically
            self.data.setdefault("vendor_ledgers", {})[key] = {
                "vendor_name": vendor_name,
                "filename": filename,
                "uploaded_at": ts,
                "lines": lines,
                "total": round(closing_balance, 2),
                "closing_balance": round(closing_balance, 2),
                "total_dr": round(total_dr, 2),
                "total_cr": round(total_cr, 2),
                "meta": {"supplier_name": vendor_name},
                "history": [{"filename": filename, "uploaded_at": ts, "line_count": len(lines), "merged": False}],
            }
        self.data["audit_log"].insert(
            0,
            {
                "timestamp": ts,
                "action": "VENDOR_STATEMENT_UPLOADED",
                "safexpress_vendor_name": vendor_name,
                "assetmax_vendor_name": "",
                "confidence": 100,
                "note": f"Vendor statement uploaded ({file_format}): {filename} ({len(lines)} lines)",
            },
        )
        self.data["audit_log"] = self.data["audit_log"][:500]
        self._save()
        return entry

    def list_vendor_statements(self) -> list[dict[str, Any]]:
        items = list(self.data.get("vendor_statements", {}).values())
        items.sort(key=lambda x: x.get("uploaded_at", ""), reverse=True)
        return items

    def add_gst_evidence(
        self,
        gstin: str,
        filename: str,
        stored_filename: str,
        note: str = "",
    ) -> list[dict[str, Any]]:
        g = (gstin or "").strip().upper()
        if not g:
            raise ValueError("GSTIN is required.")
        ts = datetime.now(timezone.utc).isoformat()
        store = self.data.setdefault("gst_evidence", {})
        items = list(store.get(g) or [])
        items.insert(
            0,
            {
                "filename": filename,
                "stored_filename": stored_filename,
                "note": (note or "").strip(),
                "uploaded_at": ts,
            },
        )
        store[g] = items
        self._save()
        return items

    def list_gst_evidence(self, gstin: str) -> list[dict[str, Any]]:
        g = (gstin or "").strip().upper()
        return list((self.data.get("gst_evidence") or {}).get(g) or [])

    def delete_gst_evidence(self, gstin: str, stored_filename: str) -> tuple[bool, list[dict[str, Any]]]:
        g = (gstin or "").strip().upper()
        store = self.data.setdefault("gst_evidence", {})
        items = list(store.get(g) or [])
        new_items = [x for x in items if x.get("stored_filename") != stored_filename]
        if len(new_items) == len(items):
            return False, items
        store[g] = new_items
        self._save()
        return True, new_items

    def delete_vendor_statement(self, vendor_key: str) -> bool:
        store = self.data.get("vendor_statements", {})
        if vendor_key in store:
            del store[vendor_key]
            self._save()
            return True
        return False

    def get_vendor_group(self, sx_name: str) -> dict[str, Any] | None:
        return self.data.get("vendor_groups", {}).get(_norm_key(sx_name))

    def save_vendor_group(self, sx_name: str, am_names: list[str], group_name: str = "") -> dict[str, Any]:
        key = _norm_key(sx_name)
        if not key:
            raise ValueError("SafeXpress Vendor Name is required.")
        clean_am = [a.strip() for a in am_names if a and a.strip()]
        if not clean_am:
            raise ValueError("At least one Assetmax Tally ledger name is required.")
        ts = datetime.now(timezone.utc).isoformat()
        entry = {
            "key": key,
            "sx_name": sx_name.strip(),
            "group_name": (group_name or sx_name).strip(),
            "am_names": clean_am,
            "updated_at": ts,
        }
        self.data.setdefault("vendor_groups", {})[key] = entry
        self.data["audit_log"].insert(
            0,
            {
                "timestamp": ts,
                "action": "GROUP_MATCHED",
                "safexpress_vendor_name": entry["sx_name"],
                "assetmax_vendor_name": f"{entry['group_name']} ({len(clean_am)} ledgers)",
                "confidence": 100,
                "note": ", ".join(clean_am),
            },
        )
        self.data["audit_log"] = self.data["audit_log"][:500]
        self._save()
        return entry

    def delete_vendor_group(self, key: str) -> bool:
        groups = self.data.get("vendor_groups", {})
        if key in groups:
            del groups[key]
            self._save()
            return True
        return False

    def get_state(self) -> dict[str, Any]:
        return {
            "approved_mappings": list(self.data["approved_mappings"].values()),
            "vendor_groups": list(self.data.get("vendor_groups", {}).values()),
            "rejected_count": len(self.data["rejected_pairs"]),
            "safexpress_vendor_master": list(self.data.get("safexpress_vendor_master", {}).values()),
            "manual_overrides": list(self.data.get("manual_overrides", {}).values()),
            "audit_log": self.data["audit_log"],
        }
