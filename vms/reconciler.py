"""AI-powered vendor reconciliation engine for VMS (SafeXpress vs Assetmax)."""

from __future__ import annotations

import difflib
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

from vms.parser import ParsedRecord, ParsedSource

if TYPE_CHECKING:
    from vms.audit_store import AuditStore

STATUS_MATCHED = "Matched"
STATUS_AMOUNT_MISMATCH = "Amount Mismatch"
STATUS_MISSING_IN_SAFEXPRESS = "Missing in SafeXpress"
STATUS_MISSING_IN_ASSETMAX = "Missing in Assetmax"

REVIEW_AUTO_MATCHED = "Auto-Matched"
REVIEW_PENDING_VERIFICATION = "Pending Verification"
REVIEW_MANUAL_VERIFICATION = "Manual Verification"
REVIEW_UNMATCHED = "Unmatched"

LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "llc",
    "ltd",
    "limited",
    "corp",
    "corporation",
    "co",
    "company",
    "plc",
    "pvt",
    "private",
    "llp",
    "lp",
    "gmbh",
    "sa",
    "partnership",
}

ACCOUNTING_PHRASES = [
    "earnest money deposit",
    "security deposit",
    "vendor advance",
    "retention money",
]

ACCOUNTING_TOKENS = {
    "emd",
    "retention",
    "security",
    "advance",
    "deposit",
    "gst",
    "tds",
    "payable",
    "receivable",
    "holding",
    "a/c",
}

ABBREVIATION_MAP = {
    "intl": "international",
    "natl": "national",
    "trdg": "trading",
    "svcs": "services",
    "svc": "service",
    "eng": "engineering",
    "engg": "engineering",
    "mfg": "manufacturing",
    "ind": "industrial",
    "indl": "industrial",
    "tech": "technologies",
    "ent": "enterprises",
    "dist": "distributors",
    "log": "logistics",
    "sol": "solutions",
    "soln": "solutions",
    "sys": "systems",
    "mktg": "marketing",
    "assoc": "associates",
    "bros": "brothers",
    "mgmt": "management",
    "comm": "communications",
    "equip": "equipment",
    "chem": "chemicals",
    "pharma": "pharmaceuticals",
}

AMOUNT_TOLERANCE = 0.005


def normalize_name(name: str | None) -> str:
    """Normalize vendor name for exact comparison (trim, collapse spaces, casefold)."""
    if not name:
        return ""
    return re.sub(r"\s+", " ", name.strip()).casefold()


def normalize_minor_punctuation(name: str | None) -> str:
    """Normalize minor punctuation differences (& -> and, strip dots/commas/hyphens)."""
    norm = normalize_name(name)
    if not norm:
        return ""
    norm = norm.replace("&", " and ")
    norm = re.sub(r"[.,'\"/\\\-_()]+", " ", norm)
    return re.sub(r"\s+", " ", norm).strip()


def normalize_semantic_tokens(name: str | None) -> list[str]:
    """Expand abbreviations and strip legal suffixes for semantic matching."""
    norm = normalize_minor_punctuation(name)
    if not norm:
        return []
    tokens: list[str] = []
    for tok in norm.split():
        if tok in LEGAL_SUFFIXES:
            continue
        expanded = ABBREVIATION_MAP.get(tok, tok)
        tokens.append(expanded)
    return tokens


def extract_vendor_identity(name: str | None) -> dict[str, Any]:
    """Extract core vendor identity, core token key, and accounting-related descriptions.

    Preserves original name while separating accounting suffixes/prefixes such as
    EMD, Retention, Security Deposit, Advance, GST, TDS, Payable, Receivable, Holding.
    """
    original = (name or "").strip()
    if not original:
        return {
            "original": "",
            "core_identity": "",
            "core_key": "",
            "core_tokens": [],
            "accounting_tags": [],
        }

    detected_tags: list[str] = []
    working = normalize_minor_punctuation(original)

    for phrase in ACCOUNTING_PHRASES:
        if re.search(rf"\b{re.escape(phrase)}\b", working):
            detected_tags.append(phrase.title())
            working = re.sub(rf"\b{re.escape(phrase)}\b", " ", working)

    raw_tokens = working.split()
    core_tokens: list[str] = []
    display_tokens: list[str] = []

    for tok in raw_tokens:
        if tok in ACCOUNTING_TOKENS:
            tag_label = tok.upper() if tok in {"emd", "gst", "tds"} else tok.title()
            if tag_label not in detected_tags:
                detected_tags.append(tag_label)
            continue
        if tok in LEGAL_SUFFIXES:
            continue
        expanded = ABBREVIATION_MAP.get(tok, tok)
        core_tokens.append(expanded)
        display_tokens.append(tok.upper() if len(tok) <= 3 and tok.isalpha() else tok.title())

    core_identity = " ".join(display_tokens).strip()
    core_key = " ".join(core_tokens).strip()
    return {
        "original": original,
        "core_identity": core_identity or original,
        "core_key": core_key,
        "core_tokens": core_tokens,
        "accounting_tags": detected_tags,
    }


