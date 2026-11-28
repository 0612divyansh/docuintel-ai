import os
import streamlit as st
from dotenv import load_dotenv
from pypdf import PdfReader
from google import genai
from google.genai import types

# Load environment variables
load_dotenv()
default_api_key = os.getenv("GEMINI_API_KEY", "")
if not default_api_key:
    try:
        default_api_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        pass

# Page Configuration
st.set_page_config(
    page_title="DocuIntel AI | Enterprise Document Assistant",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling
st.markdown("""
<style>
    .main-header {
        font-size: 2.2rem;
        font-weight: 700;
        background: linear-gradient(90deg, #4F46E5, #06B6D4);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.2rem;
    }
    .sub-header {
        color: #94A3B8;
        font-size: 1rem;
        margin-bottom: 1.5rem;
    }
    .metric-card {
        background-color: #1E293B;
        border-radius: 8px;
        padding: 16px;
        border: 1px solid #334155;
        margin-bottom: 12px;
    }
    .stChatMessage {
        border-radius: 10px;
    }
</style>
""", unsafe_allow_html=True)

# Sidebar Configuration
with st.sidebar:
    st.markdown("# ⚡ **DocuIntel AI**")
    st.markdown("*Enterprise Document Analysis & Intelligence*")
    st.divider()

    api_key = st.text_input(
        "Gemini API Key", 
        value=default_api_key, 
        type="password",
        help="Loaded automatically from .env or enter custom key"
    )

    selected_model = st.selectbox(
        "AI Model",
        ["gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.1-pro-preview"],
        index=0,
        help="Gemini 3.5 Flash is ultra-fast, stable, and handles 1M+ tokens."
    )

    st.divider()
    st.markdown("#### 💼 **Client Demo Presets**")
    st.info("Demonstrate high-value business use cases to prospective clients:")
    st.markdown("""
    - 📑 **Contract / NDA Risk Audit**
    - 📊 **Financial Earnings Summary**
    - 📋 **SOP & Employee Handbooks**
    - 🔍 **Due Diligence Deep Dive**
    """)
    st.divider()
    st.caption("Powered by Google Gemini 2.5 Flash • Built by Divyansh Shandil")

# Main Header
st.markdown('<div class="main-header">DocuIntel AI — Document Intelligence</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">Upload business contracts, reports, or manuals and extract instant insights with high-precision citations.</div>', unsafe_allow_html=True)

# Helper function to extract text with page numbers
def extract_pdf_data(uploaded_file):
    reader = PdfReader(uploaded_file)
    extracted_pages = []
    total_text = ""
    for idx, page in enumerate(reader.pages):
        page_text = page.extract_text() or ""
        extracted_pages.append({"page": idx + 1, "text": page_text})
        total_text += f"\n--- [Page {idx + 1}] ---\n{page_text}"
    return extracted_pages, total_text

# Initialize session state for chat and docs
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "doc_text" not in st.session_state:
    st.session_state.doc_text = ""
if "doc_pages" not in st.session_state:
    st.session_state.doc_pages = []
if "doc_name" not in st.session_state:
    st.session_state.doc_name = ""

# Document Upload Section
col1, col2 = st.columns([1, 2])

with col1:
    st.markdown("### 1. Upload Document")
    uploaded_file = st.file_uploader("Upload PDF or TXT", type=["pdf", "txt"])

    if uploaded_file is not None:
        if st.session_state.doc_name != uploaded_file.name:
            with st.spinner("Extracting document structure & pages..."):
                if uploaded_file.type == "application/pdf":
                    pages, full_text = extract_pdf_data(uploaded_file)
                    st.session_state.doc_pages = pages
                    st.session_state.doc_text = full_text
                else:
                    full_text = uploaded_file.read().decode("utf-8")
                    st.session_state.doc_text = full_text
                    st.session_state.doc_pages = [{"page": 1, "text": full_text}]
                
                st.session_state.doc_name = uploaded_file.name
                st.session_state.chat_history = []
            st.success(f"Loaded: **{uploaded_file.name}** ({len(st.session_state.doc_pages)} pages)")

    # Quick Analysis Actions
    if st.session_state.doc_text:
        st.markdown("### 2. Instant Business Audits")
        btn_summary = st.button("📑 Executive Briefing (Key Takeaways)", use_container_width=True)
        btn_risks = st.button("⚠️ Risk & Compliance Scan", use_container_width=True)
        btn_metrics = st.button("📈 Key Financial / Data Metrics", use_container_width=True)

with col2:
    st.markdown("### 3. Intelligent Conversation & Insights")
    
    if not st.session_state.doc_text:
        st.info("👈 Please upload a PDF or document on the left to start analyzing.")
    else:
        # Client Initialization
        if not api_key:
            st.warning("Please provide a Gemini API key in the sidebar.")
            st.stop()
        
        try:
            client = genai.Client(api_key=api_key)
        except Exception as e:
            st.error(f"Failed to initialize Gemini Client: {e}")
            st.stop()

        # Handle Quick Audit Button Triggers
        prompt_override = None
        if 'btn_summary' in locals() and btn_summary:
            prompt_override = "Generate an Executive Briefing of this document. Include: 1) Executive Summary (3 sentences), 2) Top 5 Critical Takeaways, 3) Recommended Next Actions. Cite page numbers where applicable."
        elif 'btn_risks' in locals() and btn_risks:
            prompt_override = "Perform a thorough Risk & Compliance Scan of this document. Identify any legal liabilities, high-risk clauses, penalties, ambiguous terms, or compliance warnings. Cite specific page numbers for every finding."
        elif 'btn_metrics' in locals() and btn_metrics:
            prompt_override = "Extract all key figures, percentages, dates, milestones, financial numbers, and quantitative metrics found across this document in a clean markdown table with page references."

        # Display Chat History
        for msg in st.session_state.chat_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        # Handle user prompt or button trigger
        user_input = st.chat_input("Ask any question about the uploaded document...")
        active_query = prompt_override or user_input

        if active_query:
            # Display user query
            st.session_state.chat_history.append({"role": "user", "content": active_query})
            with st.chat_message("user"):
                st.markdown(active_query)

            # System prompt for high-precision document answering
            system_instruction = (
                "You are DocuIntel AI, an elite enterprise document analysis assistant. "
                "Your objective is to answer questions strictly based on the provided document with zero hallucinations. "
                "Always cite the exact page number (e.g. '[Page 3]') when referencing facts or clauses. "
                "If information is missing from the document, clearly state that it is not mentioned. "
                "Use professional formatting, bullet points, and tables where suitable."
            )

            prompt_content = f"Document Content:\n{st.session_state.doc_text}\n\nUser Question:\n{active_query}"

            with st.chat_message("assistant"):
                with st.spinner("Analyzing document with Gemini..."):
                    answer = None
                    # Try selected model first, with fallback to gemini-3.5-flash
                    models_to_try = [selected_model]
                    if selected_model != "gemini-3.5-flash":
                        models_to_try.append("gemini-3.5-flash")

                    last_error = None
                    for m in models_to_try:
                        try:
                            response = client.models.generate_content(
                                model=m,
                                contents=prompt_content,
                                config=types.GenerateContentConfig(
                                    system_instruction=system_instruction,
                                    temperature=0.2,
                                )
                            )
                            answer = response.text
                            break
                        except Exception as err:
                            last_error = err
                            continue

                    if answer:
                        st.markdown(answer)
                        st.session_state.chat_history.append({"role": "assistant", "content": answer})
                    else:
                        st.error(f"Error generating response: {last_error}")
