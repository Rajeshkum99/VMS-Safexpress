"""Executive A4 Landscape PDF report generator for VMS Fixed Deposit Management System."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def _fmt_inr(val: Any) -> str:
    """Format number in Indian grouping (12,34,567.00)."""
    try:
        n = float(val or 0.0)
    except Exception:
        return "0.00"
    neg = n < 0
    s = f"{abs(n):.2f}"
    whole, dec = s.split(".")
    if len(whole) > 3:
        last3 = whole[-3:]
        rest = whole[:-3]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        whole = ",".join(parts) + "," + last3
    return f"{'-' if neg else ''}{whole}.{dec}"


class _NumberedCanvas(canvas.Canvas):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int) -> None:
        w, _ = landscape(A4)
        self.saveState()
        self.setStrokeColor(colors.HexColor("#cbd5e1"))
        self.setLineWidth(0.5)
        self.line(12 * mm, 11 * mm, w - 12 * mm, 11 * mm)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(colors.HexColor("#64748b"))
        self.drawString(12 * mm, 7 * mm, "VMS  |  Multi-Company Fixed Deposit Portfolio Report  |  Confidential")
        self.drawRightString(w - 12 * mm, 7 * mm, f"Page {self._pageNumber} of {page_count}")
        self.restoreState()


def export_fixed_deposits_pdf(
    fd_data: dict[str, Any],
    company_filter: str = "all",
    fy_filter: str = "all",
) -> bytes:
    """Generate a presentation-ready A4 Landscape PDF report of Fixed Deposits."""
    all_fds = fd_data.get("fds") or []
    fds = [
        x for x in all_fds
        if (not company_filter or company_filter == "all" or (x.get("company_name") or "") == company_filter)
        and (not fy_filter or fy_filter == "all" or (x.get("financial_year") or "") == fy_filter)
    ]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=15 * mm,
        title="Fixed Deposit Portfolio Report",
    )

    page_w = landscape(A4)[0] - 24 * mm
    today_str = datetime.now().strftime("%d %b %Y, %I:%M %p")
    scope_fy = "All Financial Years" if not fy_filter or fy_filter == "all" else f"FY {fy_filter}"
    scope_co = "All Companies" if not company_filter or company_filter == "all" else company_filter

    s_title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=14, textColor=colors.white, alignment=TA_LEFT, leading=17)
    s_sub = ParagraphStyle("s", fontName="Helvetica", fontSize=8.5, textColor=colors.HexColor("#e0f2fe"), alignment=TA_LEFT, leading=11)
    s_sec = ParagraphStyle("sec", fontName="Helvetica-Bold", fontSize=10.5, textColor=colors.HexColor("#0f172a"), spaceBefore=8, spaceAfter=4)
    s_cell = ParagraphStyle("c", fontName="Helvetica", fontSize=7.2, textColor=colors.HexColor("#0f172a"), leading=9)
    s_cell_b = ParagraphStyle("cb", fontName="Helvetica-Bold", fontSize=7.2, textColor=colors.HexColor("#0f172a"), leading=9)
    s_hdr = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=7.5, textColor=colors.white, alignment=TA_CENTER, leading=9.5)
    s_hdr_l = ParagraphStyle("hl", fontName="Helvetica-Bold", fontSize=7.5, textColor=colors.white, alignment=TA_LEFT, leading=9.5)
    s_hdr_r = ParagraphStyle("hr", fontName="Helvetica-Bold", fontSize=7.5, textColor=colors.white, alignment=TA_RIGHT, leading=9.5)
    s_r = ParagraphStyle("r", fontName="Helvetica", fontSize=7.2, textColor=colors.HexColor("#0f172a"), alignment=TA_RIGHT, leading=9)
    s_rb = ParagraphStyle("rb", fontName="Helvetica-Bold", fontSize=7.2, textColor=colors.HexColor("#0f172a"), alignment=TA_RIGHT, leading=9)
    s_c = ParagraphStyle("cc", fontName="Helvetica", fontSize=7.2, textColor=colors.HexColor("#0f172a"), alignment=TA_CENTER, leading=9)
    s_cb = ParagraphStyle("ccb", fontName="Helvetica-Bold", fontSize=7.2, textColor=colors.HexColor("#0f172a"), alignment=TA_CENTER, leading=9)

    story: list[Any] = []

    # Executive Header Banner
    banner = Table(
        [[Paragraph(f"FIXED DEPOSIT PORTFOLIO REPORT", s_title)],
         [Paragraph(f"Scope: <b>{scope_co}</b>  |  <b>{scope_fy}</b>  |  Generated: {today_str}", s_sub)]],
        colWidths=[page_w],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#0f172a")),
        ("TOPPADDING", (0, 0), (-1, 0), 10),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
        ("TOPPADDING", (0, 1), (-1, 1), 1),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 9),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
    ]))
    story.append(banner)
    story.append(Spacer(1, 5 * mm))

    # Totals for KPI strip
    tot_p = sum(float(x.get("principal_amount") or 0.0) for x in fds)
    tot_i = sum(float(x.get("interest_earned") or 0.0) for x in fds)
    tot_t = sum(float(x.get("tds_deducted") or 0.0) for x in fds)
    tot_m = sum(float(x.get("maturity_amount") or 0.0) for x in fds)
    avg_y = (tot_i / tot_p * 100.0) if tot_p > 0 else 0.0

    def _kpi_cell(lbl: str, val: str, sub: str, color_hex: str) -> Table:
        t = Table(
            [
                [Paragraph(f"<font color='#64748b' size='6.8'><b>{lbl}</b></font>", s_cell)],
                [Paragraph(f"<font color='#0f172a' size='11.5'><b>{val}</b></font>", s_cell)],
                [Paragraph(f"<font color='#475569' size='6.5'>{sub}</font>", s_cell)],
            ],
            colWidths=[(page_w - 9 * mm) / 4.0],
        )
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
            ("LINEABOVE", (0, 0), (-1, 0), 2.5, colors.HexColor(color_hex)),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, 0), 6),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 6),
        ]))
        return t

    kpi_row = Table(
        [[
            _kpi_cell("TOTAL PRINCIPAL", f"Rs. {_fmt_inr(tot_p)}", f"{len(fds)} Fixed Deposit(s)", "#1d4ed8"),
            _kpi_cell("TOTAL INTEREST", f"Rs. {_fmt_inr(tot_i)}", f"Weighted Yield: {avg_y:.2f}%", "#059669"),
            _kpi_cell("TDS DEDUCTED", f"Rs. {_fmt_inr(tot_t)}", f"Net Int: Rs. {_fmt_inr(tot_i - tot_t)}", "#d97706"),
            _kpi_cell("MATURITY / CLOSING BAL", f"Rs. {_fmt_inr(tot_m)}", scope_fy, "#0f172a"),
        ]],
        colWidths=[(page_w - 9 * mm) / 4.0 + 2.25 * mm] * 4,
    )
    kpi_row.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(kpi_row)
    story.append(Spacer(1, 5 * mm))

    def _build_group_table(title: str, key_name: str, hdr_color: str) -> None:
        story.append(Paragraph(title, s_sec))
        grp: dict[str, dict[str, float]] = {}
        for x in fds:
            k = (x.get(key_name) or "Unspecified").strip()
            b = grp.setdefault(k, {"cnt": 0, "p": 0.0, "i": 0.0, "t": 0.0, "m": 0.0})
            b["cnt"] += 1
            b["p"] += float(x.get("principal_amount") or 0.0)
            b["i"] += float(x.get("interest_earned") or 0.0)
            b["t"] += float(x.get("tds_deducted") or 0.0)
            b["m"] += float(x.get("maturity_amount") or 0.0)

        data: list[list[Any]] = [[
            Paragraph("#", s_hdr),
            Paragraph(key_name.replace("_", " ").title(), s_hdr_l),
            Paragraph("FDs", s_hdr),
            Paragraph("Principal (Rs.)", s_hdr_r),
            Paragraph("Yield %", s_hdr),
            Paragraph("Interest (Rs.)", s_hdr_r),
            Paragraph("TDS (Rs.)", s_hdr_r),
            Paragraph("Maturity / Bal (Rs.)", s_hdr_r),
        ]]
        for idx, (k, b) in enumerate(sorted(grp.items(), key=lambda kv: -kv[1]["p"]), start=1):
            y = (b["i"] / b["p"] * 100.0) if b["p"] > 0 else 0.0
            data.append([
                Paragraph(str(idx), s_c),
                Paragraph(k, s_cell_b),
                Paragraph(str(int(b["cnt"])), s_c),
                Paragraph(_fmt_inr(b["p"]), s_r),
                Paragraph(f"{y:.2f}%", s_c),
                Paragraph(_fmt_inr(b["i"]), s_r),
                Paragraph(_fmt_inr(b["t"]), s_r),
                Paragraph(_fmt_inr(b["m"]), s_rb),
            ])
        data.append([
            Paragraph("", s_cb),
            Paragraph("GRAND TOTAL", s_cell_b),
            Paragraph(str(len(fds)), s_cb),
            Paragraph(_fmt_inr(tot_p), s_rb),
            Paragraph(f"{avg_y:.2f}%", s_cb),
            Paragraph(_fmt_inr(tot_i), s_rb),
            Paragraph(_fmt_inr(tot_t), s_rb),
            Paragraph(_fmt_inr(tot_m), s_rb),
        ])
        col_w = [10 * mm, page_w - 146 * mm, 14 * mm, 28 * mm, 16 * mm, 24 * mm, 22 * mm, 32 * mm]
        tbl = Table(data, colWidths=col_w, repeatRows=1)
        st = TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(hdr_color)),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#dcfce7")),
            ("LINEABOVE", (0, -1), (-1, -1), 1.0, colors.HexColor("#0f766e")),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ])
        for ri in range(1, len(data) - 1):
            if ri % 2 == 0:
                st.add("BACKGROUND", (0, ri), (-1, ri), colors.HexColor("#f8fafc"))
        tbl.setStyle(st)
        story.append(tbl)
        story.append(Spacer(1, 4 * mm))

    _build_group_table("1. Bank-wise Fixed Deposit Summary", "bank_name", "#0f766e")
    _build_group_table("2. Company-wise Fixed Deposit Summary", "company_name", "#1e3a8a")

    # Section 3: Detailed FD Register on fresh page
    story.append(PageBreak())
    story.append(Paragraph(f"3. Detailed Fixed Deposit Register — {scope_co} ({scope_fy})", s_sec))

    det: list[list[Any]] = [[
        Paragraph("#", s_hdr),
        Paragraph("Company &amp; Bank", s_hdr_l),
        Paragraph("FD No.", s_hdr_l),
        Paragraph("FY", s_hdr),
        Paragraph("Principal (Rs.)", s_hdr_r),
        Paragraph("Rate %", s_hdr),
        Paragraph("Interest (Rs.)", s_hdr_r),
        Paragraph("TDS (Rs.)", s_hdr_r),
        Paragraph("Maturity / Bal (Rs.)", s_hdr_r),
        Paragraph("Status", s_hdr),
    ]]
    for idx, x in enumerate(fds, start=1):
        comp = x.get("company_name") or "—"
        bank = x.get("bank_name") or "—"
        cid = f" • CID {x['cid']}" if x.get("cid") else ""
        rate_s = f"{float(x.get('interest_rate') or 0):.2f}%"
        eff = float(x.get("effective_yield_pct") or 0)
        if eff and abs(eff - float(x.get("interest_rate") or 0)) > 0.01:
            rate_s += f"<br/><font color='#64748b' size='6'>Eff {eff:.2f}%</font>"
        st_lbl = str(x.get("computed_status") or "Active")
        det.append([
            Paragraph(str(idx), s_c),
            Paragraph(f"<b>{comp}</b><br/><font color='#475569' size='6.2'>{bank}{cid}</font>", s_cell),
            Paragraph(str(x.get("fd_number") or "—"), s_cell),
            Paragraph(str(x.get("financial_year") or "—"), s_c),
            Paragraph(_fmt_inr(x.get("principal_amount")), s_r),
            Paragraph(rate_s, s_c),
            Paragraph(_fmt_inr(x.get("interest_earned")), s_r),
            Paragraph(_fmt_inr(x.get("tds_deducted")), s_r),
            Paragraph(_fmt_inr(x.get("maturity_amount")), s_rb),
            Paragraph(st_lbl, s_c),
        ])
    det.append([
        Paragraph("", s_cb),
        Paragraph(f"GRAND TOTAL ({len(fds)} FDs)", s_cell_b),
        Paragraph("", s_cell),
        Paragraph("", s_c),
        Paragraph(_fmt_inr(tot_p), s_rb),
        Paragraph(f"{avg_y:.2f}%", s_cb),
        Paragraph(_fmt_inr(tot_i), s_rb),
        Paragraph(_fmt_inr(tot_t), s_rb),
        Paragraph(_fmt_inr(tot_m), s_rb),
        Paragraph("", s_c),
    ])

    det_w = [9 * mm, page_w - 175 * mm, 29 * mm, 15 * mm, 24 * mm, 16 * mm, 22 * mm, 19 * mm, 25 * mm, 16 * mm]
    dtbl = Table(det, colWidths=det_w, repeatRows=1)
    dst = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#dcfce7")),
        ("LINEABOVE", (0, -1), (-1, -1), 1.0, colors.HexColor("#0f766e")),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ])
    for ri in range(1, len(det) - 1):
        if ri % 2 == 0:
            dst.add("BACKGROUND", (0, ri), (-1, ri), colors.HexColor("#f8fafc"))
    dtbl.setStyle(dst)
    story.append(dtbl)

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