def classify_ledger_type(accounting_tags: list[str]) -> str:
    """Classify a vendor record into Normal, EMD, Retention, Security Deposit, or Other Ledger."""
    if not accounting_tags:
        return "Normal Ledger"
    joined = " ".join(t.lower() for t in accounting_tags)
    if "emd" in joined or "earnest money" in joined:
        return "EMD Ledger"
    if "retention" in joined:
        return "Retention Ledger"
    if "security" in joined:
        return "Security Deposit Ledger"
    if "advance" in joined:
        return "Advance Ledger"
    if "deposit" in joined:
        return "Deposit Ledger"
    return f"{accounting_tags[0]} Ledger"


def loose_name_key(name: str | None) -> str:
    return " ".join(normalize_semantic_tokens(name))


def normalize_number(num: str | None) -> str:
    if not num:
        return ""
    return re.sub(r"\s+", "", num.strip()).casefold()


def score_vendor_pair(
    sx: ParsedRecord,
    am: ParsedRecord,
    audit_store: AuditStore | None = None,
) -> tuple[int, str, str]:
    """Compute AI confidence score (0-100), method label, and explanation."""
    sx_name = sx.vendor_name or ""
    am_name = am.vendor_name or ""

    if audit_store is not None:
        if sx_name and am_name and audit_store.is_rejected(sx_name, am_name):
            return 0, "Rejected", "Previously rejected by user"
        if sx_name and am_name and audit_store.is_approved(sx_name, am_name):
            return 100, "Historical Approved Mapping", "Matched via previously approved mapping"

    na = normalize_name(sx_name)
    nb = normalize_name(am_name)
    if na and nb and na == nb:
        return 100, "Exact Match", "Exact normalized vendor name match"

    pa = normalize_minor_punctuation(sx_name)
    pb = normalize_minor_punctuation(am_name)
    if pa and pb and pa == pb:
        return 97, "Punctuation Normalized", "Matched after minor punctuation normalization"

    sx_id = extract_vendor_identity(sx_name)
    am_id = extract_vendor_identity(am_name)
    has_acct_tag = bool(sx_id["accounting_tags"] or am_id["accounting_tags"])

    # If either side carries an accounting description (EMD, Retention, Security Deposit, etc.),
    # never auto-merge (>=95%); cap at 88% so it requires user review at the ledger level.
    if sx_id["core_key"] and am_id["core_key"] and sx_id["core_key"] == am_id["core_key"]:
        if has_acct_tag:
            tags = ", ".join(sx_id["accounting_tags"] + am_id["accounting_tags"])
            return (
                88,
                "Accounting Suffix Detection",
                f"Possible same vendor – {sx_id['core_identity']} (accounting description: {tags}; separate ledger review)",
            )
        return 95, "Abbreviation & Suffix Normalized", "Matched after abbreviation & company suffix normalization"

    # Check fuzzy similarity on core identity when accounting tags are present
    if has_acct_tag and sx_id["core_tokens"] and am_id["core_tokens"]:
        core_sim = difflib.SequenceMatcher(None, sx_id["core_key"], am_id["core_key"]).ratio()
        if core_sim >= 0.80:
            pct = min(87, int(round(core_sim * 90)))
            tags = ", ".join(sx_id["accounting_tags"] + am_id["accounting_tags"])
            return (
                pct,
                "Accounting Suffix + Fuzzy",
                f"Possible same vendor – {sx_id['core_identity']} (accounting description: {tags})",
            )

    ta = sx_id["core_tokens"]
    tb = am_id["core_tokens"]
    sa = sx_id["core_key"]
    sb = am_id["core_key"]

    # Vendor number match check
    sx_num = normalize_number(sx.vendor_number)
    am_num = normalize_number(am.vendor_number)
    if sx_num and am_num and sx_num == am_num:
        if sa and sb:
            tok_sim = difflib.SequenceMatcher(None, sa, sb).ratio()
            if tok_sim >= 0.70:
                return 96, "Vendor Number + Name", f"Matched by vendor number '{sx.vendor_number}' and similar name"
        return 88, "Vendor Number Match", f"Matched by vendor number '{sx.vendor_number}', but names differ"

    if not na or not nb:
        return 0, "Blank Name", "Cannot match blank vendor name"

    # Fuzzy + semantic token similarity
    raw_seq = difflib.SequenceMatcher(None, na, nb).ratio()
    sem_seq = difflib.SequenceMatcher(None, sa, sb).ratio() if (sa and sb) else 0.0
    sorted_seq = (
        difflib.SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
        if (ta and tb)
        else 0.0
    )
    set_a, set_b = set(ta), set(tb)
    jaccard = (len(set_a & set_b) / len(set_a | set_b)) if (set_a | set_b) else 0.0
    containment = (
        (len(set_a & set_b) / min(len(set_a), len(set_b)))
        if (set_a and set_b)
        else 0.0
    )

    # Acronym check (e.g. "IBM" vs "International Business Machines")
    acronym_bonus = 0.0
    if len(ta) == 1 and len(tb) > 1 and ta[0] == "".join(w[0] for w in tb):
        acronym_bonus = 0.88
    elif len(tb) == 1 and len(ta) > 1 and tb[0] == "".join(w[0] for w in ta):
        acronym_bonus = 0.88

    blended = max(
        acronym_bonus,
        0.35 * sem_seq + 0.30 * sorted_seq + 0.20 * jaccard + 0.15 * raw_seq,
        0.75 * containment + 0.25 * sem_seq if min(len(set_a), len(set_b)) >= 2 else 0.0,
    )
    pct = min(94, int(round(blended * 100)))
    return pct, "AI Semantic & Fuzzy", f"AI similarity score {pct}%"


def name_similarity(a: str | None, b: str | None) -> float:
    na = normalize_name(a)
    nb = normalize_name(b)
    if not na or not nb:
        return 0.0
    la = loose_name_key(a)
    lb = loose_name_key(b)
    if la and lb and la == lb:
        return 0.96
    raw_ratio = difflib.SequenceMatcher(None, na, nb).ratio()
    loose_ratio = difflib.SequenceMatcher(None, la, lb).ratio() if (la and lb) else 0.0
    return max(raw_ratio, loose_ratio)


@dataclass
class ReconciliationRow:
    """Single row in the consolidated comparison and AI review table."""

    serial_number: int
    vendor_number: str
    safexpress_vendor_name: str
    safexpress_amount: float | None
    assetmax_vendor_name: str
    assetmax_amount: float | None
    difference: float | None
    match_status: str
    confidence: int = 0
    match_method: str = ""
    review_state: str = REVIEW_UNMATCHED
    needs_review: bool = False
    review_reasons: list[str] = field(default_factory=list)
    normalized_identity: str = ""
    ledger_type: str = "Normal Ledger"
    accounting_tags: list[str] = field(default_factory=list)
    record_key: str = ""
    remarks: str = ""
    remarks1: str = ""
    manually_updated: bool = False
    updated_by: str = ""
    updated_at: str = ""
    bill_filename: str = ""
    bill_url: str = ""
    suggested_assetmax_name: str = ""
    suggested_assetmax_amount: float | None = None
    safexpress_row: int | None = None
    assetmax_row: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReconciliationResult:
    """Full reconciliation output including rows, KPIs, alerts, and assumptions."""

    rows: list[ReconciliationRow]
    summary: dict[str, Any]
    assumptions: list[str]
    source_meta: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "rows": [r.to_dict() for r in self.rows],
            "summary": self.summary,
            "assumptions": self.assumptions,
            "source_meta": self.source_meta,
        }


def _append_amount_issues(
    reasons: list[str],
    sx: ParsedRecord | None,
    am: ParsedRecord | None,
) -> None:
    if sx is not None and sx.amount is None:
        if sx.amount_invalid:
            reasons.append(f"Invalid SafeXpress amount '{sx.raw_amount}'")
        else:
            reasons.append("Blank SafeXpress amount")
    if am is not None and am.amount is None:
        if am.amount_invalid:
            reasons.append(f"Invalid Assetmax amount '{am.raw_amount}'")
        else:
            reasons.append("Blank Assetmax amount")


def _build_paired_row(
    sx: ParsedRecord,
    am: ParsedRecord,
    confidence: int,
    method: str,
    review_state: str,
    extra_reasons: list[str] | None = None,
) -> ReconciliationRow:
    reasons = list(extra_reasons or [])
    _append_amount_issues(reasons, sx, am)

    if sx.amount is None or am.amount is None:
        status = STATUS_AMOUNT_MISMATCH
        diff = None
    else:
        diff = round(sx.amount - am.amount, 2)
        if abs(diff) <= AMOUNT_TOLERANCE:
            diff = 0.0
            status = STATUS_MATCHED
        else:
            status = STATUS_AMOUNT_MISMATCH

    vendor_num = sx.vendor_number or am.vendor_number or ""
    sx_id = extract_vendor_identity(sx.vendor_name)
    am_id = extract_vendor_identity(am.vendor_name)
    norm_identity = sx_id["core_identity"] or am_id["core_identity"]
    acct_tags = list(dict.fromkeys(sx_id["accounting_tags"] + am_id["accounting_tags"]))

    return ReconciliationRow(
        serial_number=0,
        vendor_number=vendor_num,
        safexpress_vendor_name=sx.vendor_name or "",
        safexpress_amount=sx.amount,
        assetmax_vendor_name=am.vendor_name or "",
        assetmax_amount=am.amount,
        difference=diff,
        match_status=status,
        confidence=confidence,
        match_method=method,
        review_state=review_state,
        needs_review=len(reasons) > 0 or review_state != REVIEW_AUTO_MATCHED,
        review_reasons=reasons,
        normalized_identity=norm_identity,
        ledger_type=classify_ledger_type(acct_tags),
        accounting_tags=acct_tags,
        safexpress_row=sx.row_index,
        assetmax_row=am.row_index,
    )


def _suggest_remarks(row: ReconciliationRow) -> str:
    """Suggest initial Remarks status from reconciliation status, ledger type, and balances."""
    tags_low = " ".join(t.lower() for t in row.accounting_tags)
    if "advance" in tags_low:
        return "Advance"
    if row.ledger_type and row.ledger_type != "Normal Ledger":
        return "Ledger"
    if row.match_status == STATUS_MATCHED:
        return "Matched"
    if row.match_status == STATUS_MISSING_IN_ASSETMAX:
        return "Not in Books"
    if row.match_status == STATUS_MISSING_IN_SAFEXPRESS:
        if (row.safexpress_amount is None or row.safexpress_amount == 0) and (
            row.assetmax_amount is not None and row.assetmax_amount > 0
        ):
            return "Not in SafeXpress"
        return "Not in SafeXpress"
    if row.match_status == STATUS_AMOUNT_MISMATCH:
        if (row.safexpress_amount is None or row.safexpress_amount == 0) and (
            row.assetmax_amount is not None and row.assetmax_amount > 0
        ):
            return "Invoice Not Booked by SFX"
        return "Disputed"
    return "Disputed"


def _apply_manual_overrides(
    rows: list[ReconciliationRow],
    audit_store: AuditStore | None,
) -> None:
    """Overlay persisted manual updates onto reconciled rows without mutating source files."""
    overrides = audit_store.get_manual_overrides() if audit_store is not None else {}
    bills = audit_store.get_bill_attachments() if audit_store is not None else {}
    for row in rows:
        name_part = row.safexpress_vendor_name or row.assetmax_vendor_name or ""
        row.record_key = f"sx:{row.safexpress_row or 0}|am:{row.assetmax_row or 0}|{normalize_name(name_part)}"
        row.remarks = _suggest_remarks(row)
        row.remarks1 = "; ".join(row.review_reasons) if row.review_reasons else row.match_method

        att = bills.get(row.record_key)
        if att:
            row.bill_filename = att.get("filename", "")
            stored = att.get("stored_name", "")
            if stored:
                row.bill_url = f"/api/reconciliation/bill/{stored}"

        ov = overrides.get(row.record_key)
        if ov:
            row.vendor_number = ov.get("vendor_number", row.vendor_number)
            v_name = ov.get("vendor_name", "")
            if v_name:
                if row.safexpress_vendor_name or not row.assetmax_vendor_name:
                    row.safexpress_vendor_name = v_name
                else:
                    row.assetmax_vendor_name = v_name
            row.safexpress_amount = ov.get("sfx_balance")
            row.assetmax_amount = ov.get("amwpl_balance")
            if row.safexpress_amount is not None and row.assetmax_amount is not None:
                row.difference = round(row.safexpress_amount - row.assetmax_amount, 2)
            elif row.safexpress_amount is not None:
                row.difference = round(row.safexpress_amount, 2)
            elif row.assetmax_amount is not None:
                row.difference = round(-row.assetmax_amount, 2)
            else:
                row.difference = ov.get("difference")
            row.remarks = ov.get("remarks", row.remarks)
            row.remarks1 = ov.get("remarks1", row.remarks1)
            row.manually_updated = True
            row.updated_by = ov.get("updated_by", "")
            row.updated_at = ov.get("updated_at", "")


def reconcile_sources(
    safexpress: ParsedSource,
    assetmax: ParsedSource,
    vendor_master_map: dict[str, str] | None = None,
    audit_store: AuditStore | None = None,
) -> ReconciliationResult:
    """Reconcile SafeXpress and Assetmax parsed records with AI confidence scoring."""
    sx_records = safexpress.records
    am_records = assetmax.records

    if vendor_master_map:
        for r in am_records:
            if not r.vendor_number and r.vendor_name:
                mapped_num = vendor_master_map.get(normalize_name(r.vendor_name))
                if mapped_num:
                    r.vendor_number = mapped_num

    sx_used: set[int] = set()
    am_used: set[int] = set()
    paired_by_sx_idx: dict[int, ReconciliationRow] = {}
    extra_rows_sx: dict[int, ReconciliationRow] = {}
    extra_rows_am: dict[int, ReconciliationRow] = {}

    sx_by_name: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(sx_records):
        nk = normalize_name(r.vendor_name)
        if nk:
            sx_by_name[nk].append(i)

    am_by_name: dict[str, list[int]] = defaultdict(list)
    for j, r in enumerate(am_records):
        nk = normalize_name(r.vendor_name)
        if nk:
            am_by_name[nk].append(j)

    # Step 0A: Vendor Group Mappings (multiple Tally ledgers combined into one Group Name & matched)
    if audit_store is not None and hasattr(audit_store, "get_vendor_group"):
        for i, sx_rec in enumerate(sx_records):
            if i in sx_used or not sx_rec.vendor_name:
                continue
            grp = audit_store.get_vendor_group(sx_rec.vendor_name)
            if not grp:
                continue
            target_norms = {normalize_name(n) for n in (grp.get("am_names") or []) if normalize_name(n)}
            if not target_norms:
                continue
            matched_js: list[int] = []
            for j, am_r in enumerate(am_records):
                if j in am_used:
                    continue
                if normalize_name(am_r.vendor_name) in target_norms:
                    matched_js.append(j)
            if matched_js:
                total_am = round(sum(float(am_records[j].amount or 0.0) for j in matched_js), 2)
                joined_names = [am_records[j].vendor_name or "" for j in matched_js]
                grp_label = grp.get("group_name") or sx_rec.vendor_name
                grouped_am_rec = ParsedRecord(
                    row_index=am_records[matched_js[0]].row_index,
                    vendor_number=am_records[matched_js[0]].vendor_number,
                    vendor_name=f"{grp_label} [Group: {len(matched_js)} ledgers]",
                    amount=total_am,
                    raw_amount=str(total_am),
                )
                paired_by_sx_idx[i] = _build_paired_row(
                    sx_rec,
                    grouped_am_rec,
                    confidence=100,
                    method="Vendor Group Mapping",
                    review_state=REVIEW_AUTO_MATCHED,
                    extra_reasons=[f"Grouped {len(matched_js)} Tally ledgers: {' + '.join(joined_names)}"],
                )
                sx_used.add(i)
                for j in matched_js:
                    am_used.add(j)

    # Step 0: Historical Approved Mappings (100% confidence when unique & available)
    if audit_store is not None:
        for i, sx_rec in enumerate(sx_records):
            if i in sx_used or not sx_rec.vendor_name:
                continue
            target_am_name = audit_store.get_approved_target(sx_rec.vendor_name)
            if not target_am_name:
                continue
            am_candidates = [
                j
                for j in am_by_name.get(normalize_name(target_am_name), [])
                if j not in am_used
            ]
            if len(am_candidates) == 1:
                j = am_candidates[0]
                paired_by_sx_idx[i] = _build_paired_row(
                    sx_rec,
                    am_records[j],
                    confidence=100,
                    method="Historical Approved Mapping",
                    review_state=REVIEW_AUTO_MATCHED,
                    extra_reasons=["Matched via previously approved mapping"],
                )
                sx_used.add(i)
                am_used.add(j)

    # Step 1: High-confidence (95-100%) unique 1-to-1 auto-matches
    # Exact name -> Punctuation normalized -> Abbreviation/Suffix normalized -> Vendor Number + Name
    for i, sx_rec in enumerate(sx_records):
        if i in sx_used:
            continue
        nk = normalize_name(sx_rec.vendor_name)
        if nk and len(sx_by_name.get(nk, [])) > 1:
            continue  # Never auto-merge duplicates

        best_j: int | None = None
        best_score = 0
        best_method = ""
        best_reason = ""
        tie = False

        for j, am_rec in enumerate(am_records):
            if j in am_used:
                continue
            am_nk = normalize_name(am_rec.vendor_name)
            if am_nk and len(am_by_name.get(am_nk, [])) > 1:
                continue
            score, method, reason = score_vendor_pair(sx_rec, am_rec, audit_store)
            if score >= 95:
                if score > best_score:
                    best_score = score
                    best_j = j
                    best_method = method
                    best_reason = reason
                    tie = False
                elif score == best_score:
                    tie = True

        if best_j is not None and not tie:
            reasons = [] if best_score == 100 else [best_reason]
            sx_num_k = normalize_number(sx_rec.vendor_number)
            am_num_k = normalize_number(am_records[best_j].vendor_number)
            if sx_num_k and am_num_k and sx_num_k != am_num_k:
                reasons.append(
                    f"Vendor numbers differ ({sx_rec.vendor_number} vs {am_records[best_j].vendor_number})"
                )
            paired_by_sx_idx[i] = _build_paired_row(
                sx_rec,
                am_records[best_j],
                confidence=best_score,
                method=best_method,
                review_state=REVIEW_AUTO_MATCHED,
                extra_reasons=reasons,
            )
            sx_used.add(i)
            am_used.add(best_j)

    # Step 2: Remaining unmatched SafeXpress records (80-94% Pending Verification, <80% Manual/Unmatched)
    unmatched_sx = [i for i in range(len(sx_records)) if i not in sx_used]
    unmatched_am = [j for j in range(len(am_records)) if j not in am_used]

    for i in unmatched_sx:
        sx_rec = sx_records[i]
        reasons: list[str] = []
        nk = normalize_name(sx_rec.vendor_name)
        is_duplicate = False

        if not nk:
            reasons.append("Blank vendor name in SafeXpress")
        else:
            sx_count = len(sx_by_name.get(nk, []))
            am_count = len(am_by_name.get(nk, []))
            if sx_count > 1:
                is_duplicate = True
                reasons.append(
                    f"Duplicate vendor name in SafeXpress ({sx_count} records); not auto-merged"
                )
            if am_count > 1:
                is_duplicate = True
                reasons.append(
                    f"Duplicate vendor name in Assetmax ({am_count} records); ambiguous match"
                )
            elif am_count == 1 and sx_count > 1:
                reasons.append(
                    "Matching name exists in Assetmax, but SafeXpress has duplicate entries"
                )

        _append_amount_issues(reasons, sx_rec, None)

        best_score = 0
        best_method = "Unmatched"
        best_am: ParsedRecord | None = None

        if nk and not is_duplicate:
            for j in unmatched_am:
                cand = am_records[j]
                if not cand.vendor_name:
                    continue
                score, method, _ = score_vendor_pair(sx_rec, cand, audit_store)
                if score > best_score:
                    best_score = score
                    best_method = method
                    best_am = cand

        if best_am is not None and best_score >= 80:
            review_state = REVIEW_PENDING_VERIFICATION
            sx_id_info = extract_vendor_identity(sx_rec.vendor_name)
            if best_method.startswith("Accounting Suffix"):
                reasons.append(
                    f"Possible same vendor – {sx_id_info['core_identity']} ({best_score}%): '{best_am.vendor_name}' — awaiting ledger-level approval"
                )
            else:
                reasons.append(
                    f"Suggested match ({best_score}%): '{best_am.vendor_name}' — awaiting user approval"
                )
        elif best_am is not None and best_score >= 60:
            review_state = REVIEW_MANUAL_VERIFICATION
            reasons.append(
                f"Low-confidence candidate ({best_score}%): '{best_am.vendor_name}' — manual verification"
            )
        elif is_duplicate or len(reasons) > 0:
            review_state = REVIEW_MANUAL_VERIFICATION
        else:
            review_state = REVIEW_UNMATCHED

        sx_id_info = extract_vendor_identity(sx_rec.vendor_name)
        diff = round(sx_rec.amount, 2) if sx_rec.amount is not None else None
        extra_rows_sx[i] = ReconciliationRow(
            serial_number=0,
            vendor_number=sx_rec.vendor_number or "",
            safexpress_vendor_name=sx_rec.vendor_name or "",
            safexpress_amount=sx_rec.amount,
            assetmax_vendor_name="",
            assetmax_amount=None,
            difference=diff,
            match_status=STATUS_MISSING_IN_ASSETMAX,
            confidence=best_score,
            match_method=best_method,
            review_state=review_state,
            needs_review=review_state != REVIEW_UNMATCHED or len(reasons) > 0,
            review_reasons=reasons,
            normalized_identity=sx_id_info["core_identity"],
            ledger_type=classify_ledger_type(sx_id_info["accounting_tags"]),
            accounting_tags=sx_id_info["accounting_tags"],
            suggested_assetmax_name=best_am.vendor_name or "" if (best_am and best_score >= 60) else "",
            suggested_assetmax_amount=best_am.amount if (best_am and best_score >= 60) else None,
            safexpress_row=sx_rec.row_index,
            assetmax_row=best_am.row_index if (best_am and best_score >= 60) else None,
        )

    # Step 3: Remaining unmatched Assetmax records
    for j in unmatched_am:
        am_rec = am_records[j]
        reasons = []
        nk = normalize_name(am_rec.vendor_name)
        is_duplicate = False

        if not nk:
            reasons.append("Blank vendor name in Assetmax")
        else:
            am_count = len(am_by_name.get(nk, []))
            sx_count = len(sx_by_name.get(nk, []))
            if am_count > 1:
                is_duplicate = True
                reasons.append(
                    f"Duplicate vendor name in Assetmax ({am_count} records); not auto-merged"
                )
            if sx_count > 1:
                is_duplicate = True
                reasons.append(
                    f"Duplicate vendor name in SafeXpress ({sx_count} records); ambiguous match"
                )
            elif sx_count == 1 and am_count > 1:
                reasons.append(
                    "Matching name exists in SafeXpress, but Assetmax has duplicate entries"
                )

        _append_amount_issues(reasons, None, am_rec)

        best_score = 0
        best_method = "Unmatched"
        best_sx: ParsedRecord | None = None
        if nk and not is_duplicate:
            for i in unmatched_sx:
                cand = sx_records[i]
                if not cand.vendor_name:
                    continue
                score, method, _ = score_vendor_pair(cand, am_rec, audit_store)
                if score > best_score:
                    best_score = score
                    best_method = method
                    best_sx = cand

        if best_sx is not None and best_score >= 80:
            review_state = REVIEW_PENDING_VERIFICATION
            am_id_info = extract_vendor_identity(am_rec.vendor_name)
            if best_method.startswith("Accounting Suffix"):
                reasons.append(
                    f"Possible same vendor – {am_id_info['core_identity']} ({best_score}%): '{best_sx.vendor_name}' — separate ledger"
                )
            else:
                reasons.append(
                    f"Possible SafeXpress match ({best_score}%): '{best_sx.vendor_name}'"
                )
        elif (best_sx is not None and best_score >= 60) or is_duplicate or len(reasons) > 0:
            review_state = REVIEW_MANUAL_VERIFICATION
            if best_sx is not None and best_score >= 60:
                reasons.append(
                    f"Low-confidence SafeXpress candidate ({best_score}%): '{best_sx.vendor_name}'"
                )
        else:
            review_state = REVIEW_UNMATCHED

        am_id_info = extract_vendor_identity(am_rec.vendor_name)
        diff = round(-am_rec.amount, 2) if am_rec.amount is not None else None
        extra_rows_am[j] = ReconciliationRow(
            serial_number=0,
            vendor_number=am_rec.vendor_number or "",
            safexpress_vendor_name="",
            safexpress_amount=None,
            assetmax_vendor_name=am_rec.vendor_name or "",
            assetmax_amount=am_rec.amount,
            difference=diff,
            match_status=STATUS_MISSING_IN_SAFEXPRESS,
            confidence=best_score,
            match_method=best_method,
            review_state=review_state,
            needs_review=review_state != REVIEW_UNMATCHED or len(reasons) > 0,
            review_reasons=reasons,
            normalized_identity=am_id_info["core_identity"],
            ledger_type=classify_ledger_type(am_id_info["accounting_tags"]),
            accounting_tags=am_id_info["accounting_tags"],
            safexpress_row=None,
            assetmax_row=am_rec.row_index,
        )

    ordered_rows: list[ReconciliationRow] = []
    for i in range(len(sx_records)):
        if i in paired_by_sx_idx:
            ordered_rows.append(paired_by_sx_idx[i])
        else:
            ordered_rows.append(extra_rows_sx[i])
    for j in unmatched_am:
        ordered_rows.append(extra_rows_am[j])

    for idx, row in enumerate(ordered_rows, start=1):
        row.serial_number = idx

    _apply_manual_overrides(ordered_rows, audit_store)

    summary = _compute_summary(ordered_rows, safexpress, assetmax)
    assumptions = _build_assumptions(safexpress, assetmax)
    source_meta = {
        "safexpress": {
            "filename": safexpress.filename,
            "sheet_name": safexpress.sheet_name,
            "mapping": safexpress.mapping,
            "record_count": len(sx_records),
            "reported_grand_total": safexpress.reported_grand_total,
            "skipped_summary_rows": safexpress.skipped_summary_rows,
            "validation": safexpress.validation,
        },
        "assetmax": {
            "filename": assetmax.filename,
            "sheet_name": assetmax.sheet_name,
            "mapping": assetmax.mapping,
            "record_count": len(am_records),
            "reported_grand_total": assetmax.reported_grand_total,
            "skipped_summary_rows": assetmax.skipped_summary_rows,
            "validation": assetmax.validation,
        },
    }

    return ReconciliationResult(
        rows=ordered_rows,
        summary=summary,
        assumptions=assumptions,
        source_meta=source_meta,
    )


def _compute_summary(
    rows: list[ReconciliationRow],
    safexpress: ParsedSource,
    assetmax: ParsedSource,
) -> dict[str, Any]:
    sx_records = safexpress.records
    am_records = assetmax.records

    counts = {
        STATUS_MATCHED: 0,
        STATUS_AMOUNT_MISMATCH: 0,
        STATUS_MISSING_IN_SAFEXPRESS: 0,
        STATUS_MISSING_IN_ASSETMAX: 0,
    }
    sx_totals_by_status = {k: 0.0 for k in counts}
    am_totals_by_status = {k: 0.0 for k in counts}

    ai_matched_vendors = 0
    pending_verification_count = 0
    manual_verification_count = 0
    unmatched_vendors_count = 0
    review_count = 0

    for r in rows:
        counts[r.match_status] = counts.get(r.match_status, 0) + 1
        if r.safexpress_amount is not None:
            sx_totals_by_status[r.match_status] += r.safexpress_amount
        if r.assetmax_amount is not None:
            am_totals_by_status[r.match_status] += r.assetmax_amount
        if r.needs_review:
            review_count += 1
        if r.review_state == REVIEW_AUTO_MATCHED:
            ai_matched_vendors += 1
        elif r.review_state == REVIEW_PENDING_VERIFICATION:
            pending_verification_count += 1
        elif r.review_state == REVIEW_MANUAL_VERIFICATION:
            manual_verification_count += 1
        else:
            unmatched_vendors_count += 1

    sx_grand = round(sum(r.safexpress_amount for r in rows if r.safexpress_amount is not None), 2)
    am_grand = round(sum(r.assetmax_amount for r in rows if r.assetmax_amount is not None), 2)
    net_diff = round(sx_grand - am_grand, 2)

    sx_rep = safexpress.reported_grand_total
    am_rep = assetmax.reported_grand_total
    sx_rep_diff = round(sx_grand - sx_rep, 2) if sx_rep is not None else None
    am_rep_diff = round(am_grand - am_rep, 2) if am_rep is not None else None

    alerts: list[dict[str, str]] = []
    if pending_verification_count > 0:
        alerts.append(
            {
                "severity": "warning",
                "title": f"{pending_verification_count} AI-suggested match(es) pending approval",
                "detail": "Review 80–94% confidence matches in the AI Match Review window.",
            }
        )
    if sx_rep_diff is not None and abs(sx_rep_diff) > 0.01:
        alerts.append(
            {
                "severity": "danger",
                "title": "SafeXpress Grand Total discrepancy detected",
                "detail": f"Extracted sum differs from Tally Grand Total by {sx_rep_diff:,.2f}.",
            }
        )
    if am_rep_diff is not None and abs(am_rep_diff) > 0.01:
        alerts.append(
            {
                "severity": "danger",
                "title": "Assetmax Grand Total discrepancy detected",
                "detail": f"Extracted sum differs from Tally Grand Total by {am_rep_diff:,.2f}.",
            }
        )
    if safexpress.validation.get("duplicate_vendors", 0) > 0:
        alerts.append(
            {
                "severity": "warning",
                "title": f"{safexpress.validation['duplicate_vendors']} duplicate vendor name(s) in SafeXpress",
                "detail": "Duplicates are never auto-merged and require manual verification.",
            }
        )
    if assetmax.validation.get("duplicate_vendors", 0) > 0:
        alerts.append(
            {
                "severity": "warning",
                "title": f"{assetmax.validation['duplicate_vendors']} duplicate vendor name(s) in Assetmax",
                "detail": "Duplicates are never auto-merged and require manual verification.",
            }
        )
    missing_bal = safexpress.validation.get("missing_balances", 0) + assetmax.validation.get(
        "missing_balances", 0
    )
    if missing_bal > 0:
        alerts.append(
            {
                "severity": "info",
                "title": f"{missing_bal} record(s) with blank balance cells",
                "detail": "Blank cells are preserved and flagged instead of zeroed.",
            }
        )

    return {
        "total_rows": len(rows),
        "total_safexpress_vendors": len(sx_records),
        "total_assetmax_vendors": len(am_records),
        "safexpress_record_count": len(sx_records),
        "assetmax_record_count": len(am_records),
        "ai_matched_vendors": ai_matched_vendors,
        "pending_verification_count": pending_verification_count,
        "manual_verification_count": manual_verification_count,
        "unmatched_vendors_count": unmatched_vendors_count + manual_verification_count,
        "safexpress_total_amount": sx_grand,
        "assetmax_total_amount": am_grand,
        "net_difference": net_diff,
        "needs_review_count": review_count,
        "exception_alerts": alerts,
        "validation": {
            "safexpress_reported_grand_total": sx_rep,
            "safexpress_grand_total_diff": sx_rep_diff,
            "assetmax_reported_grand_total": am_rep,
            "assetmax_grand_total_diff": am_rep_diff,
        },
        "by_status": {
            status: {
                "count": counts[status],
                "safexpress_total": round(sx_totals_by_status[status], 2),
                "assetmax_total": round(am_totals_by_status[status], 2),
            }
            for status in counts
        },
    }


