"""Extract vendor contact details (Name, Mobile, Email, GSTIN) from emails or local Outlook."""

from __future__ import annotations

import email
import re
from email import policy
from typing import Any

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?91[\s\-]?)?(?:0)?([6-9]\d{4}[\s\-]?\d{5}|[6-9]\d{9})\b")
_GSTIN_RE = re.compile(r"\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b", re.IGNORECASE)
_FROM_HDR_RE = re.compile(r'From:\s*(?:"?([^"<\r\n]+?)"?\s*)?<?([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})>?', re.IGNORECASE)
_SIGNOFF_RE = re.compile(
    r"(?:thanks\s*(?:&|and)\s*regards|warm\s*regards|best\s*regards|kind\s*regards|regards|yours\s*truly|sincerely)[,:\s]*\r?\n+\s*([A-Za-z][A-Za-z .\-'&]{1,45})",
    re.IGNORECASE,
)

_SKIP_EMAIL_PARTS = ("noreply", "no-reply", "mailer-daemon", "postmaster", "donotreply", "notification", "bounce")


def _clean_phone(raw: str) -> str:
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) > 10:
        digits = digits[-10:]
    return digits if len(digits) == 10 and digits[0] in "6789" else ""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _match_vendor_name(haystack: str, known_vendors: list[str] | None) -> str:
    if not known_vendors:
        return ""
    h_norm = _norm(haystack)
    if not h_norm:
        return ""
    best = ""
    best_score = 0
    for v in known_vendors:
        vn = _norm(v)
        if len(vn) < 4:
            continue
        if vn in h_norm:
            score = len(vn) + 50
            if score > best_score:
                best_score = score
                best = v
            continue
        tokens = [t for t in vn.split() if len(t) >= 4 and t not in {"pvt", "ltd", "limited", "private", "india", "company", "services", "enterprises", "enterprise"}]
        if tokens:
            hits = sum(1 for t in tokens if t in h_norm)
            if hits == len(tokens) or (hits >= 2 and hits / len(tokens) >= 0.6):
                score = hits * 10
                if score > best_score:
                    best_score = score
                    best = v
    return best


def _extract_from_message_parts(
    sender_name: str,
    sender_email: str,
    body_text: str,
    subject: str = "",
    known_vendors: list[str] | None = None,
    source: str = "Email",
) -> list[dict[str, Any]]:
    full_text = f"{sender_name}\n{sender_email}\n{subject}\n{body_text or ''}"

    emails: list[str] = []
    if sender_email and not any(p in sender_email.lower() for p in _SKIP_EMAIL_PARTS):
        emails.append(sender_email.strip().lower())
    for m in _EMAIL_RE.findall(body_text or ""):
        em = m.strip().lower()
        if any(p in em for p in _SKIP_EMAIL_PARTS):
            continue
        if em not in emails:
            emails.append(em)

    phones: list[str] = []
    for m in _PHONE_RE.findall(body_text or ""):
        ph = _clean_phone(m)
        if ph and ph not in phones:
            phones.append(ph)

    gstins: list[str] = []
    for m in _GSTIN_RE.findall(full_text):
        g = m.upper()
        if g not in gstins:
            gstins.append(g)

    if not emails and not phones and not gstins:
        return []

    person = (sender_name or "").strip().strip('"').strip("'")
    if not person or "@" in person:
        sm = _SIGNOFF_RE.search(body_text or "")
        if sm:
            cand = sm.group(1).strip()
            if len(cand) >= 2 and not cand.lower().startswith(("http", "www", "sent from")):
                person = cand

    matched_vendor = _match_vendor_name(full_text, known_vendors)
    domain_hint = ""
    if emails:
        dom = emails[0].split("@", 1)[-1].split(".")[0]
        if dom not in {"gmail", "yahoo", "hotmail", "outlook", "rediffmail", "icloud", "live"}:
            domain_hint = dom.upper()

    primary_vendor = matched_vendor or (person if person else domain_hint) or (emails[0].split("@")[0] if emails else "")
    return [
        {
            "vendor_name": primary_vendor,
            "contact_person": person,
            "contact_no": phones[0] if phones else "",
            "email_id": emails[0] if emails else "",
            "gstin": gstins[0] if gstins else "",
            "source": source[:80],
            "matched_master": bool(matched_vendor),
        }
    ]


