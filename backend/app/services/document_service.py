import os
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Document


ALLOWED_DOC_TYPES = {"CC", "INVOICE", "BC", "PHYTO"}
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}


def ensure_upload_dir() -> Path:
    upload_path = Path(settings.upload_dir)
    upload_path.mkdir(parents=True, exist_ok=True)
    return upload_path


def save_document_file(shipment_id: int, upload_file: UploadFile) -> str:
    root = ensure_upload_dir()
    shipment_dir = root / str(shipment_id)
    shipment_dir.mkdir(parents=True, exist_ok=True)

    extension = os.path.splitext(upload_file.filename or "")[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {extension}")
    target_name = f"{uuid.uuid4().hex}{extension}"
    target_path = shipment_dir / target_name

    with target_path.open("wb") as f:
        f.write(upload_file.file.read())
    return str(target_path)


def create_document(db: Session, shipment_id: int, doc_type: str, upload_file: UploadFile) -> Document:
    if doc_type not in ALLOWED_DOC_TYPES:
        raise ValueError(f"Invalid doc type: {doc_type}. Allowed: {sorted(ALLOWED_DOC_TYPES)}")

    file_path = save_document_file(shipment_id, upload_file)
    document = Document(
        shipment_id=shipment_id,
        doc_type=doc_type,
        filename=upload_file.filename or "unknown",
        file_path=file_path,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document
