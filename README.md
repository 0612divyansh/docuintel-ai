# ⚡ DocuIntel AI v2.0 — Enterprise Document Intelligence & Risk Auditing

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.35%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Google Gemini](https://img.shields.io/badge/Google%20Gemini-1M%2B%20Context-4285F4?logo=google&logoColor=white)](https://ai.google.dev/)

**DocuIntel AI** transforms dense business contracts, vendor agreements, financial reports, and SOPs into an interactive, citation-grounded intelligence hub — featuring multi-document comparison, structured legal/compliance risk scoring, and one-click executive PDF audit reports.

Built by **Divyansh Shandil** ([LinkedIn](https://linkedin.com/in/divyansh-shandil) · [GitHub](https://github.com/0612divyansh/docuintel-ai)).

---

## ✨ What's New in v2.0

- **⚖️ Multi-Document Comparison & Side-by-Side Clause Diff:** Upload two or more contracts/proposals (PDF, DOCX, or TXT) to view deterministic line-by-line diffs (`Similarity %`, `Added`, `Removed`, `Modified`) plus AI-powered legal/commercial impact analysis with `[Document Name | Page X]` citations.
- **📄 Multi-Format Ingestion (PDF, DOCX, TXT):** Page-indexed PDF extraction via `pypdf`, structured Word document & table extraction via `python-docx`, and plain-text ingestion.
- **🛡️ Automated Risk & Clause Scorecard:** Generates structured JSON-backed legal & compliance audits with a composite risk score (`0–100`), color-coded severity badges (`HIGH` / `MEDIUM` / `LOW`), and actionable negotiation redlines.
- **📚 Formatted Executive & Full-Session PDF Reports:** Export either the latest brief, the structured risk scorecard, or the entire Q&A audit transcript as a clean, multi-page corporate PDF via `fpdf2`.
- **📋 1-Click Sample MSA/NDA Demo:** Test the complete pipeline immediately using the built-in `sample_agreement.txt` without needing to upload a file.
- **📊 Live Document Analytics:** Tracks loaded documents, total pages, word count, and estimated context tokens in real time.

---

## 🧠 Core Capabilities

| Capability | Description |
| :--- | :--- |
| **Executive Briefing** | Distills 3-sentence summaries, top 5 takeaways, and recommended leadership actions. |
| **Risk & Compliance Scan** | Flags uncapped liabilities, termination traps, penalties, and ambiguous obligations. |
| **Financial & SLA Extractor** | Extracts retainers, rates, deadlines, notice periods, and SLA targets into Markdown tables. |
| **Zero-Hallucination Q&A** | Grounds every answer in page-indexed document boundaries with automatic model fallback. |

---

## 🏗️ Project Structure

```text
docuintel-ai/
├── app.py                  # Streamlit UI, multi-doc workspace, Gemini orchestration & Risk Scorecard
├── doc_utils.py            # Page-indexed PDF/TXT extraction & formatted FPDF audit report generator
├── sample_agreement.txt    # Built-in sample Master Services & Vendor Agreement for instant demos
├── requirements.txt        # Lean Python dependencies
└── run.sh                  # One-command local launcher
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

### 3. Run Locally
```bash
./run.sh
```
Or manually:
```bash
streamlit run app.py
```
Open `http://localhost:8501` in your browser.