def extract_contacts_from_text(
    text: str,
    known_vendors: list[str] | None = None,
    source: str = "Pasted Text",
) -> list[dict[str, Any]]:
    """Extract vendor contacts from pasted email body, signature, or raw .eml text."""
    raw = (text or "").strip()
    if not raw:
        return []

    # Try RFC-822 / .eml parsing if headers present
    if raw.lower().startswith(("from:", "date:", "received:", "subject:", "mime-version:")):
        try:
            msg = email.message_from_string(raw, policy=policy.default)
            from_hdr = str(msg.get("From") or "")
            subj = str(msg.get("Subject") or "")
            m_from = _FROM_HDR_RE.search(f"From: {from_hdr}")
            s_name = (m_from.group(1) or "").strip() if m_from else ""
            s_email = (m_from.group(2) or "").strip() if m_from else ""
            body_part = msg.get_body(preferencelist=("plain", "html"))
            body_txt = body_part.get_content() if body_part else raw
            res = _extract_from_message_parts(s_name, s_email, str(body_txt), subject=subj, known_vendors=known_vendors, source=subj or source)
            if res:
                return res
        except Exception:
            pass

    # Multi-block / line fallback: extract every unique email & phone found
    from_m = _FROM_HDR_RE.search(raw)
    s_name = (from_m.group(1) or "").strip() if from_m else ""
    s_email = (from_m.group(2) or "").strip() if from_m else ""
    return _extract_from_message_parts(s_name, s_email, raw, known_vendors=known_vendors, source=source)


def extract_contacts_from_eml_bytes(
    content: bytes,
    filename: str = "email.eml",
    known_vendors: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Parse an uploaded .eml / .txt file and extract vendor contact details."""
    try:
        msg = email.message_from_bytes(content, policy=policy.default)
        from_hdr = str(msg.get("From") or "")
        subj = str(msg.get("Subject") or filename)
        m_from = _FROM_HDR_RE.search(f"From: {from_hdr}")
        s_name = (m_from.group(1) or "").strip() if m_from else ""
        s_email = (m_from.group(2) or "").strip() if m_from else ""
        body_part = msg.get_body(preferencelist=("plain", "html"))
        body_txt = body_part.get_content() if body_part else content.decode("utf-8", errors="ignore")
        res = _extract_from_message_parts(s_name, s_email, str(body_txt), subject=subj, known_vendors=known_vendors, source=subj or filename)
        if res:
            return res
    except Exception:
        pass
    return extract_contacts_from_text(content.decode("utf-8", errors="ignore"), known_vendors=known_vendors, source=filename)


def scan_outlook_contacts(
    known_vendors: list[str] | None = None,
    max_messages: int = 150,
    folder_name: str = "Inbox",
    search_filter: str = "",
) -> dict[str, Any]:
    """Read-only scan of local Microsoft Outlook desktop mailbox for vendor contact details."""
    try:
        import pythoncom
        import win32com.client
    except Exception as exc:
        raise RuntimeError(f"Outlook COM support unavailable: {exc}") from exc

    pythoncom.CoInitialize()
    try:
        outlook = win32com.client.Dispatch("Outlook.Application")
        ns = outlook.GetNamespace("MAPI")
        # 6 = olFolderInbox, 5 = olFolderSentMail
        folder_low = (folder_name or "inbox").strip().lower()
        if "sent" in folder_low:
            folder = ns.GetDefaultFolder(5)
        else:
            folder = ns.GetDefaultFolder(6)

        # Match custom subfolder under Inbox if requested (e.g., "Purchase", "Accounts")
        if folder_low not in {"inbox", "sent", "sent items", "sent mail"}:
            for sub in folder.Folders:
                if folder_low in str(sub.Name).lower():
                    folder = sub
                    break

        items = folder.Items
        items.Sort("[ReceivedTime]", True)

        q = (search_filter or "").strip().lower()
        results: list[dict[str, Any]] = []
        seen: set[str] = set()
        scanned = 0
        limit = max(10, min(500, int(max_messages or 150)))

        for msg in items:
            if scanned >= limit:
                break
            try:
                if getattr(msg, "Class", 0) != 43:  # olMail
                    continue
                scanned += 1
                subj = str(getattr(msg, "Subject", "") or "")
                s_name = str(getattr(msg, "SenderName", "") or "")
                s_email = str(getattr(msg, "SenderEmailAddress", "") or "")
                body = str(getattr(msg, "Body", "") or "")[:4000]
                if q and q not in f"{subj} {s_name} {s_email} {body}".lower():
                    continue
                # For Exchange internal addresses (/O=...), look for email inside body
                if s_email.startswith("/"):
                    s_email = ""
                extracted = _extract_from_message_parts(
                    sender_name=s_name,
                    sender_email=s_email,
                    body_text=body,
                    subject=subj,
                    known_vendors=known_vendors,
                    source=f"Outlook: {subj[:55]}" if subj else "Outlook",
                )
                for row in extracted:
                    key = (row.get("email_id") or "") + "|" + (row.get("contact_no") or "")
                    if key == "|" or key in seen:
                        continue
                    seen.add(key)
                    results.append(row)
            except Exception:
                continue

        # Sort matched SafeXpress vendors first
        results.sort(key=lambda x: (0 if x.get("matched_master") else 1, (x.get("vendor_name") or "").lower()))
        return {
            "ok": True,
            "folder": str(getattr(folder, "Name", folder_name)),
            "scanned": scanned,
            "found": len(results),
            "contacts": results,
        }
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass
