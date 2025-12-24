# This is a sample Python script.

# Press Shift+F10 to execute it or replace it with your code.
# Press Double Shift to search everywhere for classes, files, tool windows, actions, and settings.
from __future__ import annotations

def print_hi(name):
    # Use a breakpoint in the code line below to debug your script.
    print(f'Hi, {name}')  # Press Ctrl+F8 to toggle the breakpoint.




"""
Resume PDF Field Extractor (PyMuPDF + regex)

Features:
- Extract raw text from PDF (all pages)
- Normalize text (whitespace, line breaks)
- Extract: Name, Email, Education, Skills
- Output as Python dict + JSON

Install:
  pip install pymupdf

Usage:
  python resume_extract.py /path/to/resume.pdf
"""



from re import sub, fullmatch, search, split, compile, match, escape, IGNORECASE, MULTILINE
import json
import sys
from typing import Dict, Any, Optional, List

import fitz  # PyMuPDF


# ----------------------------
# 1) PDF -> raw text
# ----------------------------
def extract_text_pymupdf(pdf_path: str) -> str:
    """Extract text from all pages of a PDF using PyMuPDF."""
    doc = fitz.open(pdf_path)
    parts: List[str] = []
    for page in doc:
        parts.append(page.get_text("text"))
    doc.close()
    return "\n".join(parts)


# ----------------------------
# 2) Normalization helpers
# ----------------------------
EMAIL_RE = compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", IGNORECASE)

# Common section headers. Add more if your resumes use different labels.
SECTION_HEADERS = [
    "summary", "profile", "experience", "work experience", "employment",
    "education", "skills", "projects", "certifications", "certification",
    "awards", "publications", "volunteer", "activities", "interests", "objective"
]

HEADER_RE = compile(
    r"^(?:" + "|".join(escape(h) for h in sorted(SECTION_HEADERS, key=len, reverse=True)) + r")\s*$",
    IGNORECASE | MULTILINE
)


def normalize_text(text: str) -> str:
    """
    Normalize extracted PDF text:
    - Unify line breaks
    - Remove excessive whitespace
    - Join lines that are broken mid-sentence (simple heuristic)
    - Keep section-like breaks (blank lines) intact
    """
    # Normalize newlines
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Replace non-breaking spaces and weird whitespace
    text = text.replace("\u00a0", " ")

    # Trim trailing spaces on lines
    text = "\n".join(line.rstrip() for line in text.split("\n"))

    # Collapse 3+ newlines into 2 newlines (keeps paragraph breaks)
    text = sub(r"\n{3,}", "\n\n", text)

    # Collapse multiple spaces/tabs
    text = sub(r"[ \t]{2,}", " ", text)

    # Heuristic: join wrapped lines that look like the same sentence:
    # If a line doesn't end with punctuation and next line starts with lowercase, join them.
    lines = text.split("\n")
    joined: List[str] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            joined.append("")  # preserve blank lines
            i += 1
            continue

        if i + 1 < len(lines):
            nxt = lines[i + 1].strip()
            if nxt and (
                    not search(r"[.!?:;]$", line)
                    and match(r"^[a-z]", nxt)
            ):
                # join with space
                joined.append(f"{line} {nxt}")
                i += 2
                continue

        joined.append(line)
        i += 1

    # Re-collapse any accidental extra blanks
    out = "\n".join(joined)
    out = sub(r"\n{3,}", "\n\n", out).strip()
    return out


# ----------------------------
# 3) Section extraction
# ----------------------------
def find_section(text: str, section_name: str) -> Optional[str]:
    """
    Extract a section by header label, returning text between this header and the next header.
    Matches headers that appear on their own line (case-insensitive).
    """
    # Build a header regex that matches the target section exactly on a line
    target_re = compile(rf"^{escape(section_name)}\s*$", IGNORECASE | MULTILINE)

    m = target_re.search(text)
    if not m:
        return None

    start = m.end()

    # Find next header after the target header
    next_m = HEADER_RE.search(text, pos=start)
    end = next_m.start() if next_m else len(text)

    section_text = text[start:end].strip()
    return section_text if section_text else None


