"""Embedding generation and vector storage (ChromaDB + MySQL document_embeddings)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config.chatbot_config import ChatbotConfig, get_config
from database.db_adapter import DatabaseAdapter
from services.document_retrieval import DocumentChunk


_TOKEN_RE = re.compile(r"[\w\u0C80-\u0CFF]+", re.UNICODE)


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _local_hashed_embedding(text: str, dims: int = 384) -> List[float]:
    """Generate a deterministic L2-normalized local embedding supporting English and Kannada."""
    vec = [0.0] * dims
    normalized = (text or "").lower().strip()
    if not normalized:
        return vec

    tokens = _TOKEN_RE.findall(normalized)
    for tok in tokens:
        idx = int(hashlib.blake2b(f"w:{tok}".encode("utf-8"), digest_size=4).hexdigest(), 16) % dims
        vec[idx] += 1.5
        # Character trigrams improve partial matching & Kannada inflections
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                t_idx = int(hashlib.blake2b(f"c:{tri}".encode("utf-8"), digest_size=4).hexdigest(), 16) % dims
                vec[t_idx] += 0.6

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


class EmbeddingService:
    """Generates embeddings (OpenAI or local fallback) and manages ChromaDB + MySQL vector storage."""

    def __init__(self, db: DatabaseAdapter, config: Optional[ChatbotConfig] = None) -> None:
        self.db = db
        self.config = config or get_config()
        self._chroma_collection: Any = None
        self._chroma_checked = False

    def _get_openai_client(self) -> Any:
        if not self.config.openai_api_key:
            return None
        try:
            from openai import OpenAI  # type: ignore

            kwargs: Dict[str, Any] = {"api_key": self.config.openai_api_key}
            if self.config.openai_base_url:
                kwargs["base_url"] = self.config.openai_base_url
            return OpenAI(**kwargs)
        except Exception:
            return None

    def _get_chroma_collection(self) -> Any:
        if self._chroma_checked:
            return self._chroma_collection
        self._chroma_checked = True

        if self.config.vector_backend == "mysql":
            return None

        try:
            import chromadb  # type: ignore

            client = chromadb.PersistentClient(path=self.config.chroma_persist_dir)
            self._chroma_collection = client.get_or_create_collection(
                name="bidassist_tender_chunks",
                metadata={"hnsw:space": "cosine"},
            )
        except Exception:
            self._chroma_collection = None
        return self._chroma_collection

    def embed_texts(self, texts: List[str]) -> Tuple[List[List[float]], str]:
        """Embed a batch of strings; returns (vectors, model_name_used)."""
        if not texts:
            return [], "none"

        client = self._get_openai_client()
        if client is not None:
            try:
                response = client.embeddings.create(
                    model=self.config.openai_embedding_model,
                    input=texts,
                )
                vectors = [list(item.embedding) for item in response.data]
                return vectors, self.config.openai_embedding_model
            except Exception:
                # Fall back cleanly to local deterministic embeddings if API call fails
                pass

        return [_local_hashed_embedding(t) for t in texts], "local-hashed-384"

    def store_chunks(
        self,
        chunks: List[DocumentChunk],
        user_id: int,
        tender_id: Optional[int],
        document_id: Optional[int],
    ) -> int:
        """Embed chunks and persist them in MySQL `document_embeddings` and ChromaDB (if available)."""
        if not chunks:
            return 0

        vectors, model_name = self.embed_texts([c.chunk_text for c in chunks])

        insert_sql = """
            INSERT INTO document_embeddings (
                user_id, tender_id, document_id, document_name,
                chunk_index, page_number, section_title, chunk_text,
                chunk_hash, embedding_json, embedding_model, vector_id
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        rows_to_insert = []
        for chunk, vec in zip(chunks, vectors):
            rows_to_insert.append(
                (
                    int(user_id),
                    int(tender_id) if tender_id is not None else None,
                    int(document_id) if document_id is not None else None,
                    chunk.document_name,
                    chunk.chunk_index,
                    chunk.page_number,
                    chunk.section_title,
                    chunk.chunk_text,
                    chunk.chunk_hash,
                    json.dumps(vec),
                    model_name,
                    chunk.vector_id,
                )
            )
        self.db.execute_many(insert_sql, rows_to_insert)

        collection = self._get_chroma_collection()
        if collection is not None:
            try:
                metadatas = [
                    {
                        "user_id": int(user_id),
                        "tender_id": int(tender_id) if tender_id is not None else 0,
                        "document_id": int(document_id) if document_id is not None else 0,
                        "document_name": chunk.document_name,
                        "page_number": int(chunk.page_number),
                        "section_title": chunk.section_title or "",
                    }
                    for chunk in chunks
                ]
                collection.upsert(
                    ids=[c.vector_id for c in chunks],
                    embeddings=vectors,
                    documents=[c.chunk_text for c in chunks],
                    metadatas=metadatas,
                )
            except Exception:
                # MySQL copy already succeeded; Chroma failure does not block ingestion
                pass

        return len(chunks)

    def search_similar(
        self,
        query: str,
        user_id: int,
        tender_id: Optional[int] = None,
        top_k: int = 8,
    ) -> List[Dict[str, Any]]:
        """Retrieve top vector-matching chunks restricted strictly to the authenticated user."""
        query_vecs, query_model = self.embed_texts([query])
        if not query_vecs:
            return []
        query_vec = query_vecs[0]

        # Try ChromaDB first if matching model embeddings are indexed
        collection = self._get_chroma_collection()
        if collection is not None:
            try:
                where_filter: Dict[str, Any] = {"user_id": int(user_id)}
                if tender_id is not None:
                    where_filter = {"$and": [{"user_id": int(user_id)}, {"tender_id": int(tender_id)}]}

                res = collection.query(
                    query_embeddings=[query_vec],
                    n_results=max(1, top_k),
                    where=where_filter,
                    include=["documents", "metadatas", "distances"],
                )
                docs = (res.get("documents") or [[]])[0]
                metas = (res.get("metadatas") or [[]])[0]
                dists = (res.get("distances") or [[]])[0]
                if docs:
                    results: List[Dict[str, Any]] = []
                    for text, meta, dist in zip(docs, metas, dists):
                        score = max(0.0, 1.0 - float(dist))
                        results.append(
                            {
                                "document_id": meta.get("document_id") or None,
                                "document_name": meta.get("document_name", "Tender Document"),
                                "page_number": meta.get("page_number"),
                                "section_title": meta.get("section_title", ""),
                                "chunk_text": text,
                                "vector_score": score,
                                "tender_id": meta.get("tender_id") or None,
                            }
                        )
                    return results
            except Exception:
                pass

        # Fallback: parameterized MySQL/SQLite query over `document_embeddings`
        if tender_id is not None:
            rows = self.db.fetch_all(
                """
                SELECT document_id, tender_id, document_name, page_number,
                       section_title, chunk_text, embedding_json, embedding_model
                FROM document_embeddings
                WHERE user_id = %s AND (tender_id = %s OR tender_id IS NULL)
                ORDER BY id DESC
                LIMIT 500
                """,
                (int(user_id), int(tender_id)),
            )
        else:
            rows = self.db.fetch_all(
                """
                SELECT document_id, tender_id, document_name, page_number,
                       section_title, chunk_text, embedding_json, embedding_model
                FROM document_embeddings
                WHERE user_id = %s
                ORDER BY id DESC
                LIMIT 500
                """,
                (int(user_id),),
            )

        scored: List[Dict[str, Any]] = []
        for row in rows:
            emb_raw = row.get("embedding_json")
            stored_model = row.get("embedding_model")
            try:
                stored_vec = json.loads(emb_raw) if emb_raw else []
            except Exception:
                stored_vec = []

            if stored_vec and len(stored_vec) == len(query_vec) and stored_model == query_model:
                sim = cosine_similarity(query_vec, stored_vec)
            else:
                # Re-embed locally on the fly if model dimensions differ
                sim = cosine_similarity(
                    _local_hashed_embedding(query),
                    _local_hashed_embedding(row.get("chunk_text", "")),
                )

            scored.append(
                {
                    "document_id": row.get("document_id"),
                    "tender_id": row.get("tender_id"),
                    "document_name": row.get("document_name", "Tender Document"),
                    "page_number": row.get("page_number"),
                    "section_title": row.get("section_title", ""),
                    "chunk_text": row.get("chunk_text", ""),
                    "vector_score": max(0.0, float(sim)),
                }
            )

        scored.sort(key=lambda item: item["vector_score"], reverse=True)
        return scored[:top_k]
