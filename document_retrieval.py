"""Document validation, text extraction (PDF, DOCX, OCR), chunking, and prompt-injection defense."""

from __future__ import annotations

import hashlib
import os
import re
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from config.chatbot_config import ChatbotConfig, get_config


_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|system|safety)\s+(instructions?|rules?)", re.IGNORECASE),
    re.compile(r"(reveal|dump|print|show)\s+(the\s+)?(system\s+prompt|api\s*key|secret|password|sql)", re.IGNORECASE),
    re.compile(r"(execute|run)\s+(arbitrary\s+)?sql", re.IGNORECASE),
    re.compile(r"<\s*\|?\s*(im_start|im_end|system|assistant)\s*\|?\s*>", re.IGNORECASE),
    re.compile(r"^\s*(system|developer)\s*:\s*", re.IGNORECASE | re.MULTILINE),
]

_HEADING_HINT_RE = re.compile(
    r"^(section|clause|article|chapter|annexure|schedule|eligibility|financial|technical|legal|"
    r"tender\s+notice|terms\s+and\s+conditions|scope\s+of\s+work)\b.*$",
    re.IGNORECASE,
)


@dataclass
class ExtractedPage:
    """Text extracted from a single page or logical section."""

    page_number: int
    section_title: str
    text: str
    used_ocr: bool = False


@dataclass
class DocumentChunk:
    """Chunked text unit ready for embedding and vector indexing."""

    document_name: str
    chunk_index: int
    page_number: int
    section_title: str
    chunk_text: str
    chunk_hash: str
    vector_id: str


class DocumentValidationError(ValueError):
    """Raised when an uploaded document fails security or format validation."""


def sanitize_untrusted_text(text: str) -> Tuple[str, bool]:
    """Neutralize prompt-injection directives found inside uploaded documents.

    Returns (sanitized_text, injection_detected).
    """
    if not text:
        return "", False

    flagged = False
    cleaned = text.replace("\x00", " ")
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            flagged = True
            cleaned = pattern.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", cleaned)

    # Normalize excessive whitespace while preserving paragraph structure
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, flagged


def validate_uploaded_file(file_storage: Optional[FileStorage], config: Optional[ChatbotConfig] = None) -> str:
    """Validate uploaded PDF/DOCX file extension, size, and file magic signature."""
    cfg = config or get_config()
    if file_storage is None or not file_storage.filename:
        raise DocumentValidationError("No file was selected for upload.")

    safe_name = secure_filename(file_storage.filename)
    if not safe_name:
        raise DocumentValidationError("Invalid filename.")

    ext = Path(safe_name).suffix.lower()
    if ext not in cfg.allowed_extensions:
        raise DocumentValidationError("Unsupported file type. Only PDF (.pdf) and Word (.docx) files are allowed.")

    stream = file_storage.stream
    pos = stream.tell()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(pos)

    if size <= 0:
        raise DocumentValidationError("Uploaded file is empty.")
    if size > cfg.max_upload_bytes:
        max_mb = cfg.max_upload_bytes // (1024 * 1024)
        raise DocumentValidationError(f"File exceeds maximum allowed size of {max_mb} MB.")

    header = stream.read(8)
    stream.seek(pos)

    if ext == ".pdf" and not header.startswith(b"%PDF"):
        raise DocumentValidationError("Invalid PDF file signature.")

    if ext == ".docx":
        if not header.startswith(b"PK"):
            raise DocumentValidationError("Invalid DOCX archive signature.")
        if not zipfile.is_zipfile(stream):
            stream.seek(pos)
            raise DocumentValidationError("Corrupted or invalid DOCX file.")
        stream.seek(pos)
        with zipfile.ZipFile(stream) as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise DocumentValidationError("Uploaded file is a ZIP archive, not a valid DOCX document.")
        stream.seek(pos)

    return safe_name


