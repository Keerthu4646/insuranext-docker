"""Branded PDF rendering of a structured document (BR-DOC-11).

The PDF is generated on request from the stored sections, so it always matches the document version and
checksum the customer is entitled to see. Technical metadata (ids, checksum) goes in the footer only.
"""

from __future__ import annotations

from datetime import datetime

from fpdf import FPDF

NAVY = (20, 39, 78)
SEAL = (31, 107, 86)
INK = (32, 36, 44)
MUTED = (104, 112, 125)
RULE = (214, 219, 226)
TYPE_LABELS = {
    "QUOTE": "Quotation",
    "POLICY_SCHEDULE": "Policy schedule",
    "NOTICE": "Underwriting notice",
    "RECEIPT": "Payment receipt",
    "PRODUCT_TERMS": "Product terms",
    "CLAIM_DECISION": "Claim decision",
}
_REPLACE = {"–": "-", "—": "-", "×": "x", "₹": "INR ", "’": "'", "‘": "'", "“": '"', "”": '"', "•": "-", "…": "...", " ": " "}


def latin1(text: str) -> str:
    """Core PDF fonts are Latin-1; map common typography and drop anything else."""
    for a, b in _REPLACE.items():
        text = text.replace(a, b)
    return text.encode("latin-1", "replace").decode("latin-1")


class _Doc(FPDF):
    def __init__(self, insurer: str, footer_text: str) -> None:
        super().__init__(format="A4")
        self.insurer = latin1(insurer)
        self.footer_text = latin1(footer_text)
        self.set_margins(18, 18, 18)
        self.set_auto_page_break(True, margin=22)

    def header(self) -> None:
        self.set_fill_color(*NAVY)
        self.rect(0, 0, self.w, 14, "F")
        self.set_xy(18, 4)
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 11)
        self.cell(0, 6, "InsuraNext", new_x="LMARGIN", new_y="NEXT")
        self.set_y(20)

    def footer(self) -> None:
        self.set_y(-15)
        self.set_draw_color(*RULE)
        self.line(18, self.get_y(), self.w - 18, self.get_y())
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(*MUTED)
        self.cell(0, 6, self.footer_text, align="L")
        self.set_x(18)
        self.cell(0, 6, f"Page {self.page_no()} of {{nb}}", align="R")


def _bullet(pdf: FPDF, text: str) -> None:
    pdf.set_x(22)
    pdf.cell(4, 5.4, "-")
    pdf.multi_cell(0, 5.4, latin1(text), align="L", new_x="LMARGIN", new_y="NEXT")


def render_pdf(doc, insurer: str, support: str) -> bytes:
    meta = doc.meta or {}
    issued = doc.created_at.strftime("%d %b %Y") if isinstance(doc.created_at, datetime) else str(doc.created_at)[:10]
    footer = f"{insurer} | {TYPE_LABELS.get(doc.doc_type, doc.doc_type)} v{doc.version} | template {doc.template_version} | checksum {doc.checksum[:16]}"
    pdf = _Doc(insurer, footer)
    pdf.alias_nb_pages()
    pdf.add_page()

    pdf.set_text_color(*SEAL)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, latin1(TYPE_LABELS.get(doc.doc_type, doc.doc_type)).upper(), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*INK)
    pdf.set_font("Helvetica", "B", 17)
    pdf.multi_cell(0, 8, latin1(doc.title), new_x="LMARGIN", new_y="NEXT")

    facts = [("Issued", issued), ("Document version", str(doc.version))]
    if doc.product:
        facts.append(("Product", doc.product.title()))
    if meta.get("policy_id"):
        facts.append(("Policy id", str(meta["policy_id"])[:8]))
    pdf.ln(1)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 5, latin1("   |   ".join(f"{k}: {v}" for k, v in facts)), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_draw_color(*RULE)
    pdf.line(18, pdf.get_y(), pdf.w - 18, pdf.get_y())
    pdf.ln(4)

    for i, section in enumerate(doc.sections, 1):
        if pdf.get_y() > pdf.h - 45:
            pdf.add_page()
        pdf.set_text_color(*NAVY)
        pdf.set_font("Helvetica", "B", 11.5)
        pdf.cell(0, 7, latin1(f"{i}. {section['title']}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(*INK)
        pdf.set_font("Helvetica", "", 10)
        for line in section["content"].split("\n"):
            para = line.strip()
            if not para:
                pdf.ln(2)
            elif para.startswith("- "):
                _bullet(pdf, para[2:])
            else:
                pdf.multi_cell(0, 5.4, latin1(para), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    pdf.ln(2)
    pdf.set_font("Helvetica", "I", 8.5)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 4.5, align="L", text=latin1(f"This is a computer-generated document and needs no signature. {support}"), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
