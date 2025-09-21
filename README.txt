
# Automated Test Case Generation — Quick Start

## What I changed
- **Removed hardcoded secrets** and Windows-only paths.
- Created a clean **core library** (`improved_core.py`) with:
  - PDF/Markdown parsing → sections
  - Heuristic chunking
  - Resilient OpenAI calls with **JSON response format** + retries
  - Typed `Section`/`TestCase` dataclasses
  - JSON/Markdown exporters
- Built a **Streamlit front-end** (`app.py`) for upload, parameters, progress, and downloads.
- Added a minimal **requirements.txt**.

## How to run
```bash
# 1) (optional) create venv
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate

# 2) install deps
pip install -r requirements.txt

# 3) set your key (or paste it in the sidebar field)
export OPENAI_API_KEY=sk-...

# 4) run
streamlit run app.py
```

## Files
- `improved_core.py` — reusable library
- `app.py` — Streamlit UI
- `requirements.txt` — dependencies

## Notes
- PDF parsing is heuristic; for complex SRS formatting you can swap out `parse_pdf_sections` with your own (table-aware) parser.
- `generate_test_cases_for_section` uses `gpt-4o-mini` by default; change in the UI sidebar.
- Exports are available as **JSON** and **Markdown** in the UI.
