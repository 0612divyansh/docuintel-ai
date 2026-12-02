# ⚡ DocuIntel AI — Enterprise Document Intelligence, Diffing & REST API

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.35%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Google Gemini](https://img.shields.io/badge/Google%20Gemini-1M%2B%20Context-4285F4?logo=google&logoColor=white)](https://ai.google.dev/)

**DocuIntel AI** transforms dense business contracts, vendor agreements, financial reports, and SOPs into an interactive, citation-grounded intelligence platform — available both as a **Streamlit web workspace** and a **FastAPI REST API**, with automated `pytest` verification and Docker support.

Built by **Divyansh Shandil** ([LinkedIn](https://linkedin.com/in/divyansh-shandil) · [GitHub](https://github.com/0612divyansh/docuintel-ai)).

---

## ✨ Key Features

- **⚖️ Multi-Document Comparison & Side-by-Side Clause Diff:** Upload two or more contracts/proposals (PDF, DOCX, or TXT) to view deterministic line-by-line diffs (`Similarity %`, `Added`, `Removed`, `Modified`) plus AI-powered legal/commercial impact analysis with `[Document Name | Page X]` citations.
- **📄 Multi-Format Ingestion (PDF, DOCX, TXT):** Page-indexed PDF extraction via `pypdf`, structured Word document & table extraction via `python-docx` (with stdlib XML fallback), and plain-text ingestion.
- **🛡️ Automated Risk & Clause Scorecard:** Generates structured JSON-backed legal & compliance audits with a composite risk score (`0–100`), color-coded severity badges (`HIGH` / `MEDIUM` / `LOW`), and actionable negotiation redlines.
- **🚀 Production FastAPI REST API (`api.py`):** Exposes `/health`, `/api/v1/extract`, `/api/v1/diff`, `/api/v1/analyze`, `/api/v1/scorecard`, and `/api/v1/export-pdf` with OpenAPI docs at `/docs`.
- **📚 Formatted Corporate PDF Reports:** Export either the latest brief, the structured risk scorecard, or the entire Q&A audit transcript as a clean, multi-page corporate PDF via `fpdf2`.
- **🧪 Tested & Containerized:** Verified with `pytest` unit/API integration tests and ready for deployment via `Dockerfile`.

---

## 🔌 REST API Endpoints (`api.py`)

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health & version check |
| `POST` | `/api/v1/extract` | Parse PDF/DOCX/TXT files and return page/word/token stats |
| `POST` | `/api/v1/diff` | Deterministic side-by-side clause diff (+ optional AI legal summary) |
| `POST` | `/api/v1/analyze` | Citation-grounded Q&A or preset audit (`briefing`, `risks`, `metrics`, `compare`) |
| `POST` | `/api/v1/scorecard` | Structured JSON Risk & Clause Scorecard (`0–100`) |
| `POST` | `/api/v1/export-pdf` | Render structured analysis sections into a downloadable PDF |

---

## 🏗️ Project Structure

```text
docuintel-ai/
├── app.py                     # Streamlit UI (Q&A, Risk Scorecard, Side-by-Side Clause Diff)
├── api.py                     # FastAPI REST API with Pydantic schemas & dependency-injected Gemini client
├── doc_utils.py               # PDF/DOCX/TXT extraction, deterministic diffing & FPDF audit generator
├── gemini_service.py          # Shared Gemini orchestration, model fallback & JSON scorecard helpers
├── tests/
│   └── test_docuintel.py      # pytest unit & FastAPI integration tests
├── Dockerfile                 # Container image supporting Streamlit UI & FastAPI API
├── .dockerignore              # Clean container build exclusions
├── sample_agreement.txt       # Built-in sample Master Services & Vendor Agreement for instant demos
├── requirements.txt           # Python dependencies
└── run.sh                     # One-command Streamlit launcher
```

---

## 🛠️ Quickstart

### 1. Clone & Install
```bash
git clone https://github.com/0612divyansh/docuintel-ai.git
cd docuintel-ai
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure API Key
Create a `.env` file (or configure `st.secrets` on Streamlit Cloud):
```env
GEMINI_API_KEY=your_gemini_api_key_here
```

### 3. Run Streamlit UI, FastAPI Server, Tests, or Docker

**Streamlit Web App:**
```bash
./run.sh
# Opens at http://localhost:8501
```

**FastAPI REST API:**
```bash
uvicorn api:app --reload --port 8000
# Interactive Swagger docs at http://localhost:8000/docs
```

**Run Test Suite:**
```bash
pytest -v
```

**Run with Docker:**
```bash
docker build -t docuintel-ai .
# Streamlit UI:
docker run -p 8501:8501 --env-file .env docuintel-ai
# FastAPI API:
docker run -p 8000:8000 --env-file .env docuintel-ai uvicorn api:app --host 0.0.0.0 --port 8000
```
