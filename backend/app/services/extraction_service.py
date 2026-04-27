import re
import unicodedata
import uuid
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
    temp_dir = Path(settings.upload_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if not text.strip():
                # OCR fallback for scanned PDFs.
                temp_img_path = temp_dir / f"ocr_{uuid.uuid4().hex}.png"
                try:
                    page.to_image(resolution=300).save(str(temp_img_path), format="PNG")
                    try:
                        text = pytesseract.image_to_string(Image.open(str(temp_img_path))) or ""
                    except Exception:
                        text = ""
                finally:
                    if temp_img_path.exists():
                        temp_img_path.unlink()
            chunks.append(text)
    return "\n".join(chunks)


def _extract_text_from_image(file_path: str) -> str:
    image = Image.open(file_path)
    try:
        return pytesseract.image_to_string(image)
    except Exception:
        return ""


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


def _normalize_text(text: str) -> str:
    # Normalize accents to improve FR/EN matching stability.
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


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

    normalized_text = _normalize_text(raw_text)

    for raw_line, norm_line in zip(raw_text.splitlines(), normalized_text.splitlines()):
        line = raw_line.strip()
        normalized_line = norm_line.strip()
        if not line:
            continue
        if not fields["consignee"]:
            fields["consignee"] = (
                _search(r"(?:consignee|consigne|notify|client)\s*[:\-]\s*(.+)", line)
                or _search(r"(?:consignee|consigne|notify|client)\s*[:\-]\s*(.+)", normalized_line)
            )
        if fields["packages"] is None:
            fields["packages"] = (
                _search_int(r"(?:number\s+of\s+packages|packages|nombre\s+de\s+colis|nb\s*colis)\s*[:\-]?\s*([0-9\., ]+)", line)
                or _search_int(r"(?:number\s+of\s+packages|packages|nombre\s+de\s+colis|nb\s*colis)\s*[:\-]?\s*([0-9\., ]+)", normalized_line)
            )
        if fields["gross_weight"] is None:
            fields["gross_weight"] = (
                _search_float(r"(?:gross\s+weight|poids\s+brut)\s*[:\-]?\s*([0-9\., ]+)", line)
                or _search_float(r"(?:gross\s+weight|poids\s+brut)\s*[:\-]?\s*([0-9\., ]+)", normalized_line)
            )
        if fields["commercial_weight"] is None:
            fields["commercial_weight"] = (
                _search_float(r"(?:commercial\s+weight|net\s+weight|poids\s+commercial|poids\s+net)\s*[:\-]?\s*([0-9\., ]+)", line)
                or _search_float(r"(?:commercial\s+weight|net\s+weight|poids\s+commercial|poids\s+net)\s*[:\-]?\s*([0-9\., ]+)", normalized_line)
            )
        if not fields["transport_unit_number"]:
            fields["transport_unit_number"] = _search(
                r"(?:transport\s+unit\s+number|container\s+number|truck\s+number|n[°o]\s*de\s*l[' ]?unite\s*de\s*transport|numero\s*unite\s*transport|immatriculation)\s*[:\-]?\s*([A-Za-z0-9\-/]+)",
                line,
            ) or _search(
                r"(?:transport\s+unit\s+number|container\s+number|truck\s+number|n[°o]\s*de\s*l[' ]?unite\s*de\s*transport|numero\s*unite\s*transport|immatriculation)\s*[:\-]?\s*([A-Za-z0-9\-/]+)",
                normalized_line,
            )
        if not fields["incoterm"]:
            fields["incoterm"] = _search(r"(?:incoterm)\s*[:\-]?\s*([A-Za-z]{3})", line) or _search(
                r"(?:incoterm)\s*[:\-]?\s*([A-Za-z]{3})", normalized_line
            )
        if not fields["destination"]:
            fields["destination"] = _search(r"(?:destination)\s*[:\-]?\s*([A-Za-z0-9 ,\-/]+)", line) or _search(
                r"(?:destination)\s*[:\-]?\s*([A-Za-z0-9 ,\-/]+)", normalized_line
            )
        if not fields["transport_type"]:
            fields["transport_type"] = _search(
                r"(?:transport\s+type|moyen\s+de\s+transport|mode\s+de\s+transport)\s*[:\-]?\s*(truck|container|camion|conteneur)",
                normalized_line,
            )

    # Heuristic fallback: if strict "field: value" patterns fail, look for useful lines.
    if not fields["incoterm"]:
        fields["incoterm"] = _search(r"\b(EXW|FCA|CPT|CIP|DAP|DPU|DDP|FAS|FOB|CFR|CIF)\b", normalized_text)
    if not fields["transport_type"]:
        transport = _search(r"\b(truck|container|camion|conteneur)\b", normalized_text)
        if transport:
            fields["transport_type"] = "container" if transport.lower() in {"container", "conteneur"} else "truck"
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