# ----------------------------
# 4) Field extraction rules
# ----------------------------
def extract_email(text: str) -> Optional[str]:
    m = EMAIL_RE.search(text)
    return m.group(0) if m else None


def extract_name(text: str) -> Optional[str]:
    """
    Simple heuristic:
    - Look at the first ~10 non-empty lines
    - Pick the first line that looks like a person name:
      * 2-4 words
      * mostly alphabetic
      * not containing common resume words
      * not an email/phone/url line
    """
    bad_tokens = {"resume", "curriculum", "vitae", "cv", "profile", "summary"}
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    for ln in lines[:10]:
        low = ln.lower()
        if any(tok in low for tok in bad_tokens):
            continue
        if EMAIL_RE.search(ln):
            continue
        if "http" in low or "www." in low:
            continue
        if search(r"\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b", ln):  # phone-ish
            continue

        # Name-like: 2-4 words, letters/apostrophes/hyphens/periods allowed
        words = ln.split()
        if 2 <= len(words) <= 4 and fullmatch(r"[A-Za-z][A-Za-z .'\-]+", ln):
            return ln

    # Fallback: first non-empty line
    return lines[0] if lines else None


def extract_education(text: str) -> Optional[str]:
    # Try exact "Education"
    sec = find_section(text, "Education")
    if sec:
        return sec

    # Fallback: look for degree keywords if no header exists
    degree_re = compile(
        r"(Bachelor|Master|B\.?S\.?|M\.?S\.?|Ph\.?D\.?|Doctorate|B\.?A\.?|M\.?A\.?)",
        IGNORECASE
    )
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    hits = [ln for ln in lines if degree_re.search(ln)]
    return "\n".join(hits[:8]) if hits else None


def parse_skills_list(section_text: str) -> List[str]:
    """
    Convert skills section text into a list:
    - Split on commas, bullets, pipes, or semicolons
    - Keep multi-word skills
    """
    # Normalize bullet characters to commas
    cleaned = section_text.replace("•", ",").replace("·", ",").replace("●", ",")
    # Split on common separators
    raw = split(r"[,;|]\s*|\n+", cleaned)
    skills = []
    for item in raw:
        s = item.strip(" -\t")
        if not s:
            continue
        # Avoid super long lines (often sentences)
        if len(s) > 60:
            continue
        skills.append(s)
    # De-duplicate preserving order
    seen = set()
    uniq = []
    for s in skills:
        key = s.lower()
        if key not in seen:
            uniq.append(s)
            seen.add(key)
    return uniq


def extract_skills(text: str) -> List[str]:
    sec = find_section(text, "Skills")
    if sec:
        return parse_skills_list(sec)

    # Fallback: scan for a line starting with "Skills:" or "Technical Skills:"
    m = search(r"^(?:technical\s+)?skills\s*:\s*(.+)$", text, IGNORECASE | MULTILINE)
    if m:
        return parse_skills_list(m.group(1))

    return []


# ----------------------------
# 5) Main extraction
# ----------------------------
def extract_resume_fields(pdf_path: str) -> Dict[str, Any]:
    raw = extract_text_pymupdf(pdf_path)
    norm = normalize_text(raw)

    result: Dict[str, Any] = {
        "name": extract_name(norm),
        "email": extract_email(norm),
        "education": extract_education(norm),
        "skills": extract_skills(norm),
        "raw_text": raw,              # keep if you want debugging/auditing
        "normalized_text": norm,      # keep if you want debugging/auditing
    }

    return result


def main():


    pdf_path = "resume.pdf"
    fields = extract_resume_fields(pdf_path)

    # Print pretty JSON
    print(json.dumps(fields, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

