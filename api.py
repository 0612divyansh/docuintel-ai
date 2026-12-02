import os
from typing import Annotated
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Response, UploadFile
from google import genai
from pydantic import BaseModel, Field

from doc_utils import (
    build_combined_context,
    compute_side_by_side_diff,
    create_pdf_report,
    extract_document_data,
)
from gemini_service import (
    DIFF_SYSTEM_INSTRUCTION,
    PRESET_PROMPTS,
    QA_SYSTEM_INSTRUCTION,
    SCORECARD_SYSTEM_INSTRUCTION,
    call_gemini,
    parse_scorecard_json,
)

load_dotenv()

ALLOWED_EXTENSIONS = (".pdf", ".docx", ".txt")

app = FastAPI(
    title="DocuIntel AI REST API",
    version="2.2.0",
    description=(
        "Enterprise multi-document intelligence API for PDF/DOCX/TXT extraction, "
        "deterministic clause diffing, Gemini citation-grounded Q&A, Risk Scorecards, and PDF audit exports."
    ),
)


class ReportSection(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)


class ExportPdfRequest(BaseModel):
    doc_names: list[str] = Field(min_length=1)
    report_sections: list[ReportSection] = Field(min_length=1)
    total_pages: int = Field(default=1, ge=0)
    model_name: str = Field(default="gemini-3.5-flash")


def get_gemini_client(
    x_gemini_api_key: Annotated[str | None, Header()] = None,
) -> genai.Client:
    """Resolve Gemini API key from header or environment and initialize client."""
    api_key = (x_gemini_api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY is not configured. Pass X-Gemini-Api-Key header or set GEMINI_API_KEY.",
        )
    return genai.Client(api_key=api_key)


async def _parse_uploaded_files(files: list[UploadFile]) -> list[dict]:
    if not files:
        raise HTTPException(status_code=400, detail="At least one file must be uploaded.")

    parsed: list[dict] = []
    for upload in files:
        filename = upload.filename or "document.txt"
        if not filename.lower().endswith(ALLOWED_EXTENSIONS):
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type for '{filename}'. Allowed: {', '.join(ALLOWED_EXTENSIONS)}",
            )
        raw_bytes = await upload.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail=f"Uploaded file '{filename}' is empty.")
        parsed.append(extract_document_data(filename, raw_bytes, upload.content_type))
    return parsed


@app.get("/health")
def health_check() -> dict:
    """Return service health and API version."""
    return {"status": "ok", "service": "docuintel-ai", "version": "2.2.0"}


@app.post("/api/v1/extract")
async def extract_documents(files: list[UploadFile] = File(...)) -> dict:
    """Extract page/section metadata and word/token statistics from PDF, DOCX, or TXT files."""
    docs = await _parse_uploaded_files(files)
    return {
        "document_count": len(docs),
        "total_pages": sum(d["page_count"] for d in docs),
        "total_words": sum(d["word_count"] for d in docs),
        "total_est_tokens": sum(d["est_tokens"] for d in docs),
        "documents": [
            {
                "name": d["name"],
                "page_count": d["page_count"],
                "word_count": d["word_count"],
                "est_tokens": d["est_tokens"],
            }
            for d in docs
        ],
    }


@app.post("/api/v1/diff")
async def diff_documents(
    files: list[UploadFile] = File(...),
    explain: bool = Form(default=False),
    model: str = Form(default="gemini-3.5-flash"),
    x_gemini_api_key: Annotated[str | None, Header()] = None,
) -> dict:
    """Compute deterministic line/clause diff between 2 documents, with optional AI legal explanation."""
    if len(files) != 2:
        raise HTTPException(status_code=400, detail="Exactly 2 files are required for diff comparison.")

    docs = await _parse_uploaded_files(files)
    diff_result = compute_side_by_side_diff(docs[0], docs[1])

    payload = {
        "left_document": docs[0]["name"],
        "right_document": docs[1]["name"],
        **diff_result,
    }

    if explain:
        client = get_gemini_client(x_gemini_api_key=x_gemini_api_key)
        pair_context = build_combined_context(docs)
        diff_prompt = (
            f"Compare '{docs[0]['name']}' vs '{docs[1]['name']}'. Focus strictly on material "
            "legal, financial, SLA, IP, and termination differences with [Document Name | Page X] citations."
        )
        payload["ai_summary"] = call_gemini(
            client=client,
            selected_model=model,
            prompt_content=f"{pair_context}\n\n{diff_prompt}",
            system_instruction=DIFF_SYSTEM_INSTRUCTION,
        )

    return payload


@app.post("/api/v1/analyze")
async def analyze_documents(
    files: list[UploadFile] = File(...),
    question: str | None = Form(default=None),
    preset: str | None = Form(default=None),
    model: str = Form(default="gemini-3.5-flash"),
    client: genai.Client = Depends(get_gemini_client),
) -> dict:
    """Run citation-grounded Q&A or a preset audit across uploaded documents."""
    query = (question or "").strip()
    if not query and preset:
        if preset not in PRESET_PROMPTS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid preset '{preset}'. Choose from: {', '.join(PRESET_PROMPTS)}",
            )
        query = PRESET_PROMPTS[preset]
    if not query:
        raise HTTPException(status_code=400, detail="Provide either 'question' or 'preset'.")

    docs = await _parse_uploaded_files(files)
    combined_context = build_combined_context(docs)
    answer = call_gemini(
        client=client,
        selected_model=model,
        prompt_content=f"{combined_context}\n\nUser Request:\n{query}",
        system_instruction=QA_SYSTEM_INSTRUCTION,
    )
    return {
        "model": model,
        "documents": [d["name"] for d in docs],
        "total_pages": sum(d["page_count"] for d in docs),
        "answer": answer,
    }


@app.post("/api/v1/scorecard")
async def generate_scorecard(
    files: list[UploadFile] = File(...),
    model: str = Form(default="gemini-3.5-flash"),
    client: genai.Client = Depends(get_gemini_client),
) -> dict:
    """Generate a structured JSON Risk & Clause Scorecard across uploaded documents."""
    docs = await _parse_uploaded_files(files)
    combined_context = build_combined_context(docs)
    raw_json = call_gemini(
        client=client,
        selected_model=model,
        prompt_content=f"{combined_context}\n\nProduce the structured risk scorecard JSON.",
        system_instruction=SCORECARD_SYSTEM_INSTRUCTION,
        json_mode=True,
    )
    parsed = parse_scorecard_json(raw_json)
    if not parsed:
        raise HTTPException(status_code=502, detail="Model returned invalid JSON for scorecard.")
    return {
        "model": model,
        "documents": [d["name"] for d in docs],
        "scorecard": parsed,
    }


@app.post("/api/v1/export-pdf")
def export_pdf_report(payload: ExportPdfRequest) -> Response:
    """Render structured analysis sections into a downloadable corporate PDF report."""
    pdf_bytes = create_pdf_report(
        doc_names=payload.doc_names,
        report_sections=[s.model_dump() for s in payload.report_sections],
        total_pages=payload.total_pages,
        model_name=payload.model_name,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="DocuIntel_Audit_Report.pdf"'},
    )