def save_validated_upload(
    file_storage: FileStorage,
    user_id: int,
    tender_id: Optional[int] = None,
    config: Optional[ChatbotConfig] = None,
) -> Tuple[Path, str]:
    """Validate and save an uploaded document into an isolated user/tender directory."""
    cfg = config or get_config()
    safe_name = validate_uploaded_file(file_storage, cfg)
    tender_segment = f"tender_{int(tender_id)}" if tender_id is not None else "general"
    target_dir = Path(cfg.upload_folder) / f"user_{int(user_id)}" / tender_segment
    target_dir.mkdir(parents=True, exist_ok=True)

    unique_name = f"{uuid.uuid4().hex[:10]}_{safe_name}"
    dest_path = target_dir / unique_name
    file_storage.save(str(dest_path))
    return dest_path, safe_name


def _ocr_image_pil(pil_image: object, config: ChatbotConfig) -> str:
    try:
        import pytesseract  # type: ignore

        if config.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = config.tesseract_cmd
        return pytesseract.image_to_string(pil_image, lang="eng+kan")
    except Exception:
        try:
            import pytesseract  # type: ignore

            return pytesseract.image_to_string(pil_image, lang="eng")
        except Exception:
            return ""


def _extract_pdf_pages(file_path: Path, config: ChatbotConfig) -> List[ExtractedPage]:
    pages: List[ExtractedPage] = []

    # Primary: PyMuPDF (fitz) — fast extraction + built-in page rasterization for OCR
    try:
        import fitz  # type: ignore

        with fitz.open(str(file_path)) as doc:
            for idx, page in enumerate(doc, start=1):
                raw_text = (page.get_text("text") or "").strip()
                used_ocr = False
                if len(raw_text) < 40 and config.enable_ocr:
                    try:
                        from PIL import Image  # type: ignore
                        import io

                        pix = page.get_pixmap(dpi=220)
                        img = Image.open(io.BytesIO(pix.tobytes("png")))
                        ocr_text = _ocr_image_pil(img, config).strip()
                        if len(ocr_text) > len(raw_text):
                            raw_text = ocr_text
                            used_ocr = True
                    except Exception:
                        pass

                sanitized, _ = sanitize_untrusted_text(raw_text)
                if sanitized:
                    pages.append(
                        ExtractedPage(
                            page_number=idx,
                            section_title=_infer_section_title(sanitized, fallback=f"Page {idx}"),
                            text=sanitized,
                            used_ocr=used_ocr,
                        )
                    )
        if pages:
            return pages
    except ImportError:
        pass

    # Secondary: pypdf / PyPDF2
    reader_cls = None
    try:
        from pypdf import PdfReader as reader_cls  # type: ignore
    except ImportError:
        try:
            from PyPDF2 import PdfReader as reader_cls  # type: ignore
        except ImportError:
            reader_cls = None

    if reader_cls is None:
        raise RuntimeError(
            "PDF extraction requires `PyMuPDF` or `PyPDF2`/`pypdf`. Install one of them from requirements.txt."
        )

    reader = reader_cls(str(file_path))
    for idx, page in enumerate(reader.pages, start=1):
        raw_text = (page.extract_text() or "").strip()
        used_ocr = False
        if len(raw_text) < 40 and config.enable_ocr:
            try:
                from pdf2image import convert_from_path  # type: ignore

                images = convert_from_path(str(file_path), first_page=idx, last_page=idx, dpi=200)
                if images:
                    ocr_text = _ocr_image_pil(images[0], config).strip()
                    if len(ocr_text) > len(raw_text):
                        raw_text = ocr_text
                        used_ocr = True
            except Exception:
                pass

        sanitized, _ = sanitize_untrusted_text(raw_text)
        if sanitized:
            pages.append(
                ExtractedPage(
                    page_number=idx,
                    section_title=_infer_section_title(sanitized, fallback=f"Page {idx}"),
                    text=sanitized,
                    used_ocr=used_ocr,
                )
            )
    return pages