def _build_assumptions(safexpress: ParsedSource, assetmax: ParsedSource) -> list[str]:
    sx_map = safexpress.mapping
    am_map = assetmax.mapping

    assumptions = [
        (
            f"SafeXpress columns interpreted from '{safexpress.filename}'"
            + (f" (sheet '{safexpress.sheet_name}')" if safexpress.sheet_name else "")
            + f": VENDOR NUMBER -> '{sx_map.get('vendor_number') or 'Not mapped'}', "
            f"VENDOR_NAME -> '{sx_map.get('vendor_name')}', "
            f"BALANCE AMOUNT -> '{sx_map.get('total_amount')}'."
        ),
        (
            f"Assetmax columns interpreted from '{assetmax.filename}'"
            + (f" (sheet '{assetmax.sheet_name}')" if assetmax.sheet_name else "")
            + f": VENDOR NUMBER -> '{am_map.get('vendor_number') or 'Not available'}', "
            f"VENDOR_NAME -> '{am_map.get('vendor_name')}', "
            f"Closing Balance -> '{am_map.get('total_amount')}'."
        ),
        (
            "AI Matching Thresholds: 95–100% auto-matched when unique and unambiguous; "
            "80–94% flagged as Pending Verification for user approval; <80% kept unmatched "
            "for manual verification."
        ),
        (
            "Configured company headings ('SafeXpress' and 'Assetmax') are always applied to the "
            "consolidated report, ignoring any printed company heading inside the Tally file."
        ),
        (
            "Closing Balance priority: Opening Balance, Debit, and Credit columns are excluded "
            "from auto-detection. Original vendor names and financial figures are preserved."
        ),
    ]

    if safexpress.skipped_summary_rows:
        assumptions.append(
            "Excluded non-vendor/summary row(s) in SafeXpress: "
            + "; ".join(safexpress.skipped_summary_rows)
        )
    if assetmax.skipped_summary_rows:
        assumptions.append(
            "Excluded non-vendor/summary row(s) in Assetmax: "
            + "; ".join(assetmax.skipped_summary_rows)
        )

    return assumptions
