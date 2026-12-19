"""Date- and month-indexed report storage for VENDOR MANAGEMENT SYSTEM (VMS)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_REPORTS_DIR = Path(__file__).resolve().parent.parent / "data" / "reports"


class ReportStore:
    """Stores and retrieves reconciliation reports indexed by date and month."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or DEFAULT_REPORTS_DIR
        self.index_path = self.base_dir / "index.json"
        self._items: list[dict[str, Any]] = []
        self._load_index()

    def _load_index(self) -> None:
        if self.index_path.exists():
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self._items = data
            except Exception:
                self._items = []

    def _save_index(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(self._items, indent=2), encoding="utf-8")

    def save_report(
        self,
        payload: dict[str, Any],
        report_date: str,
        title: str = "",
    ) -> dict[str, Any]:
        """Save a reconciliation report snapshot indexed by date (YYYY-MM-DD) and month (YYYY-MM)."""
        clean_date = (report_date or "").strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        report_month = clean_date[:7] if len(clean_date) >= 7 else datetime.now(timezone.utc).strftime("%Y-%m")
        report_id = f"{clean_date}_{uuid.uuid4().hex[:8]}"
        saved_at = datetime.now(timezone.utc).isoformat()

        summary = payload.get("summary", {})
        meta = {
            "report_id": report_id,
            "report_date": clean_date,
            "report_month": report_month,
            "title": title.strip() or f"Reconciliation {clean_date}",
            "saved_at": saved_at,
            "total_rows": summary.get("total_rows", len(payload.get("rows", []))),
            "safexpress_total_amount": summary.get("safexpress_total_amount", 0.0),
            "assetmax_total_amount": summary.get("assetmax_total_amount", 0.0),
            "net_difference": summary.get("net_difference", 0.0),
        }

        self.base_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = self.base_dir / f"{report_id}.json"
        snapshot_data = dict(payload)
        snapshot_data["report_meta"] = meta
        snapshot_path.write_text(json.dumps(snapshot_data), encoding="utf-8")

        self._items.insert(0, meta)
        self._save_index()
        return meta

    def list_reports(
        self,
        month: str | None = None,
        date: str | None = None,
    ) -> list[dict[str, Any]]:
        """List saved reports, optionally filtered by month (YYYY-MM) or date (YYYY-MM-DD)."""
        items = self._items
        if month:
            items = [i for i in items if i.get("report_month") == month.strip()]
        if date:
            items = [i for i in items if i.get("report_date") == date.strip()]
        return items

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        safe_id = Path(report_id).name
        snapshot_path = self.base_dir / f"{safe_id}.json"
        if not snapshot_path.exists():
            return None
        return json.loads(snapshot_path.read_text(encoding="utf-8"))

    def delete_report(self, report_id: str) -> bool:
        safe_id = Path(report_id).name
        before = len(self._items)
        self._items = [i for i in self._items if i.get("report_id") != safe_id]
        snapshot_path = self.base_dir / f"{safe_id}.json"
        if snapshot_path.exists():
            snapshot_path.unlink()
        if len(self._items) != before:
            self._save_index()
            return True
        return False
