"""
PDF export via reportlab. Renders the already-generated markdown narrative
plus a compact numeric summary table. No new numbers are computed here —
this is presentation only.
"""
import os
import re

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib.colors import HexColor
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import ValuationReport

OUTPUT_DIR = os.environ.get("DELOITTE_PDF_DIR", "/tmp/deloitte_reports")


def generate_pdf(report: ValuationReport) -> str:
    """Write a PDF for this report and return the file path. Never raises;
    returns an empty string on failure so callers can degrade gracefully."""
    try:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        path = os.path.join(OUTPUT_DIR, f"{report.session_id}.pdf")

        styles = getSampleStyleSheet()
        doc = SimpleDocTemplate(path, pagesize=A4, topMargin=2 * cm, bottomMargin=2 * cm)
        flow = [
            Paragraph(f"Deloitte Valuation Report — {report.company_name}", styles["Title"]),
            Spacer(1, 0.5 * cm),
        ]

        v = report.valuation
        table_data = [
            ["Metric", "Value"],
            ["Equity Value (Low)", f"₹{v.equity_value_low_cr} Cr"],
            ["Equity Value (Mid)", f"₹{v.equity_value_mid_cr} Cr"],
            ["Equity Value (High)", f"₹{v.equity_value_high_cr} Cr"],
            ["Primary Method", v.primary_method],
            ["Private Discount Applied", f"{int(v.private_discount_applied * 100)}%"],
            ["Peers Used", str(v.peer_count_used)],
        ]
        table = Table(table_data, colWidths=[8 * cm, 8 * cm])
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), HexColor("#1f2937")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#ffffff")),
                    ("GRID", (0, 0), (-1, -1), 0.5, HexColor("#999999")),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                ]
            )
        )
        flow.append(table)
        flow.append(Spacer(1, 0.8 * cm))

        for line in report.narrative.splitlines():
            text = line.strip()
            if not text:
                flow.append(Spacer(1, 0.2 * cm))
                continue
            style = styles["Heading2"] if text.startswith("## ") else styles["Normal"]
            clean = re.sub(r"^#+\s*", "", text)
            clean = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", clean)
            flow.append(Paragraph(clean, style))

        doc.build(flow)
        return path
    except Exception:
        return ""
