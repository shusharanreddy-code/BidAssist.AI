"""Centralized configuration for the BidAssist AI integrated module.

All secrets (OpenAI API keys, MySQL credentials, Flask secret key) are loaded
from environment variables. Existing platform table/column mappings can be
customized here without modifying service logic.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Set


BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass
class ChatbotConfig:
    """Configuration container for BidAssist AI."""

    # --- OpenAI / LLM Configuration ---
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip())
    openai_base_url: str = field(default_factory=lambda: os.getenv("OPENAI_BASE_URL", "").strip())
    openai_chat_model: str = field(default_factory=lambda: os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini").strip())
    openai_embedding_model: str = field(
        default_factory=lambda: os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small").strip()
    )
    llm_temperature: float = field(default_factory=lambda: float(os.getenv("BIDASSIST_LLM_TEMPERATURE", "0.1")))
    llm_max_tokens: int = field(default_factory=lambda: int(os.getenv("BIDASSIST_LLM_MAX_TOKENS", "1100")))

    # --- MySQL Database Configuration ---
    db_backend: str = field(default_factory=lambda: os.getenv("BIDASSIST_DB_BACKEND", "mysql").strip().lower())
    mysql_host: str = field(default_factory=lambda: os.getenv("MYSQL_HOST", "localhost").strip())
    mysql_port: int = field(default_factory=lambda: int(os.getenv("MYSQL_PORT", "3306")))
    mysql_user: str = field(default_factory=lambda: os.getenv("MYSQL_USER", "root").strip())
    mysql_password: str = field(default_factory=lambda: os.getenv("MYSQL_PASSWORD", ""))
    mysql_database: str = field(default_factory=lambda: os.getenv("MYSQL_DATABASE", "bid_compliance_db").strip())
    sqlite_path: str = field(
        default_factory=lambda: os.getenv(
            "BIDASSIST_SQLITE_PATH", str(BASE_DIR / "database" / "bidassist_local.db")
        )
    )

    # --- Vector Store & RAG Configuration ---
    vector_backend: str = field(default_factory=lambda: os.getenv("BIDASSIST_VECTOR_BACKEND", "auto").strip().lower())
    chroma_persist_dir: str = field(
        default_factory=lambda: os.getenv("CHROMA_PERSIST_DIR", str(BASE_DIR / "storage" / "chroma_db"))
    )
    upload_folder: str = field(
        default_factory=lambda: os.getenv("BIDASSIST_UPLOAD_FOLDER", str(BASE_DIR / "storage" / "uploads"))
    )
    max_upload_bytes: int = field(
        default_factory=lambda: int(os.getenv("BIDASSIST_MAX_UPLOAD_MB", "15")) * 1024 * 1024
    )
    allowed_extensions: Set[str] = field(default_factory=lambda: {".pdf", ".docx"})
    chunk_size: int = field(default_factory=lambda: int(os.getenv("BIDASSIST_CHUNK_SIZE", "900")))
    chunk_overlap: int = field(default_factory=lambda: int(os.getenv("BIDASSIST_CHUNK_OVERLAP", "150")))
    top_k_chunks: int = field(default_factory=lambda: int(os.getenv("BIDASSIST_TOP_K", "5")))
    min_relevance_score: float = field(default_factory=lambda: float(os.getenv("BIDASSIST_MIN_SCORE", "0.18")))

    # --- OCR / Tesseract Configuration ---
    tesseract_cmd: str = field(default_factory=lambda: os.getenv("TESSERACT_CMD", "").strip())
    enable_ocr: bool = field(default_factory=lambda: os.getenv("BIDASSIST_ENABLE_OCR", "true").lower() == "true")

    # --- Auth & Template Integration ---
    session_user_id_key: str = field(default_factory=lambda: os.getenv("BIDASSIST_SESSION_USER_KEY", "user_id"))
    session_user_name_key: str = field(default_factory=lambda: os.getenv("BIDASSIST_SESSION_NAME_KEY", "user_name"))
    session_user_role_key: str = field(default_factory=lambda: os.getenv("BIDASSIST_SESSION_ROLE_KEY", "user_role"))
    login_url: str = field(default_factory=lambda: os.getenv("BIDASSIST_LOGIN_URL", "/login"))
    base_template: str = field(default_factory=lambda: os.getenv("BIDASSIST_BASE_TEMPLATE", ""))

    # --- Existing Platform Table Mapping (customize to match your existing MySQL schema) ---
    existing_tables: Dict[str, str] = field(
        default_factory=lambda: {
            "users": os.getenv("TABLE_USERS", "users"),
            "bidders": os.getenv("TABLE_BIDDERS", "bidders"),
            "tenders": os.getenv("TABLE_TENDERS", "tenders"),
            "uploaded_documents": os.getenv("TABLE_UPLOADED_DOCUMENTS", "uploaded_documents"),
            "tender_requirements": os.getenv("TABLE_TENDER_REQUIREMENTS", "tender_requirements"),
            "compliance_results": os.getenv("TABLE_COMPLIANCE_RESULTS", "compliance_results"),
            "verification_reports": os.getenv("TABLE_VERIFICATION_REPORTS", "verification_reports"),
        }
    )


def get_config() -> ChatbotConfig:
    """Create a fresh ChatbotConfig instance reading current environment variables."""
    return ChatbotConfig()
