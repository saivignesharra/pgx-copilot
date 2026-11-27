"""Clinician PDF built straight from the engine output (no LLM text needed)."""
from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from agent.report import LABELS

COLOURS = {
    "CHANGE_DRUG": "#C62828",
    "ADJUST_DOSE": "#EF6C00",
    "USE_DOSING_ALGORITHM": "#EF6C00",
    "INDETERMINATE": "#6D6D6D",
    "NO_RECOMMENDATION": "#6D6D6D",
    "STANDARD": "#2E7D32",
}

styles = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9, leading=12)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=7.5, leading=10, textColor=colors.HexColor("#555555"))
H1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=16, spaceAfter=2)
H2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=11.5, spaceBefore=10, spaceAfter=4)


def p(text, style=BODY):
    return Paragraph(escape(str(text)), style)


def _table(rows, widths, header=True):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DDDDDD")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        *([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F2F2F2"))] if header else []),
    ]))
    return t


def build_pdf(report):
    """report: output of agent.report.write_report. Returns PDF bytes."""
    a, sources = report["analysis"], report["sources"]
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title="Pharmacogenomic report", author="PGx Copilot")
    width = A4[0] - 32 * mm
    story = [
        p("Pharmacogenomic medication review", H1),
        p(f'Patient {a["patient_id"] or "—"}  ·  {date.today():%d %b %Y}  ·  '
          f'CPIC data {a["data_version"]}', SMALL),
        Spacer(1, 4),
        p(a["disclaimer"], SMALL),
    ]

    story.append(p("Medications", H2))
    rows = [[Paragraph(f"<b>{h}</b>", BODY)
             for h in ("Drug", "Action", "CPIC recommendation", "Strength", "Ref")]]
    for f in a["findings"]:
        colour = COLOURS[f["action"]]
        rows.append([
            Paragraph(f'<b>{escape(f["drug"].title())}</b>', BODY),
            Paragraph(f'<font color="{colour}"><b>{LABELS[f["action"]]}</b></font>', BODY),
            p(f["recommendation"]),
            p(f["strength"] or "—"),
            p(f'[{f["source_n"]}]'),
        ])
    for drug in a["no_guideline"]:
        rows.append([p(drug.title()), p("No PGx guideline", SMALL), p(""), p(""), p("")])
    story.append(_table(rows, [28 * mm, 30 * mm, width - 92 * mm, 20 * mm, 14 * mm]))

    if a["alerts"]:
        story.append(p("Gaps and alerts", H2))
        for al in a["alerts"]:
            extra = al.get("missing") or al.get("options") or al.get("diplotype") or ""
            extra = ", ".join(extra) if isinstance(extra, list) else extra
            story.append(p(f'• {al["type"].replace("_", " ").capitalize()}: '
                           f'{al.get("drug") or al.get("gene")} — {extra}'))

    story.append(p("Genotype results", H2))
    story.append(_table([[p(line)] for line in a["phenotypes"].values()], [width], header=False))

    story.append(p("Sources", H2))
    for s in sources:
        ref = f' PMID {s["pmid"]}.' if s["pmid"] else ""
        story.append(p(f'[{s["n"]}] {s["name"]}.{ref} {s["url"] or ""}', SMALL))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(16 * mm, 8 * mm, "Recommendations quoted verbatim from CPIC via ClinPGx "
                                           "(CC BY-SA 4.0). For clinician review only.")
        canvas.drawRightString(A4[0] - 16 * mm, 8 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