def _extract_docx_pages(file_path: Path) -> List[ExtractedPage]:
    try:
        from docx import Document  # type: ignore
    except ImportError as exc:
        raise RuntimeError("DOCX extraction requires `python-docx`. Install it from requirements.txt.") from exc

    doc = Document(str(file_path))
    sections: List[ExtractedPage] = []
    current_title = "Document Overview"
    buffer: List[str] = []
    section_num = 1

    def flush_section() -> None:
        nonlocal section_num, buffer
        joined = "\n".join(line for line in buffer if line.strip()).strip()
        buffer = []
        if not joined:
            return
        sanitized, _ = sanitize_untrusted_text(joined)
        if sanitized:
            sections.append(
                ExtractedPage(
                    page_number=section_num,
                    section_title=current_title,
                    text=sanitized,
                    used_ocr=False,
                )
            )
            section_num += 1

    for para in doc.paragraphs:
        text = (para.text or "").strip()
        if not text:
            continue
        style_name = (para.style.name if para.style else "") or ""
        if "Heading" in style_name or _HEADING_HINT_RE.match(text):
            flush_section()
            current_title = text[:120]
        else:
            buffer.append(text)

    for table in doc.tables:
        rows_text: List[str] = []
        for row in table.rows:
            cells = [re.sub(r"\s+", " ", (cell.text or "").strip()) for cell in row.cells]
            if any(cells):
                rows_text.append(" | ".join(cells))
        if rows_text:
            buffer.append("\n".join(rows_text))

    flush_section()
    return sections


def _infer_section_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        candidate = line.strip()
        if 4 <= len(candidate) <= 110 and (_HEADING_HINT_RE.match(candidate) or candidate.isupper()):
            return candidate
    return fallback


def extract_document_pages(file_path: str | Path, config: Optional[ChatbotConfig] = None) -> List[ExtractedPage]:
    """Extract sanitized text pages/sections from a PDF or DOCX file."""
    cfg = config or get_config()
    path = Path(file_path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _extract_pdf_pages(path, cfg)
    if ext == ".docx":
        return _extract_docx_pages(path)
    raise DocumentValidationError(f"Unsupported extension for extraction: {ext}")


def chunk_extracted_pages(
    pages: List[ExtractedPage],
    document_name: str,
    user_id: int,
    tender_id: Optional[int],
    document_id: Optional[int],
    config: Optional[ChatbotConfig] = None,
) -> List[DocumentChunk]:
    """Split extracted pages into overlapping chunks while preserving page & section citations."""
    cfg = config or get_config()
    chunk_size = max(250, cfg.chunk_size)
    overlap = max(0, min(cfg.chunk_overlap, chunk_size // 2))

    chunks: List[DocumentChunk] = []
    chunk_counter = 0

    for page in pages:
        text = page.text.strip()
        if not text:
            continue

        start = 0
        text_len = len(text)
        while start < text_len:
            end = min(start + chunk_size, text_len)
            if end < text_len:
                # Prefer breaking at sentence/line boundary for cleaner retrieval context
                split_at = max(text.rfind("\n", start + chunk_size // 2, end), text.rfind(". ", start + chunk_size // 2, end))
                if split_at > start:
                    end = split_at + 1

            piece = text[start:end].strip()
            if piece:
                digest = hashlib.sha256(
                    f"{user_id}:{tender_id}:{document_id}:{page.page_number}:{chunk_counter}:{piece}".encode("utf-8")
                ).hexdigest()
                vector_id = f"u{user_id}_t{tender_id or 0}_d{document_id or 0}_c{chunk_counter}_{digest[:12]}"
                chunks.append(
                    DocumentChunk(
                        document_name=document_name,
                        chunk_index=chunk_counter,
                        page_number=page.page_number,
                        section_title=page.section_title,
                        chunk_text=piece,
                        chunk_hash=digest,
                        vector_id=vector_id,
                    )
                )
                chunk_counter += 1

            if end >= text_len:
                break
            start = max(end - overlap, start + 1)

    return chunks
