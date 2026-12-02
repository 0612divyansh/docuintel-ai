import json
import re
from google import genai
from google.genai import types

MODEL_OPTIONS = [
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-3.8-flash",
    "gemini-3.1-pro-preview",
]

QA_SYSTEM_INSTRUCTION = (
    "You are DocuIntel AI v2.0, an elite enterprise document intelligence assistant. "
    "Answer strictly from the provided document(s) with zero hallucinations. "
    "Always cite exact sources as [Document Name | Page X]. "
    "If information is absent, explicitly state that it is not present in the provided documents. "
    "Use crisp headings, bullet points, and Markdown tables when helpful."
)

SCORECARD_SYSTEM_INSTRUCTION = (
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

DIFF_SYSTEM_INSTRUCTION = (
    "You are a senior commercial contracts counsel. Be crisp, structured, and strictly cite [Document Name | Page X]."
)

PRESET_PROMPTS = {
    "briefing": (
        "Generate an Executive Briefing across the loaded document(s). Include:\n"
        "1. Executive Summary (3-4 crisp sentences)\n"
        "2. Top 5 Critical Takeaways\n"
        "3. Recommended Next Actions for leadership.\n"
        "Cite [Document Name | Page X] for every key point."
    ),
    "risks": (
        "Perform a thorough Risk & Compliance Scan. Identify legal liabilities, "
        "uncapped obligations, penalties, termination traps, IP pitfalls, or ambiguous clauses. "
        "Classify each finding as HIGH, MEDIUM, or LOW risk and cite [Document Name | Page X]."
    ),
    "metrics": (
        "Extract all key quantitative figures, pricing, retainers, SLAs, percentages, "
        "deadlines, notice periods, and liability caps into a structured Markdown table "
        "with [Document Name | Page X] citations."
    ),
    "compare": (
        "Perform a Multi-Document Comparison & Diff Matrix across all uploaded documents. "
        "Compare: Scope, Pricing/Payment Terms, Term & Termination, SLAs, IP Ownership, "
        "Confidentiality, Liability Caps, and Governing Law. Highlight conflicts, missing clauses, "
        "and material differences in a Markdown comparison table citing [Document Name | Page X]."
    ),
}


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
