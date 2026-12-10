"""Retrieval-Augmented Generation (RAG) orchestration for BidAssist AI."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.chatbot_config import ChatbotConfig, get_config
from database.db_adapter import DatabaseAdapter
from services.document_retrieval import (
    chunk_extracted_pages,
    extract_document_pages,
    sanitize_untrusted_text,
)
from services.embedding_service import EmbeddingService


_WORD_RE = re.compile(r"[a-zA-Z0-9\u0C80-\u0CFF]{2,}", re.UNICODE)
_STOPWORDS = {
    "what", "which", "where", "when", "this", "that", "these", "those", "with",
    "from", "have", "need", "does", "about", "there", "their", "your", "please",
    "explain", "tell", "tender", "document", "documents", "for", "the", "and", "are",
    "required", "require", "minimum", "many", "much", "give", "show",
}


@dataclass
class RetrievedChunk:
    """Ranked retrieved context chunk with source citation metadata."""

    document_id: Optional[int]
    tender_id: Optional[int]
    document_name: str
    page_number: Optional[int]
    section_title: str
    chunk_text: str
    relevance_score: float


def _keyword_overlap_score(query: str, text: str, section_title: str = "") -> float:
    q_terms = {w.lower() for w in _WORD_RE.findall(query) if w.lower() not in _STOPWORDS}
    if not q_terms:
        return 0.0
    combined_lower = f"{section_title} {text}".lower()
    t_tokens = {w.lower() for w in _WORD_RE.findall(combined_lower)}

    hits = 0.0
    for term in q_terms:
        if term in combined_lower:
            hits += 1.0
        elif len(term) >= 5:
            stem = term[:5]
            if any(tok.startswith(stem) for tok in t_tokens):
                hits += 0.8
    return hits / len(q_terms)


class RAGService:
    """Coordinates document ingestion, hybrid vector+keyword retrieval, and grounded context assembly."""

    def __init__(self, db: DatabaseAdapter, config: Optional[ChatbotConfig] = None) -> None:
        self.db = db
        self.config = config or get_config()
        self.embedding_service = EmbeddingService(db=db, config=self.config)

    def ingest_document(
        self,
        file_path: str | Path,
        document_name: str,
        user_id: int,
        tender_id: Optional[int] = None,
        document_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Extract text, chunk it, generate embeddings, and index for the authenticated user."""
        pages = extract_document_pages(file_path, config=self.config)
        if not pages:
            return {
                "document_name": document_name,
                "pages_extracted": 0,
                "chunks_indexed": 0,
                "ocr_pages": 0,
            }

        chunks = chunk_extracted_pages(
            pages=pages,
            document_name=document_name,
            user_id=user_id,
            tender_id=tender_id,
            document_id=document_id,
            config=self.config,
        )
        count = self.embedding_service.store_chunks(
            chunks=chunks,
            user_id=user_id,
            tender_id=tender_id,
            document_id=document_id,
        )
        return {
            "document_name": document_name,
            "pages_extracted": len(pages),
            "chunks_indexed": count,
            "ocr_pages": sum(1 for p in pages if p.used_ocr),
        }

    def retrieve_relevant_chunks(
        self,
        query: str,
        user_id: int,
        tender_id: Optional[int] = None,
        top_k: Optional[int] = None,
    ) -> List[RetrievedChunk]:
        """Retrieve and re-rank user-owned document chunks relevant to the query."""
        limit = top_k or self.config.top_k_chunks
        candidates = self.embedding_service.search_similar(
            query=query,
            user_id=user_id,
            tender_id=tender_id,
            top_k=max(limit * 3, 12),
        )
        if not candidates:
            return []

        ranked: List[RetrievedChunk] = []
        seen_excerpts = set()
        for item in candidates:
            raw_text = item.get("chunk_text", "")
            safe_text, _ = sanitize_untrusted_text(raw_text)
            if not safe_text:
                continue

            key = (item.get("document_name"), item.get("page_number"), safe_text[:120])
            if key in seen_excerpts:
                continue
            seen_excerpts.add(key)

            vec_score = float(item.get("vector_score", 0.0))
            section_title = str(item.get("section_title") or "")
            kw_score = _keyword_overlap_score(query, safe_text, section_title=section_title)
            combined = round(0.55 * vec_score + 0.45 * kw_score, 4)

            if combined < self.config.min_relevance_score and kw_score == 0.0:
                continue

            ranked.append(
                RetrievedChunk(
                    document_id=item.get("document_id"),
                    tender_id=item.get("tender_id"),
                    document_name=str(item.get("document_name") or "Tender Document"),
                    page_number=item.get("page_number"),
                    section_title=str(item.get("section_title") or ""),
                    chunk_text=safe_text,
                    relevance_score=combined,
                )
            )

        ranked.sort(key=lambda c: c.relevance_score, reverse=True)
        return ranked[:limit]

    def get_user_document_overview(
        self,
        user_id: int,
        tender_id: Optional[int] = None,
        limit_chunks: int = 8,
    ) -> List[RetrievedChunk]:
        """Fetch representative early chunks across user documents for summarization or clause scan."""
        if tender_id is not None:
            rows = self.db.fetch_all(
                """
                SELECT document_id, tender_id, document_name, page_number, section_title, chunk_text
                FROM document_embeddings
                WHERE user_id = %s AND (tender_id = %s OR tender_id IS NULL)
                ORDER BY chunk_index ASC, id ASC
                LIMIT %s
                """,
                (int(user_id), int(tender_id), int(limit_chunks)),
            )
        else:
            rows = self.db.fetch_all(
                """
                SELECT document_id, tender_id, document_name, page_number, section_title, chunk_text
                FROM document_embeddings
                WHERE user_id = %s
                ORDER BY id DESC
                LIMIT %s
                """,
                (int(user_id), int(limit_chunks)),
            )

        return [
            RetrievedChunk(
                document_id=r.get("document_id"),
                tender_id=r.get("tender_id"),
                document_name=str(r.get("document_name") or "Tender Document"),
                page_number=r.get("page_number"),
                section_title=str(r.get("section_title") or ""),
                chunk_text=sanitize_untrusted_text(r.get("chunk_text") or "")[0],
                relevance_score=1.0,
            )
            for r in rows
            if (r.get("chunk_text") or "").strip()
        ]

    @staticmethod
    def build_untrusted_context_block(chunks: List[RetrievedChunk]) -> str:
        """Format retrieved chunks inside clear delimiters so the LLM treats them strictly as data."""
        if not chunks:
            return "<tender_document_context>\nNO_MATCHING_CHUNKS\n</tender_document_context>"

        parts = ["<tender_document_context>"]
        for idx, c in enumerate(chunks, start=1):
            page_info = f"Page {c.page_number}" if c.page_number else "Section"
            sec = f" | Section: {c.section_title}" if c.section_title else ""
            parts.append(
                f"[Source {idx}: {c.document_name} ({page_info}{sec}) | Relevance: {c.relevance_score:.2f}]\n"
                f"{c.chunk_text}"
            )
        parts.append("</tender_document_context>")
        return "\n\n".join(parts)
