"""Safe, user-scoped MySQL retrieval for tenders, bidders, requirements, and compliance results."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from config.chatbot_config import ChatbotConfig, get_config
from database.db_adapter import DatabaseAdapter, validate_identifier


class ComplianceDatabaseService:
    """Retrieves compliance, tender, bidder, and document records belonging strictly to the authenticated user."""

    def __init__(self, db: DatabaseAdapter, config: Optional[ChatbotConfig] = None) -> None:
        self.db = db
        self.config = config or get_config()

    def _table(self, logical_name: str) -> Optional[str]:
        table_name = self.config.existing_tables.get(logical_name)
        if not table_name:
            return None
        safe_name = validate_identifier(table_name)
        if not self.db.table_exists(safe_name):
            return None
        return safe_name

    def list_user_tenders(self, user_id: int) -> List[Dict[str, Any]]:
        """List tenders owned by or accessible to the authenticated user."""
        tenders_tbl = self._table("tenders")
        if not tenders_tbl:
            return []
        try:
            return self.db.fetch_all(
                f"SELECT * FROM {tenders_tbl} WHERE user_id = %s ORDER BY id DESC LIMIT 50",
                (int(user_id),),
            )
        except Exception:
            return []

    def get_tender_details(self, user_id: int, tender_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """Return a single tender record scoped to `user_id`."""
        tenders_tbl = self._table("tenders")
        if not tenders_tbl:
            return None
        try:
            if tender_id is not None:
                return self.db.fetch_one(
                    f"SELECT * FROM {tenders_tbl} WHERE id = %s AND user_id = %s",
                    (int(tender_id), int(user_id)),
                )
            return self.db.fetch_one(
                f"SELECT * FROM {tenders_tbl} WHERE user_id = %s ORDER BY id DESC LIMIT 1",
                (int(user_id),),
            )
        except Exception:
            return None

    def get_bidder_profile(self, user_id: int) -> Optional[Dict[str, Any]]:
        """Return bidder profile linked to the authenticated user."""
        bidders_tbl = self._table("bidders")
        if not bidders_tbl:
            return None
        try:
            return self.db.fetch_one(
                f"SELECT * FROM {bidders_tbl} WHERE user_id = %s ORDER BY id DESC LIMIT 1",
                (int(user_id),),
            )
        except Exception:
            return None

    def get_uploaded_documents(self, user_id: int, tender_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """List uploaded documents from the existing `uploaded_documents` table and indexed embeddings."""
        docs: List[Dict[str, Any]] = []
        docs_tbl = self._table("uploaded_documents")
        if docs_tbl:
            try:
                if tender_id is not None:
                    docs = self.db.fetch_all(
                        f"SELECT * FROM {docs_tbl} WHERE user_id = %s AND (tender_id = %s OR tender_id IS NULL) ORDER BY id DESC",
                        (int(user_id), int(tender_id)),
                    )
                else:
                    docs = self.db.fetch_all(
                        f"SELECT * FROM {docs_tbl} WHERE user_id = %s ORDER BY id DESC",
                        (int(user_id),),
                    )
            except Exception:
                docs = []

        # Also surface documents indexed via chatbot upload (`document_embeddings`)
        if self.db.table_exists("document_embeddings"):
            if tender_id is not None:
                emb_docs = self.db.fetch_all(
                    """
                    SELECT document_id, tender_id, document_name, COUNT(*) AS chunk_count,
                           MAX(created_at) AS indexed_at
                    FROM document_embeddings
                    WHERE user_id = %s AND (tender_id = %s OR tender_id IS NULL)
                    GROUP BY document_id, tender_id, document_name
                    ORDER BY MAX(id) DESC
                    """,
                    (int(user_id), int(tender_id)),
                )
            else:
                emb_docs = self.db.fetch_all(
                    """
                    SELECT document_id, tender_id, document_name, COUNT(*) AS chunk_count,
                           MAX(created_at) AS indexed_at
                    FROM document_embeddings
                    WHERE user_id = %s
                    GROUP BY document_id, tender_id, document_name
                    ORDER BY MAX(id) DESC
                    """,
                    (int(user_id),),
                )

            known_names = {str(d.get("file_name") or d.get("document_name") or "") for d in docs}
            for ed in emb_docs:
                if ed.get("document_name") not in known_names:
                    docs.append(
                        {
                            "id": ed.get("document_id"),
                            "tender_id": ed.get("tender_id"),
                            "file_name": ed.get("document_name"),
                            "document_type": "Tender Document (Indexed)",
                            "verification_status": "Indexed",
                            "chunk_count": ed.get("chunk_count"),
                            "uploaded_at": ed.get("indexed_at"),
                        }
                    )
        return docs

    def get_tender_requirements(self, user_id: int, tender_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Retrieve requirements for a user-authorized tender."""
        req_tbl = self._table("tender_requirements")
        tenders_tbl = self._table("tenders")
        if not req_tbl or not tenders_tbl:
            return []
        try:
            if tender_id is not None:
                return self.db.fetch_all(
                    f"""
                    SELECT r.*
                    FROM {req_tbl} r
                    INNER JOIN {tenders_tbl} t ON r.tender_id = t.id
                    WHERE t.user_id = %s AND r.tender_id = %s
                    ORDER BY r.id ASC
                    """,
                    (int(user_id), int(tender_id)),
                )
            return self.db.fetch_all(
                f"""
                SELECT r.*
                FROM {req_tbl} r
                INNER JOIN {tenders_tbl} t ON r.tender_id = t.id
                WHERE t.user_id = %s
                ORDER BY r.id ASC
                LIMIT 100
                """,
                (int(user_id),),
            )
        except Exception:
            return []

    def get_compliance_results(self, user_id: int, tender_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Retrieve compliance verification items belonging to the authenticated user."""
        comp_tbl = self._table("compliance_results")
        if not comp_tbl:
            return []
        try:
            if tender_id is not None:
                return self.db.fetch_all(
                    f"SELECT * FROM {comp_tbl} WHERE user_id = %s AND tender_id = %s ORDER BY id ASC",
                    (int(user_id), int(tender_id)),
                )
            return self.db.fetch_all(
                f"SELECT * FROM {comp_tbl} WHERE user_id = %s ORDER BY id DESC LIMIT 100",
                (int(user_id),),
            )
        except Exception:
            return []

    def get_verification_report(self, user_id: int, tender_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """Retrieve the latest compliance verification summary report for the user."""
        rep_tbl = self._table("verification_reports")
        if not rep_tbl:
            return None
        try:
            if tender_id is not None:
                return self.db.fetch_one(
                    f"SELECT * FROM {rep_tbl} WHERE user_id = %s AND tender_id = %s ORDER BY id DESC LIMIT 1",
                    (int(user_id), int(tender_id)),
                )
            return self.db.fetch_one(
                f"SELECT * FROM {rep_tbl} WHERE user_id = %s ORDER BY id DESC LIMIT 1",
                (int(user_id),),
            )
        except Exception:
            return None

    def get_compliance_snapshot(self, user_id: int, tender_id: Optional[int] = None) -> Dict[str, Any]:
        """Collect all authorized DB context for a user & tender in one structured dictionary."""
        tender = self.get_tender_details(user_id=user_id, tender_id=tender_id)
        effective_tender_id = tender_id if tender_id is not None else (tender.get("id") if tender else None)

        bidder = self.get_bidder_profile(user_id=user_id)
        documents = self.get_uploaded_documents(user_id=user_id, tender_id=effective_tender_id)
        requirements = self.get_tender_requirements(user_id=user_id, tender_id=effective_tender_id)
        compliance_items = self.get_compliance_results(user_id=user_id, tender_id=effective_tender_id)
        report = self.get_verification_report(user_id=user_id, tender_id=effective_tender_id)

        missing_items = [
            item for item in compliance_items
            if str(item.get("status", "")).strip().lower() in {"missing", "not uploaded", "pending"}
        ]
        non_compliant_items = [
            item for item in compliance_items
            if str(item.get("status", "")).strip().lower() in {"non-compliant", "non_compliant", "failed", "rejected"}
        ]
        compliant_items = [
            item for item in compliance_items
            if str(item.get("status", "")).strip().lower() in {"compliant", "passed", "verified"}
        ]

        # Derive compliance score from verification report or item ratio if report is absent
        compliance_score: Optional[float] = None
        if report and report.get("compliance_score") is not None:
            compliance_score = float(report["compliance_score"])
        elif compliance_items:
            compliance_score = round((len(compliant_items) / len(compliance_items)) * 100.0, 1)

        return {
            "tender": tender,
            "bidder": bidder,
            "documents": documents,
            "requirements": requirements,
            "compliance_items": compliance_items,
            "missing_items": missing_items,
            "non_compliant_items": non_compliant_items,
            "compliant_items": compliant_items,
            "verification_report": report,
            "compliance_score": compliance_score,
        }
