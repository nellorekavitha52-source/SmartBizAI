"""PDF invoices and reports (ReportLab)."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .utils import format_amount, invoice_number, nice_date, pct

FONTS = Path(__file__).parent / "static" / "fonts"
pdfmetrics.registerFont(TTFont("Body", str(FONTS / "DejaVuSans.ttf")))      # has ₹ € £ ¥
pdfmetrics.registerFont(TTFont("Bold", str(FONTS / "DejaVuSans-Bold.ttf")))

BRAND, INK = colors.HexColor("#4f46e5"), colors.HexColor("#111827")
MUTED, LINE = colors.HexColor("#6b7280"), colors.HexColor("#e5e7eb")
BASE = ParagraphStyle("base", fontName="Body", fontSize=9, leading=13, textColor=INK)
SMALL = ParagraphStyle("small", parent=BASE, textColor=MUTED)
TITLE = ParagraphStyle("title", parent=BASE, fontName="Bold", fontSize=18, leading=23)
RIGHT = ParagraphStyle("right", parent=BASE, alignment=2)
HEAD = ParagraphStyle("head", parent=BASE, fontName="Bold", fontSize=11, spaceBefore=12, spaceAfter=6)


def P(value, style=BASE):
    """Paragraph from untrusted text (escaped; newlines preserved)."""
    return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)


def _table(rows, widths, right_from=1):
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Body"), ("FONTNAME", (0, 0), (-1, 0), "Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 0), (-1, 0), BRAND), ("ALIGN", (right_from, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def _build(story, title):
    buffer = BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title=title, leftMargin=16 * mm, rightMargin=16 * mm,
                      topMargin=16 * mm, bottomMargin=16 * mm).build(story)
    return buffer.getvalue()


def _business(biz):
    lines = [biz["address"], " | ".join(x for x in (biz["phone"], biz["email"]) if x),
             f"Tax ID: {biz['tax_id']}" if biz["tax_id"] else ""]
    return [P(biz["business_name"], TITLE), P("\n".join(x for x in lines if x), SMALL)]


def invoice_pdf(inv, items, biz):
    m = lambda c: format_amount(c, biz["currency"])
    number = invoice_number(inv["seq"])
    void = " — VOID" if inv["status"] == "void" else ""
    header = Table([[_business(biz), [P(f"INVOICE{void}", ParagraphStyle("t", parent=TITLE, alignment=2, textColor=BRAND)),
                                      P(f"{number}\n{nice_date(inv['created_at'])}\nPaid by {inv['payment_method']}", RIGHT)]]],
                   colWidths=[105 * mm, 73 * mm])
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    rows = [["Item", "Qty", "Unit price", "Amount"]]
    rows += [[P(i["product_name"]), i["quantity"], m(i["unit_price_cents"]), m(i["line_total_cents"])] for i in items]
    totals = Table([["Subtotal", m(inv["subtotal_cents"])], [f"Tax ({pct(inv['tax_bp'])})", m(inv["tax_cents"])],
                    ["Total", m(inv["total_cents"])]], colWidths=[40 * mm, 45 * mm], hAlign="RIGHT")
    totals.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Body"), ("FONTNAME", (0, 2), (-1, 2), "Bold"),
                                ("FONTSIZE", (0, 2), (-1, 2), 12), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                                ("LINEABOVE", (0, 2), (-1, 2), 1, INK), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story = [header, Spacer(1, 10 * mm), P("BILL TO", SMALL),
             P(f"{inv['customer_name']}\n{inv['customer_phone']}"), Spacer(1, 6 * mm),
             _table(rows, [88 * mm, 18 * mm, 34 * mm, 38 * mm]), Spacer(1, 5 * mm), totals,
             Spacer(1, 10 * mm), P(biz["invoice_note"], SMALL)]
    return _build(story, number)


def report_pdf(r, biz):
    m = lambda c: format_amount(c, biz["currency"])
    s = r["summary"]
    story = _business(biz) + [P(r["title"], HEAD), P(r["label"], SMALL), Spacer(1, 4 * mm),
                              _table([["Sales", "Units sold", "Net sales", "Tax", "Revenue", "Average bill"],
                                      [s["sales"], s["units"], m(s["net"]), m(s["tax"]), m(s["revenue"]), m(s["average"])]],
                                     [22 * mm, 24 * mm, 34 * mm, 30 * mm, 36 * mm, 32 * mm], 0)]
    if len(r["series"]) > 1:
        story += [P("Revenue breakdown", HEAD),
                  _table([["Period", "Sales", "Tax", "Revenue"]] +
                         [[x["label"], x["sales"], m(x["tax"]), m(x["revenue"])] for x in r["series"]],
                         [70 * mm, 24 * mm, 40 * mm, 44 * mm])]
    if r["top"]:
        story += [P("Best-selling products", HEAD),
                  _table([["Product", "Units", "Sales before tax"]] +
                         [[P(t["name"]), t["units"], m(t["revenue"])] for t in r["top"]],
                         [100 * mm, 28 * mm, 50 * mm])]
    story.append(P("Transactions", HEAD))
    if r["invoices"]:
        story.append(_table([["Invoice", "Date", "Customer", "Payment", "Total"]] +
                            [[invoice_number(i["seq"]), nice_date(i["created_at"]), P(i["customer_name"]),
                              i["payment_method"], m(i["total_cents"])] for i in r["invoices"]],
                            [24 * mm, 40 * mm, 56 * mm, 26 * mm, 32 * mm], 4))
    else:
        story.append(P("No sales in this period.", SMALL))
    return _build(story, r["title"])
