import re
from pathlib import Path
from typing import Dict, Optional

import pdfplumber
import pytesseract
from PIL import Image

from app.core.config import settings
from app.services.extraction.llm_fallback import extract_with_llm
from app.services.extraction.template_registry import get_template

if settings.tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd


def _extract_text_from_pdf(file_path: str) -> str:
    chunks = []
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            chunks.append(text)
    return "\n".join(chunks)


def _extract_text_from_image(file_path: str) -> str:
    image = Image.open(file_path)
    return pytesseract.image_to_string(image)


def extract_raw_text(file_path: str) -> str:
    ext = Path(file_path).suffix.lower()
    if ext == ".pdf":
        text = _extract_text_from_pdf(file_path)
        if text.strip():
            return text
        return ""
    if ext in {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}:
        return _extract_text_from_image(file_path)
    return ""


def _search(pattern: str, text: str) -> Optional[str]:
    match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    return match.group(1).strip() if match else None


def _search_float(pattern: str, text: str) -> Optional[float]:
    value = _search(pattern, text)
    if not value:
        return None
    cleaned = value.replace(",", ".")
    cleaned = re.sub(r"[^0-9.]", "", cleaned)
    try:
        return float(cleaned)
    except ValueError:
        return None


def _search_int(pattern: str, text: str) -> Optional[int]:
    value = _search(pattern, text)
    if not value:
        return None
    digits = re.sub(r"[^0-9]", "", value)
    return int(digits) if digits else None


def parse_fields(raw_text: str, doc_type: str = "") -> Dict[str, Optional[str]]:
    # Lecture ligne par ligne: on scanne chaque ligne et on prend la première occurrence.
    fields: Dict[str, Optional[str]] = {
        "consignee": None,
        "packages": None,
        "gross_weight": None,
        "commercial_weight": None,
        "transport_unit_number": None,
        "incoterm": None,
        "destination": None,
        "transport_type": None,
    }

    for line in raw_text.splitlines():
        if not fields["consignee"]:
            fields["consignee"] = _search(r"(?:consignee|notify)\s*[:\-]\s*(.+)", line)
        if fields["packages"] is None:
            fields["packages"] = _search_int(r"(?:number\s+of\s+packages|packages)\s*[:\-]\s*([0-9\., ]+)", line)
        if fields["gross_weight"] is None:
            fields["gross_weight"] = _search_float(r"(?:gross\s+weight)\s*[:\-]\s*([0-9\., ]+)", line)
        if fields["commercial_weight"] is None:
            fields["commercial_weight"] = _search_float(r"(?:commercial\s+weight|net\s+weight)\s*[:\-]\s*([0-9\., ]+)", line)
        if not fields["transport_unit_number"]:
            fields["transport_unit_number"] = _search(
                r"(?:transport\s+unit\s+number|container\s+number|truck\s+number)\s*[:\-]\s*([A-Za-z0-9\-/]+)",
                line,
            )
        if not fields["incoterm"]:
            fields["incoterm"] = _search(r"(?:incoterm)\s*[:\-]\s*([A-Za-z]{3})", line)
        if not fields["destination"]:
            fields["destination"] = _search(r"(?:destination)\s*[:\-]\s*([A-Za-z0-9 ,\-]+)", line)
        if not fields["transport_type"]:
            fields["transport_type"] = _search(r"(?:transport\s+type)\s*[:\-]\s*(truck|container)", line)
    template = get_template(doc_type)
    for field_name, patterns in template.items():
        if not fields.get(field_name):
            for pattern in patterns:
                value = _search(pattern, raw_text)
                if value:
                    fields[field_name] = value
                    break

    if sum(1 for value in fields.values() if value not in (None, "")) < 2:
        # Keep fallback optional and non-blocking.
        extract_with_llm(raw_text)
    return fields
