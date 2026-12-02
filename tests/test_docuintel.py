import io
import json
from types import SimpleNamespace
from docx import Document
from fastapi.testclient import TestClient

from api import app, get_gemini_client
from doc_utils import (
    build_combined_context,
    compute_side_by_side_diff,
    create_pdf_report,
    extract_document_data,
)
from gemini_service import call_gemini, parse_scorecard_json, scorecard_to_markdown


class _MockModels:
    def __init__(self, fail_first: bool = False, response_text: str = "Mocked grounded answer [Page 1]."):
        self.calls: list[str] = []
        self.fail_first = fail_first
        self.response_text = response_text

    def generate_content(self, model: str, contents: str, config=None):
        self.calls.append(model)
        if self.fail_first and len(self.calls) == 1:
            raise RuntimeError("Simulated primary model timeout")
        return SimpleNamespace(text=self.response_text)


class _MockClient:
    def __init__(self, fail_first: bool = False, response_text: str = "Mocked grounded answer [Page 1]."):
        self.models = _MockModels(fail_first=fail_first, response_text=response_text)


def _make_docx_bytes(paragraphs: list[str], table_rows: list[tuple[str, str]] | None = None) -> bytes:
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    if table_rows:
        tbl = doc.add_table(rows=len(table_rows), cols=2)
        for idx, (c1, c2) in enumerate(table_rows):
            tbl.cell(idx, 0).text = c1
            tbl.cell(idx, 1).text = c2
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_extract_txt_and_docx_and_diff():
    txt_bytes = b"Master Agreement\nPayment: Net 30 days.\nLiability Cap: $100,000 USD."
    docx_bytes = _make_docx_bytes(
        paragraphs=["Master Agreement", "Payment: Net 45 days.", "Governing Law: Delaware"],
        table_rows=[("SLA", "99.95%")],
    )

    d_txt = extract_document_data("msa_v1.txt", txt_bytes, "text/plain")
    d_docx = extract_document_data("msa_v2.docx", docx_bytes)

    assert d_txt["page_count"] == 1
    assert d_docx["page_count"] == 1
    assert "99.95%" in d_docx["text"]

    combined = build_combined_context([d_txt, d_docx])
    assert "DOCUMENT: msa_v1.txt" in combined
    assert "DOCUMENT: msa_v2.docx" in combined

    diff = compute_side_by_side_diff(d_txt, d_docx)
    assert 0.0 <= diff["similarity_pct"] < 100.0
    assert diff["added_count"] + diff["modified_count"] + diff["removed_count"] > 0


def test_pdf_export_and_offset_pdf_extraction():
    pdf_bytes = create_pdf_report(
        doc_names=["sample_agreement.txt"],
        report_sections=[
            {
                "title": "Executive Briefing",
                "content": "## Summary\n- Retainer is $18,500 USD [Page 1].\n\n| Term | Value |\n| :--- | :--- |\n| Notice | 45 days |",
            }
        ],
        total_pages=1,
        model_name="gemini-3.5-flash",
    )
    assert pdf_bytes.startswith(b"%PDF-")

    # Verify robustness if a file has leading non-PDF prefix bytes
    prefixed = b"junk " + pdf_bytes
    parsed = extract_document_data("audit.pdf", prefixed, "application/pdf")
    assert parsed["page_count"] == 1
    assert "18,500 USD" in parsed["text"]


def test_gemini_service_fallback_and_scorecard_parsing():
    mock_client = _MockClient(fail_first=True, response_text="Fallback succeeded")
    ans = call_gemini(
        client=mock_client,
        selected_model="gemini-3.8-flash",
        prompt_content="Hello",
        system_instruction="Be concise",
    )
    assert ans == "Fallback succeeded"
    assert mock_client.models.calls == ["gemini-3.8-flash", "gemini-3.5-flash"]

    fenced = '```json\n{"overall_risk": "Medium", "risk_score": 45, "summary": "Balanced.", "clauses": [{"category": "SLA", "status": "Low", "citation": "Doc | Page 1", "finding": "99.9% SLA", "recommendation": "Keep"}]}\n```'
    parsed = parse_scorecard_json(fenced)
    assert parsed is not None
    assert parsed["risk_score"] == 45
    md = scorecard_to_markdown(parsed)
    assert "45 / 100" in md
    assert parse_scorecard_json("not json") is None


def test_fastapi_endpoints_without_live_llm():
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    extract_resp = client.post(
        "/api/v1/extract",
        files=[("files", ("a.txt", b"Clause one.\nClause two.", "text/plain"))],
    )
    assert extract_resp.status_code == 200
    assert extract_resp.json()["total_words"] == 4

    diff_resp = client.post(
        "/api/v1/diff",
        files=[
            ("files", ("v1.txt", b"Line A\nLine B", "text/plain")),
            ("files", ("v2.txt", b"Line A\nLine C", "text/plain")),
        ],
    )
    assert diff_resp.status_code == 200
    diff_body = diff_resp.json()
    assert diff_body["modified_count"] == 1
    assert diff_body["similarity_pct"] == 50.0

    # Validation check: diff requires 2 files
    bad_diff = client.post("/api/v1/diff", files=[("files", ("only.txt", b"one", "text/plain"))])
    assert bad_diff.status_code == 400

    # PDF export endpoint
    pdf_resp = client.post(
        "/api/v1/export-pdf",
        json={
            "doc_names": ["v1.txt"],
            "report_sections": [{"title": "Audit", "content": "- Clean contract."}],
            "total_pages": 1,
            "model_name": "gemini-3.5-flash",
        },
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")


def test_fastapi_analyze_and_scorecard_with_mock_gemini():
    scorecard_payload = json.dumps(
        {
            "overall_risk": "Low",
            "risk_score": 20,
            "summary": "Standard commercial agreement.",
            "clauses": [
                {
                    "category": "Payment Terms",
                    "status": "Low",
                    "citation": "msa.txt | Page 1",
                    "finding": "Net 30 days.",
                    "recommendation": "Acceptable.",
                }
            ],
        }
    )

    app.dependency_overrides[get_gemini_client] = lambda: _MockClient(response_text=scorecard_payload)
    try:
        client = TestClient(app)

        analyze_resp = client.post(
            "/api/v1/analyze",
            files=[("files", ("msa.txt", b"Payment is Net 30 days.", "text/plain"))],
            data={"preset": "briefing"},
        )
        assert analyze_resp.status_code == 200
        assert analyze_resp.json()["documents"] == ["msa.txt"]

        sc_resp = client.post(
            "/api/v1/scorecard",
            files=[("files", ("msa.txt", b"Payment is Net 30 days.", "text/plain"))],
        )
        assert sc_resp.status_code == 200
        assert sc_resp.json()["scorecard"]["overall_risk"] == "Low"
    finally:
        app.dependency_overrides.clear()
