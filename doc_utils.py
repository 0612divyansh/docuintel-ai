from datetime import datetime
import difflib
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from pypdf import PdfReader


def _extract_docx_blocks(raw_bytes: bytes) -> list[str]:
    """Extract paragraphs and table rows from a DOCX file using python-docx with stdlib XML fallback."""
    blocks: list[str] = []
    try:
        from docx import Document

        doc = Document(io.BytesIO(raw_bytes))
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                blocks.append(text)
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                if any(cells):
                    blocks.append(" | ".join(cells))
        return blocks
    except ImportError:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        for p in root.findall(".//w:p", ns):
            texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
            line = "".join(texts).strip()
            if line:
                blocks.append(line)
        return blocks


def extract_document_data(name: str, raw_bytes: bytes, mime_type: str | None = None) -> dict:
    """Extract page/section-indexed text and summary statistics from a PDF, DOCX, or TXT file."""
    lower_name = name.lower()
    is_pdf = (mime_type == "application/pdf") or lower_name.endswith(".pdf")
    is_docx = (
        mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        or lower_name.endswith(".docx")
    )
    pages = []
    full_text_parts = []

    if is_pdf:
        pdf_offset = raw_bytes.find(b"%PDF-")
        cleaned_bytes = raw_bytes[pdf_offset:] if 0 < pdf_offset < 1024 else raw_bytes
        reader = PdfReader(io.BytesIO(cleaned_bytes), strict=False)
        for idx, page in enumerate(reader.pages):
            page_text = (page.extract_text() or "").strip()
            pages.append({"page": idx + 1, "text": page_text})
            full_text_parts.append(f"--- [Document: {name} | Page {idx + 1}] ---\n{page_text}")
    elif is_docx:
        blocks = _extract_docx_blocks(raw_bytes)
        chunk_size = 35
        chunks = [blocks[i : i + chunk_size] for i in range(0, len(blocks), chunk_size)] or [[""]]
        for idx, chunk in enumerate(chunks):
            sec_text = "\n".join(chunk).strip()
            pages.append({"page": idx + 1, "text": sec_text})
            full_text_parts.append(f"--- [Document: {name} | Page {idx + 1}] ---\n{sec_text}")
    else:
        text = raw_bytes.decode("utf-8", errors="replace").strip()
        pages.append({"page": 1, "text": text})
        full_text_parts.append(f"--- [Document: {name} | Page 1] ---\n{text}")

    combined_text = "\n\n".join(full_text_parts)
    raw_plain = "\n".join(p["text"] for p in pages)
    word_count = len(raw_plain.split())
    return {
        "name": name,
        "pages": pages,
        "page_count": len(pages),
        "word_count": word_count,
        "est_tokens": int(word_count * 1.35),
        "text": combined_text,
        "plain_text": raw_plain,
    }


def compute_side_by_side_diff(doc_a: dict, doc_b: dict) -> dict:
    """Compute deterministic line/clause-level side-by-side differences between two documents."""
    lines_a = [ln.strip() for ln in (doc_a.get("plain_text") or doc_a["text"]).splitlines() if ln.strip()]
    lines_b = [ln.strip() for ln in (doc_b.get("plain_text") or doc_b["text"]).splitlines() if ln.strip()]

    matcher = difflib.SequenceMatcher(None, lines_a, lines_b)
    similarity_pct = round(matcher.ratio() * 100, 1)

    rows: list[dict] = []
    added_count = 0
    removed_count = 0
    modified_count = 0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                rows.append({"status": "unchanged", "left": lines_a[i1 + offset], "right": lines_b[j1 + offset]})
        elif tag == "replace":
            span = max(i2 - i1, j2 - j1)
            modified_count += span
            for offset in range(span):
                left_val = lines_a[i1 + offset] if i1 + offset < i2 else ""
                right_val = lines_b[j1 + offset] if j1 + offset < j2 else ""
                rows.append({"status": "modified", "left": left_val, "right": right_val})
        elif tag == "delete":
            removed_count += i2 - i1
            for offset in range(i2 - i1):
                rows.append({"status": "removed", "left": lines_a[i1 + offset], "right": ""})
        elif tag == "insert":
            added_count += j2 - j1
            for offset in range(j2 - j1):
                rows.append({"status": "added", "left": "", "right": lines_b[j1 + offset]})

    return {
        "similarity_pct": similarity_pct,
        "added_count": added_count,
        "removed_count": removed_count,
        "modified_count": modified_count,
        "rows": rows,
    }


def build_combined_context(documents: list[dict]) -> str:
    """Combine one or more parsed documents into a clearly delimited prompt context."""
    sections = []
    for doc in documents:
        sections.append(
            f"==================== DOCUMENT: {doc['name']} ({doc['page_count']} pages) ====================\n"
            f"{doc['text']}"
        )
    return "\n\n".join(sections)


