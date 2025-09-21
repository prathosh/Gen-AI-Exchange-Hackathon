
"""
improved_core.py
----------------
Core library for automated test-case generation from SRS-like documents.

Features:
- PDF and Markdown ingestion
- Simple section parsing (headings + body)
- Optional heuristic chunking
- Robust OpenAI calls with retries and structured JSON output
- Markdown & JSON exporters
- No hardcoded secrets. Uses env var OPENAI_API_KEY or injected client.
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import time
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any, Iterable, Tuple

# Optional deps
try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None

# OpenAI (v1)
try:
    from openai import OpenAI
except Exception:
    OpenAI = None

HEADING_RE = re.compile(r'^(#{1,6})\s+(.*)$')
BULLET_RE = re.compile(r'^\s*[-*•]\s+')

@dataclass
class Section:
    level: int
    title: str
    text: str

@dataclass
class TestCase:
    id: str
    title: str
    description: str
    preconditions: List[str]
    steps: List[str]
    expected_result: str
    priority: str
    type: str
    tags: List[str]

def _iter_pdf_text(pdf_bytes: bytes) -> Iterable[Tuple[int, str]]:
    if fitz is None:
        raise RuntimeError("PyMuPDF not installed. Add 'pymupdf' to requirements.")
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for i, page in enumerate(doc, start=1):
            yield i, page.get_text("text")

def parse_pdf_sections(pdf_bytes: bytes) -> List[Section]:
    """
    Naive heading detector:
    - Line starting with ALL CAPS or numbered ('1.', '1.1') becomes a heading level 2
    - Lines with obvious bullets are appended to body
    """
    sections: List[Section] = []
    current = Section(level=1, title="Document", text="")
    sections.append(current)

    for _, text in _iter_pdf_text(pdf_bytes):
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                current.text += "\n"
                continue
            if re.match(r'^(\d+(\.\d+)*\s+)|([A-Z][A-Z0-9\s\-]{4,})$', line):
                current = Section(level=2, title=line, text="")
                sections.append(current)
            else:
                current.text += (line + "\n")
    return sections

def parse_md_sections(md_text: str) -> List[Section]:
    sections: List[Section] = []
    current: Optional[Section] = None
    for raw_line in md_text.splitlines():
        m = HEADING_RE.match(raw_line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            current = Section(level=level, title=title, text="")
            sections.append(current)
        else:
            if current is None:
                current = Section(level=1, title="Document", text="")
                sections.append(current)
            current.text += raw_line + "\n"
    return sections

def chunk_text(text: str, max_chars: int = 4000) -> List[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text]
    # split by paragraphs, then accumulate
    paras = re.split(r'\n\s*\n', text)
    out: List[str] = []
    buf = ""
    for p in paras:
        if len(buf) + len(p) + 2 > max_chars and buf:
            out.append(buf.strip())
            buf = p
        else:
            buf = (buf + "\n\n" + p).strip()
    if buf:
        out.append(buf.strip())
    return out

SYSTEM_PROMPT = """You are a senior QA engineer. Given an SRS section, produce concise, high-quality test cases.
Return STRICT JSON with this schema:
{
  "test_cases": [{
    "id": "string",
    "title": "string",
    "description": "string",
    "preconditions": ["string"],
    "steps": ["string"],
    "expected_result": "string",
    "priority": "P1|P2|P3",
    "type": "Functional|Non-Functional|Negative|Edge",
    "tags": ["string"]
  }]
}
Keep steps imperative. Avoid repetition. No narrative, only facts.
"""

def _ensure_client(client: Optional[Any]) -> Any:
    if client is not None:
        return client
    if OpenAI is None:
        raise RuntimeError("openai package not installed. Add 'openai' to requirements.")
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY not set. Provide env var or pass a client.")
    return OpenAI(api_key=key)

def call_openai_json(
    prompt: str,
    model: str = "gpt-4o-mini",
    temperature: float = 0.2,
    max_retries: int = 5,
    client: Optional[Any] = None,
) -> Dict[str, Any]:
    client = _ensure_client(client)
    last_err = None
    for attempt in range(max_retries):
        try:
            resp = client.chat.completions.create(
                model=model,
                temperature=temperature,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
            )
            content = resp.choices[0].message.content
            return json.loads(content)
        except Exception as e:
            last_err = e
            # Exponential backoff
            time.sleep(2 ** attempt * 0.5)
    raise RuntimeError(f"OpenAI call failed after retries: {last_err}")

def generate_test_cases_for_section(
    title: str,
    text: str,
    n_cases_hint: int = 5,
    model: str = "gpt-4o-mini",
    client: Optional[Any] = None,
) -> List[TestCase]:
    prompt = f"""Section Title: {title}

Section Content:
\"\"\"
{text.strip()[:12000]}
\"\"\"

Please produce approximately {n_cases_hint} diverse test cases.
"""
    data = call_openai_json(prompt=prompt, model=model, client=client)
    out: List[TestCase] = []
    for i, tc in enumerate(data.get("test_cases", []), start=1):
        try:
            out.append(
                TestCase(
                    id=str(tc.get("id") or f"{title[:20].strip().replace(' ', '_')}_{i}"),
                    title=str(tc.get("title") or f"{title} - Case {i}"),
                    description=str(tc.get("description") or ""),
                    preconditions=list(tc.get("preconditions") or []),
                    steps=list(tc.get("steps") or []),
                    expected_result=str(tc.get("expected_result") or ""),
                    priority=str(tc.get("priority") or "P2"),
                    type=str(tc.get("type") or "Functional"),
                    tags=list(tc.get("tags") or []),
                )
            )
        except Exception:
            # skip malformed
            continue
    return out

def export_json(sections_to_cases: List[Tuple[Section, List[TestCase]]]) -> str:
    payload = []
    for sec, cases in sections_to_cases:
        payload.append({
            "section": {"level": sec.level, "title": sec.title},
            "test_cases": [asdict(c) for c in cases],
        })
    return json.dumps(payload, indent=2, ensure_ascii=False)

def export_markdown(sections_to_cases: List[Tuple[Section, List[TestCase]]]) -> str:
    lines: List[str] = ["# Generated Test Cases\n"]
    for sec, cases in sections_to_cases:
        h = "#" * max(2, min(6, sec.level + 1))
        lines.append(f"{h} {sec.title}")
        lines.append("")
        for c in cases:
            lines.append(f"**{c.id} — {c.title}**  \n_{c.type} • {c.priority} • {', '.join(c.tags) if c.tags else 'untagged'}_")
            lines.append("")
            if c.description:
                lines.append(c.description)
                lines.append("")
            if c.preconditions:
                lines.append("**Preconditions**")
                for p in c.preconditions:
                    lines.append(f"- {p}")
                lines.append("")
            if c.steps:
                lines.append("**Steps**")
                for i, s in enumerate(c.steps, 1):
                    lines.append(f"{i}. {s}")
                lines.append("")
            if c.expected_result:
                lines.append("**Expected Result**")
                lines.append(f"- {c.expected_result}")
                lines.append("")
        lines.append("---\n")
    return "\n".join(lines).strip()
