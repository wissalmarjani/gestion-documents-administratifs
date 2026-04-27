from collections import defaultdict
from typing import Dict, List

from rapidfuzz import fuzz
from app.models import Document

DEFAULT_RULES = [
    {"field": "consignee", "rule": "fuzzy_equal", "threshold": 88, "severity": "ERROR"},
    {"field": "packages", "rule": "must_be_equal", "severity": "ERROR"},
    {"field": "gross_weight", "rule": "must_be_equal", "tolerance": 5, "severity": "ERROR"},
    {"field": "commercial_weight", "rule": "must_be_equal", "tolerance": 5, "severity": "ERROR"},
    {"field": "transport_unit_number", "rule": "must_be_equal", "severity": "ERROR"},
    {"field": "incoterm", "rule": "must_be_equal", "severity": "ERROR"},
    {"field": "destination", "rule": "fuzzy_equal", "threshold": 90, "severity": "ERROR"},
    {"field": "transport_type", "rule": "must_be_equal", "severity": "ERROR"},
]

REQUIRED_FIELDS_BY_DOC_TYPE = {
    "CC": ["consignee", "packages", "gross_weight", "destination"],
    "INVOICE": ["consignee", "commercial_weight", "destination"],
    "BC": ["consignee", "packages", "destination"],
    "PHYTO": ["consignee", "destination", "transport_type"],
}


def _normalized(value):
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip().lower()
    if isinstance(value, float):
        return round(value, 3)
    return value


def _fuzzy_consistent(values: list[str], threshold: int) -> bool:
    base = values[0]
    return all(fuzz.ratio(base, value) >= threshold for value in values[1:])


def validate_consistency(documents: List[Document], rules: list[dict] | None = None) -> Dict[str, object]:
    issues = []
    status = "VALID"
    rules = rules or DEFAULT_RULES
    checks_by_document: Dict[str, Dict[str, str]] = {}
    checks_by_tc: Dict[str, Dict[str, str]] = {}

    fields_for_transport = [
        "consignee",
        "packages",
        "gross_weight",
        "commercial_weight",
        "transport_unit_number",
        "incoterm",
        "destination",
        "transport_type",
    ]

    # Validation de structure par type de document.
    for doc in documents:
        doc_checks = {}
        required = REQUIRED_FIELDS_BY_DOC_TYPE.get(doc.doc_type, [])
        for field in required:
            value = getattr(doc, field, None)
            if value in (None, ""):
                doc_checks[field] = "MANQUANT"
                issues.append(
                    {
                        "field": field,
                        "level": "ERROR",
                        "message": f"Structure invalide: champ obligatoire manquant dans {doc.doc_type}",
                        "values": {doc.doc_type: ""},
                    }
                )
                status = "INCONSISTENT"
            else:
                doc_checks[field] = "OK"

        # Verification de forme juridique minimale (presence d'en-tete de type de document).
        text_blob = (doc.raw_text or "").lower()
        legal_markers = {
            "INVOICE": ["invoice", "facture"],
            "CC": ["certificate", "conformity", "certificat"],
            "BC": ["purchase order", "bon de commande", "commande"],
            "PHYTO": ["phytosanitary", "phyto", "phytosanitaire"],
        }
        markers = legal_markers.get(doc.doc_type, [])
        if markers and not any(marker in text_blob for marker in markers):
            doc_checks["document_legal_form"] = "INVALIDE"
            issues.append(
                {
                    "field": "document_legal_form",
                    "level": "ERROR",
                    "message": f"Forme juridique invalide: en-tete {doc.doc_type} non detecte",
                    "values": {doc.doc_type: "header_missing"},
                }
            )
            status = "INCONSISTENT"
        else:
            doc_checks["document_legal_form"] = "OK"
        checks_by_document[doc.doc_type] = doc_checks

    for rule in rules:
        field = rule["field"]
        seen = defaultdict(list)
        missing_docs = []

        for doc in documents:
            value = getattr(doc, field)
            normalized = _normalized(value)
            if normalized in (None, ""):
                missing_docs.append(doc.doc_type)
            else:
                seen[normalized].append(doc.doc_type)

        if missing_docs:
            issues.append(
                {
                    "field": field,
                    "level": "WARNING",
                    "message": f"Missing field in: {', '.join(sorted(missing_docs))}",
                    "values": {d.doc_type: str(getattr(d, field) or "") for d in documents},
                }
            )
            if status == "VALID":
                status = "WARNING"

        values = [str(k) for k in seen.keys()]
        is_mismatch = len(seen.keys()) > 1
        if rule["rule"] == "must_be_equal" and "tolerance" in rule and values:
            try:
                nums = [float(v) for v in values]
                is_mismatch = (max(nums) - min(nums)) > float(rule["tolerance"])
            except ValueError:
                is_mismatch = len(seen.keys()) > 1
        elif rule["rule"] == "fuzzy_equal" and values:
            is_mismatch = not _fuzzy_consistent(values, int(rule.get("threshold", 90)))

        if is_mismatch:
            issues.append(
                {
                    "field": field,
                    "level": rule.get("severity", "ERROR"),
                    "message": "Different values across documents",
                    "values": {d.doc_type: str(getattr(d, field) or "") for d in documents},
                }
            )
            status = "INCONSISTENT"

    # Group checks by TC (transport unit).
    for doc in documents:
        tc = (doc.transport_unit_number or "").strip() or "TC_INCONNU"
        if tc not in checks_by_tc:
            checks_by_tc[tc] = {}
        for field in fields_for_transport:
            value = getattr(doc, field, None)
            checks_by_tc[tc][f"{doc.doc_type}.{field}"] = "OK" if value not in (None, "") else "MANQUANT"

    return {
        "status": status,
        "issues": issues,
        "checks_by_document": checks_by_document,
        "checks_by_tc": checks_by_tc,
    }