def sanitize_pdf_text(text: str) -> str:
    """Normalize Unicode punctuation so core Helvetica PDF fonts render cleanly."""
    replacements = {
        "—": "-",
        "–": "-",
        "“": "\"",
        "”": "\"",
        "‘": "'",
        "’": "'",
        "•": "*",
        "…": "...",
        "⚖️": "",
        "⚠️": "[!]",
        "📑": "",
        "📈": "",
        "🛡️": "",
        "✅": "[OK]",
        "❌": "[X]",
        "🔴": "[HIGH]",
        "🟡": "[MED]",
        "🟢": "[LOW]",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("ascii", "replace").decode("ascii")


def _strip_inline_markdown(line: str) -> str:
    """Strip inline markdown markers while preserving readable text."""
    line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
    line = re.sub(r"__(.+?)__", r"\1", line)
    line = re.sub(r"`(.+?)`", r"\1", line)
    return line


class AuditPDF(FPDF):
    """Formal enterprise PDF template for DocuIntel AI audit reports."""

    def header(self):
        self.set_font("Helvetica", "B", 12)
        self.set_text_color(30, 58, 138)
        self.cell(0, 9, "DOCUINTEL AI -- ENTERPRISE INTELLIGENCE & AUDIT REPORT", border=False, align="C")
        self.ln(8)
        self.set_draw_color(37, 99, 235)
        self.set_line_width(0.5)
        self.line(12, self.get_y(), 198, self.get_y())
        self.ln(4)

    def footer(self):
        self.set_y(-14)
        self.set_draw_color(226, 232, 240)
        self.set_line_width(0.3)
        self.line(12, self.get_y(), 198, self.get_y())
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(120, 130, 145)
        self.cell(0, 8, f"Generated by DocuIntel AI v2.0 | Page {self.page_no()}/{{nb}}", align="C")


def _render_markdown_body(pdf: AuditPDF, content: str) -> None:
    """Render structured markdown lines (headings, bullets, dividers, paragraphs) into FPDF."""
    content_width = 186
    bullet_indent = 16
    bullet_width = 182

    for raw_line in content.splitlines():
        line = sanitize_pdf_text(raw_line).rstrip()
        stripped = line.strip()

        if not stripped:
            pdf.ln(2.5)
            continue

        if stripped in ("---", "***", "___"):
            pdf.ln(1.5)
            pdf.set_draw_color(203, 213, 225)
            pdf.set_line_width(0.25)
            pdf.line(12, pdf.get_y(), 198, pdf.get_y())
            pdf.ln(3)
            continue

        heading_match = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            title = _strip_inline_markdown(heading_match.group(2))
            pdf.ln(2)
            pdf.set_x(12)
            pdf.set_font("Helvetica", "B", 11.5 if level <= 2 else 10.2)
            pdf.set_text_color(30, 58, 138)
            pdf.multi_cell(content_width, 5.8, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(1)
            continue

        # Clean markdown table separator rows
        if re.match(r"^\|?[\s:-]+\|[\s|:-]*$", stripped):
            continue

        # Format markdown table rows cleanly
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [_strip_inline_markdown(c.strip()) for c in stripped.strip("|").split("|")]
            pdf.set_x(12)
            pdf.set_font("Helvetica", "", 8.8)
            pdf.set_text_color(31, 41, 55)
            pdf.multi_cell(content_width, 5.0, "  |  ".join(cells), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            continue

        bullet_match = re.match(r"^[-*]\s+(.*)$", stripped)
        if bullet_match:
            item_text = _strip_inline_markdown(bullet_match.group(1))
            pdf.set_x(bullet_indent)
            pdf.set_font("Helvetica", "", 9.5)
            pdf.set_text_color(17, 24, 39)
            pdf.multi_cell(bullet_width, 5.2, f"* {item_text}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            continue

        pdf.set_x(12)
        pdf.set_font("Helvetica", "", 9.5)
        pdf.set_text_color(17, 24, 39)
        pdf.multi_cell(content_width, 5.2, _strip_inline_markdown(stripped), new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def create_pdf_report(
    doc_names: list[str],
    report_sections: list[dict],
    total_pages: int = 0,
    model_name: str = "Gemini",
) -> bytes:
    """Create a formatted multi-section PDF report from one or more audit/Q&A responses."""
    pdf = AuditPDF()
    pdf.set_margins(12, 14, 12)
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    # Metadata summary card
    pdf.set_draw_color(203, 213, 225)
    start_y = pdf.get_y()
    docs_label = ", ".join(doc_names) if doc_names else "Uploaded Document"

    meta_rows = [
        ("Documents:", sanitize_pdf_text(docs_label)),
        ("Total Pages:", str(total_pages)),
        ("AI Engine:", sanitize_pdf_text(model_name)),
        ("Generated:", datetime.now().strftime("%B %d, %Y - %I:%M %p")),
    ]

    pdf.set_xy(14, start_y + 2)
    for label, value in meta_rows:
        pdf.set_x(15)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(51, 65, 85)
        pdf.cell(32, 5.5, label)
        pdf.set_font("Helvetica", "", 9.5)
        pdf.set_text_color(15, 23, 42)
        pdf.multi_cell(148, 5.5, value, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    end_y = pdf.get_y() + 2
    pdf.rect(12, start_y, 186, end_y - start_y, "D")
    pdf.set_y(end_y + 6)

    for idx, section in enumerate(report_sections):
        if idx > 0:
            pdf.ln(3)
            pdf.set_draw_color(203, 213, 225)
            pdf.line(12, pdf.get_y(), 198, pdf.get_y())
            pdf.ln(4)

        heading = section.get("title", f"Analysis {idx + 1}")
        pdf.set_x(12)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(30, 58, 138)
        pdf.multi_cell(186, 6, sanitize_pdf_text(heading), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1.5)

        _render_markdown_body(pdf, section.get("content", ""))

    return bytes(pdf.output())
