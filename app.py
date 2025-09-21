
# app.py — Streamlit frontend for the improved test-case generator
import os
import io
import json
import streamlit as st

from improved_core import (
    parse_pdf_sections, parse_md_sections, chunk_text,
    generate_test_cases_for_section, export_json, export_markdown, Section
)

st.set_page_config(page_title="SRS → Test Cases", page_icon="🧪", layout="wide")

st.title("🧪 Automated Test Case Generator")
st.caption("Parse SRS (PDF/Markdown), generate structured test cases with OpenAI, and export JSON/Markdown.")

with st.sidebar:
    st.header("Settings")
    api_key = st.text_input("OpenAI API Key", value=os.getenv("OPENAI_API_KEY", ""), type="password", help="Will use OPENAI_API_KEY env var if left blank.")
    model = st.selectbox("Model", ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"], index=0)
    cases_per_section = st.slider("Approx. cases per section", 1, 15, 5)
    chunk_size = st.slider("Max chars per chunk", 1000, 8000, 4000, step=500)
    st.markdown("---")
    run_button = st.button("🚀 Generate Test Cases", type="primary")

tab1, tab2 = st.tabs(["📄 Upload", "📤 Exports"])

with tab1:
    uploaded = st.file_uploader("Upload SRS file (PDF or Markdown)", type=["pdf", "md", "txt"])
    input_text = st.text_area("…or paste Markdown/text here", height=200, placeholder="# Requirements\n...")

if "sections" not in st.session_state:
    st.session_state.sections = []
if "results" not in st.session_state:
    st.session_state.results = None

def _parse_sections() -> list[Section]:
    if uploaded is not None and uploaded.type == "application/pdf":
        data = uploaded.read()
        return parse_pdf_sections(data)
    # else interpret as text/markdown
    md_text = ""
    if uploaded is not None:
        md_text = uploaded.read().decode("utf-8", errors="replace")
    if input_text.strip():
        md_text = input_text
    if not md_text.strip():
        return []
    return parse_md_sections(md_text)

if run_button:
    if not (uploaded or input_text.strip()):
        st.error("Please upload a file or paste text.")
    else:
        if api_key:
            os.environ["OPENAI_API_KEY"] = api_key  # picked up by improved_core
        sections = _parse_sections()
        st.session_state.sections = sections
        if not sections:
            st.error("No sections detected. Check your input.")
        else:
            st.success(f"Parsed {len(sections)} section(s). Generating…")
            results = []
            progress = st.progress(0)
            status = st.empty()
            total = len(sections)
            for i, sec in enumerate(sections, start=1):
                status.write(f"Generating cases for: **{sec.title[:60]}**")
                chunks = chunk_text(sec.text, max_chars=chunk_size)
                cases = []
                for ch in chunks:
                    try:
                        cases.extend(generate_test_cases_for_section(sec.title, ch, n_cases_hint=cases_per_section, model=model))
                    except Exception as e:
                        st.warning(f"Section '{sec.title}' chunk failed: {e}")
                # Deduplicate by (title, expected_result)
                dedup_key = set()
                unique = []
                for c in cases:
                    key = (c.title.strip().lower(), c.expected_result.strip().lower())
                    if key not in dedup_key:
                        dedup_key.add(key)
                        unique.append(c)
                results.append((sec, unique))
                progress.progress(i/total)
            st.session_state.results = results
            st.success("Generation complete. See the Exports tab.")

with tab2:
    if st.session_state.get("results"):
        json_payload = export_json(st.session_state.results)
        md_payload = export_markdown(st.session_state.results)
        st.download_button("⬇️ Download JSON", data=json_payload.encode("utf-8"), file_name="test_cases.json", mime="application/json")
        st.download_button("⬇️ Download Markdown", data=md_payload.encode("utf-8"), file_name="test_cases.md", mime="text/markdown")
        st.code(md_payload[:4000], language="markdown")
    else:
        st.info("Run generation first to see exports.")
