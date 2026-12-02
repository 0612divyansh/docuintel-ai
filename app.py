import html
import json
import os
from pathlib import Path
import re
import streamlit as st
from dotenv import load_dotenv
from google import genai
from google.genai import types

from doc_utils import (
    build_combined_context,
    compute_side_by_side_diff,
    create_pdf_report,
    extract_document_data,
)

# Load environment variables or Streamlit Cloud secrets
load_dotenv()
default_api_key = os.getenv("GEMINI_API_KEY", "")
if not default_api_key:
    try:
        default_api_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        pass

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_AGREEMENT_PATH = BASE_DIR / "sample_agreement.txt"

MODEL_OPTIONS = [
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-3.8-flash",
    "gemini-3.1-pro-preview",
]

# Page Configuration
st.set_page_config(
    page_title="DocuIntel AI v2.0 | Enterprise Document Intelligence",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom Styling
st.markdown(
    """
<style>
    .main-header {
        font-size: 2.2rem;
        font-weight: 700;
        background: linear-gradient(90deg, #4F46E5, #06B6D4);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.15rem;
    }
    .sub-header {
        color: #94A3B8;
        font-size: 1rem;
        margin-bottom: 1.25rem;
    }
    .clause-card {
        background-color: #0F172A;
        border: 1px solid #334155;
        border-radius: 10px;
        padding: 14px 16px;
        margin-bottom: 10px;
    }
    .risk-pill-high {
        background: #7F1D1D;
        color: #FECACA;
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
    }
    .risk-pill-medium {
        background: #78350F;
        color: #FDE68A;
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
    }
    .risk-pill-low {
        background: #14532D;
        color: #BBF7D0;
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
    }
    .stChatMessage {
        border-radius: 10px;
    }
</style>
""",
    unsafe_allow_html=True,
)


def call_gemini(
    client: genai.Client,
    selected_model: str,
    prompt_content: str,
    system_instruction: str,
    json_mode: bool = False,
) -> str:
    """Invoke Gemini with automatic fallback across stable Flash models."""
    models_to_try = []
    for candidate in (selected_model, "gemini-3.5-flash", "gemini-2.5-flash"):
        if candidate not in models_to_try:
            models_to_try.append(candidate)

    config_kwargs = {
        "system_instruction": system_instruction,
        "temperature": 0.15 if json_mode else 0.2,
    }
    if json_mode:
        config_kwargs["response_mime_type"] = "application/json"

    last_error = None
    for model_id in models_to_try:
        try:
            response = client.models.generate_content(
                model=model_id,
                contents=prompt_content,
                config=types.GenerateContentConfig(**config_kwargs),
            )
            return response.text or ""
        except Exception as err:
            last_error = err
            continue

    raise RuntimeError(f"All model attempts failed. Last error: {last_error}")


def parse_scorecard_json(raw_text: str) -> dict | None:
    """Safely parse JSON from model output, handling optional markdown fences."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    return None


def risk_badge_html(level: str) -> str:
    norm = (level or "Medium").strip().lower()
    if "high" in norm:
        return '<span class="risk-pill-high">HIGH RISK</span>'
    if "low" in norm:
        return '<span class="risk-pill-low">LOW RISK</span>'
    return '<span class="risk-pill-medium">MEDIUM RISK</span>'


def scorecard_to_markdown(scorecard: dict) -> str:
    """Convert structured scorecard JSON to readable markdown for PDF export."""
    lines = [
        "## Automated Risk & Clause Scorecard",
        f"- **Overall Risk Level:** {scorecard.get('overall_risk', 'N/A')}",
        f"- **Risk Score:** {scorecard.get('risk_score', 'N/A')} / 100",
        "",
        "### Executive Verdict",
        scorecard.get("summary", "No summary provided."),
        "",
        "### Clause-by-Clause Findings",
    ]
    for clause in scorecard.get("clauses", []):
        lines.append(
            f"- **{clause.get('category', 'Clause')} [{clause.get('status', 'Info')}]** "
            f"({clause.get('citation', 'N/A')}): {clause.get('finding', '')} "
            f"Recommendation: {clause.get('recommendation', 'None.')}"
        )
    return "\n".join(lines)


# Session State Initialization
if "documents" not in st.session_state:
    st.session_state.documents = []
if "doc_signature" not in st.session_state:
    st.session_state.doc_signature = ()
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "scorecard" not in st.session_state:
    st.session_state.scorecard = None
if "use_sample" not in st.session_state:
    st.session_state.use_sample = False


# Sidebar Configuration
with st.sidebar:
    st.markdown("# ⚡ **DocuIntel AI** `v2.0`")
    st.markdown("*Enterprise Multi-Document Intelligence & Risk Auditing*")
    st.divider()

    api_key = st.text_input(
        "Gemini API Key",
        value=default_api_key,
        type="password",
        help="Loaded automatically from .env / Streamlit secrets, or paste a custom key.",
    )

    selected_model = st.selectbox(
        "AI Model",
        MODEL_OPTIONS,
        index=0,
        help="Flash models handle 1M+ token context windows with low latency.",
    )

    st.divider()
    st.markdown("#### 💼 **Client Demo Workflows**")
    st.markdown(
        """
- 📑 **Contract / NDA Risk Audit**
- ⚖️ **Multi-Document Redline & Diff**
- 📊 **Financial & SLA Extraction**
- 🛡️ **Automated Clause Scorecard**
- 📥 **Executive PDF Audit Export**
"""
    )
    st.divider()
    st.caption(f"DocuIntel AI v2.0 • Engine: {selected_model} • Built by Divyansh Shandil")


# Main Header
st.markdown('<div class="main-header">DocuIntel AI — Enterprise Document Intelligence</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-header">Upload one or multiple contracts, reports, or manuals for citation-backed Q&A, cross-document comparison, risk scoring, and formal PDF audit reports.</div>',
    unsafe_allow_html=True,
)

# Layout
col_left, col_right = st.columns([1, 2], gap="large")

with col_left:
    st.markdown("### 1. Document Workspace")
    uploaded_files = st.file_uploader(
        "Upload PDF, DOCX, or TXT files (multi-file supported)",
        type=["pdf", "docx", "txt"],
        accept_multiple_files=True,
    )

    action_col1, action_col2 = st.columns(2)
    with action_col1:
        if SAMPLE_AGREEMENT_PATH.exists():
            if st.button("📋 Load Sample NDA/MSA", use_container_width=True):
                st.session_state.use_sample = True
                sample_bytes = SAMPLE_AGREEMENT_PATH.read_bytes()
                sample_doc = extract_document_data(
                    name="sample_agreement.txt",
                    raw_bytes=sample_bytes,
                    mime_type="text/plain",
                )
                st.session_state.documents = [sample_doc]
                st.session_state.doc_signature = (("sample_agreement.txt", len(sample_bytes)),)
                st.session_state.chat_history = []
                st.session_state.scorecard = None
                st.rerun()
    with action_col2:
        if st.session_state.documents and st.button("🗑️ Clear Docs", use_container_width=True):
            st.session_state.documents = []
            st.session_state.doc_signature = ()
            st.session_state.chat_history = []
            st.session_state.scorecard = None
            st.session_state.use_sample = False
            st.rerun()

    if uploaded_files:
        new_signature = tuple((f.name, f.size) for f in uploaded_files)
        if st.session_state.doc_signature != new_signature:
            with st.spinner("Indexing pages and building multi-document context..."):
                parsed_docs = [
                    extract_document_data(f.name, f.getvalue(), f.type)
                    for f in uploaded_files
                ]
                st.session_state.documents = parsed_docs
                st.session_state.doc_signature = new_signature
                st.session_state.chat_history = []
                st.session_state.scorecard = None
                st.session_state.use_sample = False

    docs = st.session_state.documents
    if docs:
        total_pages = sum(d["page_count"] for d in docs)
        st.success(f"Indexed **{len(docs)}** document(s) • **{total_pages}** total page(s)")

        with st.expander("📂 Loaded Documents", expanded=False):
            for doc in docs:
                st.markdown(
                    f"- **{doc['name']}** — {doc['page_count']} page(s), "
                    f"{doc['word_count']:,} words (~{doc['est_tokens']:,} tokens)"
                )

        st.markdown("### 2. Instant Business Audits")
        btn_summary = st.button("📑 Executive Briefing", use_container_width=True)
        btn_risks = st.button("⚠️ Risk & Compliance Scan", use_container_width=True)
        btn_metrics = st.button("📈 Financial & SLA Metrics", use_container_width=True)
        btn_compare = st.button(
            "⚖️ Compare All Documents (Diff Matrix)",
            use_container_width=True,
            disabled=len(docs) < 2,
            help="Upload 2 or more documents to run a cross-document comparison matrix.",
        )
    else:
        btn_summary = btn_risks = btn_metrics = btn_compare = False


with col_right:
    st.markdown("### 3. Intelligence Hub")

    docs = st.session_state.documents
    if not docs:
        st.info(
            "👈 Upload one or more PDF/TXT documents on the left — or click **Load Sample NDA/MSA** for an instant live demo."
        )
    else:
        total_pages = sum(d["page_count"] for d in docs)
        total_words = sum(d["word_count"] for d in docs)
        total_tokens = sum(d["est_tokens"] for d in docs)

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Documents", len(docs))
        m2.metric("Total Pages", total_pages)
        m3.metric("Word Count", f"{total_words:,}")
        m4.metric("Est. Tokens", f"{total_tokens:,}")

        if not api_key:
            st.warning("Please provide a Gemini API key in the sidebar to run AI analysis.")
            st.stop()

        try:
            client = genai.Client(api_key=api_key)
        except Exception as err:
            st.error(f"Failed to initialize Gemini Client: {err}")
            st.stop()

        combined_context = build_combined_context(docs)
        doc_names = [d["name"] for d in docs]

        tab_qa, tab_scorecard, tab_diff = st.tabs(
            ["💬 Q&A & Audit Reports", "🛡️ Risk & Clause Scorecard", "⚖️ Side-by-Side Clause Diff"]
        )

        with tab_qa:
            prompt_override = None
            if btn_summary:
                prompt_override = (
                    "Generate an Executive Briefing across the loaded document(s). Include:\n"
                    "1. Executive Summary (3-4 crisp sentences)\n"
                    "2. Top 5 Critical Takeaways\n"
                    "3. Recommended Next Actions for leadership.\n"
                    "Cite [Document Name | Page X] for every key point."
                )
            elif btn_risks:
                prompt_override = (
                    "Perform a thorough Risk & Compliance Scan. Identify legal liabilities, "
                    "uncapped obligations, penalties, termination traps, IP pitfalls, or ambiguous clauses. "
                    "Classify each finding as HIGH, MEDIUM, or LOW risk and cite [Document Name | Page X]."
                )
            elif btn_metrics:
                prompt_override = (
                    "Extract all key quantitative figures, pricing, retainers, SLAs, percentages, "
                    "deadlines, notice periods, and liability caps into a structured Markdown table "
                    "with [Document Name | Page X] citations."
                )
            elif btn_compare and len(docs) >= 2:
                prompt_override = (
                    "Perform a Multi-Document Comparison & Diff Matrix across all uploaded documents. "
                    "Compare: Scope, Pricing/Payment Terms, Term & Termination, SLAs, IP Ownership, "
                    "Confidentiality, Liability Caps, and Governing Law. Highlight conflicts, missing clauses, "
                    "and material differences in a Markdown comparison table citing [Document Name | Page X]."
                )

            for msg in st.session_state.chat_history:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

            user_input = st.chat_input("Ask any question or cross-document query...")
            active_query = prompt_override or user_input

            if active_query:
                st.session_state.chat_history.append({"role": "user", "content": active_query})
                with st.chat_message("user"):
                    st.markdown(active_query)

                system_instruction = (
                    "You are DocuIntel AI v2.0, an elite enterprise document intelligence assistant. "
                    "Answer strictly from the provided document(s) with zero hallucinations. "
                    "Always cite exact sources as [Document Name | Page X]. "
                    "If information is absent, explicitly state that it is not present in the provided documents. "
                    "Use crisp headings, bullet points, and Markdown tables when helpful."
                )
                prompt_content = f"{combined_context}\n\nUser Request:\n{active_query}"

                with st.chat_message("assistant"):
                    with st.spinner("Analyzing document(s) with Gemini..."):
                        try:
                            answer = call_gemini(
                                client=client,
                                selected_model=selected_model,
                                prompt_content=prompt_content,
                                system_instruction=system_instruction,
                            )
                            st.markdown(answer)
                            st.session_state.chat_history.append({"role": "assistant", "content": answer})
                        except Exception as err:
                            st.error(f"Error generating response: {err}")

            # Export Section
            assistant_msgs = [m for m in st.session_state.chat_history if m["role"] == "assistant"]
            if assistant_msgs:
                st.divider()
                exp_c1, exp_c2 = st.columns(2)
                base_slug = doc_names[0].rsplit(".", 1)[0] if len(doc_names) == 1 else "MultiDoc_Comparison"

                with exp_c1:
                    try:
                        latest_pdf = create_pdf_report(
                            doc_names=doc_names,
                            report_sections=[
                                {"title": "Latest Intelligence Brief", "content": assistant_msgs[-1]["content"]}
                            ],
                            total_pages=total_pages,
                            model_name=selected_model,
                        )
                        st.download_button(
                            label="📥 Export Latest Report (PDF)",
                            data=latest_pdf,
                            file_name=f"DocuIntel_Brief_{base_slug}.pdf",
                            mime="application/pdf",
                            use_container_width=True,
                        )
                    except Exception as err:
                        st.caption(f"PDF export notice: {err}")

                with exp_c2:
                    if len(assistant_msgs) >= 1:
                        try:
                            full_sections = []
                            pair_idx = 1
                            for idx, m in enumerate(st.session_state.chat_history):
                                if m["role"] == "assistant":
                                    prev_q = ""
                                    if idx > 0 and st.session_state.chat_history[idx - 1]["role"] == "user":
                                        prev_q = st.session_state.chat_history[idx - 1]["content"]
                                    title = f"Section {pair_idx}: {prev_q[:75]}" if prev_q else f"Section {pair_idx}"
                                    full_sections.append({"title": title, "content": m["content"]})
                                    pair_idx += 1

                            full_pdf = create_pdf_report(
                                doc_names=doc_names,
                                report_sections=full_sections,
                                total_pages=total_pages,
                                model_name=selected_model,
                            )
                            st.download_button(
                                label="📚 Export Full Session Audit (PDF)",
                                data=full_pdf,
                                file_name=f"DocuIntel_Full_Audit_{base_slug}.pdf",
                                mime="application/pdf",
                                use_container_width=True,
                            )
                        except Exception as err:
                            st.caption(f"Full PDF export notice: {err}")

        with tab_scorecard:
            st.markdown("Generate a structured clause-by-clause risk assessment with severity ratings and redline recommendations.")
            if st.button("🛡️ Run Automated Risk & Clause Scorecard", type="primary", use_container_width=True):
                scorecard_system = (
                    "You are a senior legal & compliance auditor. Return ONLY valid JSON matching this schema:\n"
                    "{\n"
                    '  "overall_risk": "Low" | "Medium" | "High",\n'
                    '  "risk_score": <integer 0-100 where 100 is highest risk>,\n'
                    '  "summary": "<2-sentence executive risk verdict>",\n'
                    '  "clauses": [\n'
                    "    {\n"
                    '      "category": "<e.g., Liability Cap, Termination, IP Ownership, Payment Terms, SLA, Confidentiality>",\n'
                    '      "status": "Low" | "Medium" | "High" | "Missing",\n'
                    '      "citation": "<Document Name | Page X>",\n'
                    '      "finding": "<concise grounded finding>",\n'
                    '      "recommendation": "<actionable negotiation or compliance recommendation>"\n'
                    "    }\n"
                    "  ]\n"
                    "}\n"
                    "Do not invent facts not present in the documents."
                )
                with st.spinner("Auditing clauses and computing risk scorecard..."):
                    try:
                        raw_json = call_gemini(
                            client=client,
                            selected_model=selected_model,
                            prompt_content=f"{combined_context}\n\nProduce the structured risk scorecard JSON.",
                            system_instruction=scorecard_system,
                            json_mode=True,
                        )
                        parsed = parse_scorecard_json(raw_json)
                        if parsed:
                            st.session_state.scorecard = parsed
                        else:
                            st.error("Model returned non-JSON output. Please retry.")
                    except Exception as err:
                        st.error(f"Scorecard failed: {err}")

            sc = st.session_state.scorecard
            if sc:
                s1, s2 = st.columns(2)
                s1.metric("Overall Risk Rating", sc.get("overall_risk", "Medium"))
                s2.metric("Composite Risk Score", f"{sc.get('risk_score', 'N/A')} / 100")

                st.info(sc.get("summary", ""))

                for clause in sc.get("clauses", []):
                    badge = risk_badge_html(clause.get("status", "Medium"))
                    cat = html.escape(str(clause.get("category", "Clause")))
                    cit = html.escape(str(clause.get("citation", "N/A")))
                    fnd = html.escape(str(clause.get("finding", "")))
                    rec = html.escape(str(clause.get("recommendation", "")))
                    st.markdown(
                        f"""
<div class="clause-card">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
        <strong style="font-size:1.02rem; color:#F8FAFC;">{cat}</strong>
        {badge}
    </div>
    <div style="font-size:0.82rem; color:#94A3B8; margin-bottom:6px;">Source: {cit}</div>
    <div style="color:#E2E8F0; margin-bottom:6px;"><strong>Finding:</strong> {fnd}</div>
    <div style="color:#38BDF8;"><strong>Recommendation:</strong> {rec}</div>
</div>
""",
                        unsafe_allow_html=True,
                    )

                try:
                    sc_pdf = create_pdf_report(
                        doc_names=doc_names,
                        report_sections=[
                            {"title": "Structured Risk & Clause Scorecard", "content": scorecard_to_markdown(sc)}
                        ],
                        total_pages=total_pages,
                        model_name=selected_model,
                    )
                    st.download_button(
                        label="📥 Export Scorecard Report (PDF)",
                        data=sc_pdf,
                        file_name="DocuIntel_Risk_Scorecard.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                    )
                except Exception as err:
                    st.caption(f"Scorecard PDF notice: {err}")

        with tab_diff:
            st.markdown("Inspect deterministic line-by-line clause changes side-by-side and optionally explain legal/business impact with AI.")
            if len(docs) < 2:
                st.info("Upload **2 or more documents** (PDF, DOCX, or TXT) to compare clauses side-by-side.")
                if len(docs) == 1 and SAMPLE_AGREEMENT_PATH.exists() and docs[0]["name"] != "sample_agreement.txt":
                    if st.button("⚖️ Load Sample Agreement as Document B for Comparison", use_container_width=True):
                        sample_bytes = SAMPLE_AGREEMENT_PATH.read_bytes()
                        sample_doc = extract_document_data(
                            name="sample_agreement.txt",
                            raw_bytes=sample_bytes,
                            mime_type="text/plain",
                        )
                        st.session_state.documents.append(sample_doc)
                        st.rerun()
            else:
                d_col1, d_col2 = st.columns(2)
                with d_col1:
                    idx_a = st.selectbox(
                        "Baseline Document (Left)",
                        options=list(range(len(docs))),
                        format_func=lambda i: docs[i]["name"],
                        index=0,
                    )
                with d_col2:
                    default_b = 1 if len(docs) > 1 else 0
                    idx_b = st.selectbox(
                        "Comparison Document (Right)",
                        options=list(range(len(docs))),
                        format_func=lambda i: docs[i]["name"],
                        index=default_b,
                    )

                if idx_a == idx_b:
                    st.warning("Select two different documents to compare.")
                else:
                    doc_a, doc_b = docs[idx_a], docs[idx_b]
                    diff_data = compute_side_by_side_diff(doc_a, doc_b)

                    dm1, dm2, dm3, dm4 = st.columns(4)
                    dm1.metric("Similarity", f"{diff_data['similarity_pct']}%")
                    dm2.metric("Modified Lines", diff_data["modified_count"])
                    dm3.metric("Added Lines", diff_data["added_count"])
                    dm4.metric("Removed Lines", diff_data["removed_count"])

                    only_changes = st.checkbox("Show changed clauses only", value=True)
                    rows_to_show = [
                        r for r in diff_data["rows"]
                        if (not only_changes) or r["status"] != "unchanged"
                    ]

                    if not rows_to_show:
                        st.success("Both documents have identical normalized text.")
                    else:
                        left_title = html.escape(doc_a["name"])
                        right_title = html.escape(doc_b["name"])
                        table_rows_html = []
                        status_colors = {
                            "unchanged": ("#0F172A", "#CBD5E1", "SAME"),
                            "modified": ("#422006", "#FDE68A", "MODIFIED"),
                            "added": ("#052E16", "#BBF7D0", "ADDED"),
                            "removed": ("#450A0A", "#FECACA", "REMOVED"),
                        }
                        for row in rows_to_show[:120]:
                            bg, fg, label = status_colors[row["status"]]
                            l_txt = html.escape(row["left"]) or "—"
                            r_txt = html.escape(row["right"]) or "—"
                            table_rows_html.append(
                                f'<tr style="background:{bg}; color:{fg}; border-bottom:1px solid #334155;">'
                                f'<td style="padding:6px 8px; font-size:0.75rem; font-weight:700; width:80px;">{label}</td>'
                                f'<td style="padding:6px 8px; font-size:0.84rem; vertical-align:top;">{l_txt}</td>'
                                f'<td style="padding:6px 8px; font-size:0.84rem; vertical-align:top;">{r_txt}</td>'
                                f"</tr>"
                            )

                        st.markdown(
                            f"""
<div style="overflow-x:auto; max-height:460px; overflow-y:auto; border:1px solid #334155; border-radius:8px;">
<table style="width:100%; border-collapse:collapse;">
  <thead>
    <tr style="background:#1E293B; color:#F8FAFC; text-align:left;">
      <th style="padding:8px;">Status</th>
      <th style="padding:8px;">{left_title}</th>
      <th style="padding:8px;">{right_title}</th>
    </tr>
  </thead>
  <tbody>
    {"".join(table_rows_html)}
  </tbody>
</table>
</div>
""",
                            unsafe_allow_html=True,
                        )

                    if st.button("🤖 Explain Material Legal & Commercial Differences (AI)", use_container_width=True):
                        diff_prompt = (
                            f"Compare '{doc_a['name']}' vs '{doc_b['name']}'. Focus strictly on material "
                            "legal, financial, SLA, IP, and termination differences. Highlight which party benefits "
                            "from each change and cite [Document Name | Page X]."
                        )
                        pair_context = build_combined_context([doc_a, doc_b])
                        with st.spinner("Analyzing clause differences with Gemini..."):
                            try:
                                diff_analysis = call_gemini(
                                    client=client,
                                    selected_model=selected_model,
                                    prompt_content=f"{pair_context}\n\n{diff_prompt}",
                                    system_instruction="You are a senior commercial contracts counsel. Be crisp, structured, and strictly cite [Document Name | Page X].",
                                )
                                st.markdown(diff_analysis)
                            except Exception as err:
                                st.error(f"AI diff analysis failed: {err}")
