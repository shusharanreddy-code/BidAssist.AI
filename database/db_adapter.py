"""Safe, parameterized database adapter for MySQL (production) and SQLite (local tests).

Supports:
1. Reusing an existing MySQL connection factory or SQLAlchemy engine from your Flask app.
2. Opening MySQL connections via `mysql-connector-python` or `PyMySQL` using env config.
3. Running against SQLite in local test/demo mode when `BIDASSIST_DB_BACKEND=sqlite`.
"""

from __future__ import annotations

import os
import re
import sqlite3

import certifi
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from config.chatbot_config import ChatbotConfig, get_config


_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def validate_identifier(name: str) -> str:
    """Validate SQL table/column names against strict identifier characters."""
    if not name or not _IDENTIFIER_RE.match(name):
        raise ValueError(f"Unsafe SQL identifier rejected: {name!r}")
    return name


class DatabaseAdapter:
    """Parameterized database helper supporting MySQL and SQLite."""

    def __init__(
        self,
        config: Optional[ChatbotConfig] = None,
        connection_factory: Optional[Callable[[], Any]] = None,
    ) -> None:
        self.config = config or get_config()
        self._connection_factory = connection_factory
        self._backend = self.config.db_backend

    @property
    def backend(self) -> str:
        return self._backend

    def _connect_mysql(self) -> Any:
        if self._connection_factory is not None:
            return self._connection_factory()

        try:
            import mysql.connector  # type: ignore

            return mysql.connector.connect(
                host=self.config.mysql_host,
                port=self.config.mysql_port,
                user=self.config.mysql_user,
                password=self.config.mysql_password,
                database=self.config.mysql_database,
                charset="utf8mb4",
                autocommit=False,
                ssl_ca=certifi.where(),
                ssl_verify_cert=True,
                ssl_verify_identity=True,
            )
        except ImportError:
            pass

        try:
            import pymysql  # type: ignore
            import pymysql.cursors  # type: ignore

            return pymysql.connect(
                host=self.config.mysql_host,
                port=self.config.mysql_port,
                user=self.config.mysql_user,
                password=self.config.mysql_password,
                database=self.config.mysql_database,
                charset="utf8mb4",
                cursorclass=pymysql.cursors.DictCursor,
                autocommit=False,
                ssl_ca=certifi.where(),
                ssl_verify_cert=True,
                ssl_verify_identity=True,
            )
        except ImportError as exc:
            raise RuntimeError(
                "No MySQL driver installed. Install `mysql-connector-python` or `PyMySQL`, "
                "or pass your existing Flask DB connection factory to DatabaseAdapter."
            ) from exc

    def _connect_sqlite(self) -> sqlite3.Connection:
        db_path = Path(self.config.sqlite_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def connection(self):
        """Yield a database connection with commit/rollback management."""
        conn = self._connect_sqlite() if self._backend == "sqlite" else self._connect_mysql()
        try:
            yield conn
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _prepare_query(self, sql: str) -> str:
        if self._backend == "sqlite":
            return sql.replace("%s", "?")
        return sql

    @staticmethod
    def _rows_to_dicts(cursor: Any, rows: Sequence[Any]) -> List[Dict[str, Any]]:
        if not rows:
            return []
        first = rows[0]
        if isinstance(first, dict):
            return [dict(r) for r in rows]
        if isinstance(first, sqlite3.Row):
            return [dict(r) for r in rows]
        columns = [col[0] for col in (cursor.description or [])]
        return [dict(zip(columns, row)) for row in rows]

    @staticmethod
    def _row_to_dict(cursor: Any, row: Any) -> Optional[Dict[str, Any]]:
        if row is None:
            return None
        if isinstance(row, dict):
            return dict(row)
        if isinstance(row, sqlite3.Row):
            return dict(row)
        columns = [col[0] for col in (cursor.description or [])]
        return dict(zip(columns, row))

    def _get_cursor(self, conn: Any) -> Any:
        if self._backend == "sqlite":
            return conn.cursor()
        # mysql-connector supports dictionary=True; PyMySQL uses DictCursor from connection
        try:
            return conn.cursor(dictionary=True)
        except TypeError:
            return conn.cursor()

    def fetch_one(self, sql: str, params: Tuple[Any, ...] = ()) -> Optional[Dict[str, Any]]:
        """Execute a parameterized SELECT and return one row as a dict or None."""
        prepared = self._prepare_query(sql)
        with self.connection() as conn:
            cursor = self._get_cursor(conn)
            try:
                cursor.execute(prepared, params)
                row = cursor.fetchone()
                return self._row_to_dict(cursor, row)
            finally:
                cursor.close()

    def fetch_all(self, sql: str, params: Tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
        """Execute a parameterized SELECT and return all rows as a list of dicts."""
        prepared = self._prepare_query(sql)
        with self.connection() as conn:
            cursor = self._get_cursor(conn)
            try:
                cursor.execute(prepared, params)
                rows = cursor.fetchall()
                return self._rows_to_dicts(cursor, rows)
            finally:
                cursor.close()

    def execute(self, sql: str, params: Tuple[Any, ...] = ()) -> int:
        """Execute a parameterized INSERT/UPDATE/DELETE and return lastrowid or rowcount."""
        prepared = self._prepare_query(sql)
        with self.connection() as conn:
            cursor = self._get_cursor(conn)
            try:
                cursor.execute(prepared, params)
                last_id = getattr(cursor, "lastrowid", None)
                return int(last_id) if last_id else int(getattr(cursor, "rowcount", 0) or 0)
            finally:
                cursor.close()

    def execute_many(self, sql: str, param_list: Iterable[Tuple[Any, ...]]) -> int:
        """Execute a batch parameterized statement."""
        prepared = self._prepare_query(sql)
        items = list(param_list)
        if not items:
            return 0
        with self.connection() as conn:
            cursor = self._get_cursor(conn)
            try:
                cursor.executemany(prepared, items)
                return int(getattr(cursor, "rowcount", 0) or 0)
            finally:
                cursor.close()

    def table_exists(self, table_name: str) -> bool:
        """Check whether a table exists in the connected database."""
        safe_table = validate_identifier(table_name)
        if self._backend == "sqlite":
            row = self.fetch_one(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=%s",
                (safe_table,),
            )
            return row is not None
        row = self.fetch_one(
            "SELECT TABLE_NAME FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
            (self.config.mysql_database, safe_table),
        )
        return row is not None


def init_chatbot_tables(db: DatabaseAdapter) -> None:
    """Create the four chatbot tables if they do not already exist."""
    if db.backend == "sqlite":
        statements = [
            """
            CREATE TABLE IF NOT EXISTS chatbot_conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tender_id INTEGER NULL,
                title TEXT NOT NULL DEFAULT 'New BidAssist Conversation',
                language TEXT NOT NULL DEFAULT 'en',
                is_cleared INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS chatbot_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'en',
                intent TEXT NULL,
                compliance_status TEXT NULL,
                is_error INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (conversation_id) REFERENCES chatbot_conversations(id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS document_embeddings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tender_id INTEGER NULL,
                document_id INTEGER NULL,
                document_name TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                page_number INTEGER NULL,
                section_title TEXT NULL,
                chunk_text TEXT NOT NULL,
                chunk_hash TEXT NOT NULL,
                embedding_json TEXT NULL,
                embedding_model TEXT NOT NULL DEFAULT 'local-tfidf',
                vector_id TEXT NOT NULL UNIQUE,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS chatbot_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER NOT NULL,
                conversation_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                tender_id INTEGER NULL,
                document_id INTEGER NULL,
                document_name TEXT NOT NULL,
                page_number INTEGER NULL,
                section_title TEXT NULL,
                excerpt TEXT NULL,
                relevance_score REAL NOT NULL DEFAULT 0.0,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (message_id) REFERENCES chatbot_messages(id) ON DELETE CASCADE,
                FOREIGN KEY (conversation_id) REFERENCES chatbot_conversations(id) ON DELETE CASCADE
            )
            """,
        ]
        with db.connection() as conn:
            for stmt in statements:
                conn.execute(stmt)
        return

    schema_path = Path(__file__).resolve().parent / "chatbot_schema.sql"
    raw_sql = schema_path.read_text(encoding="utf-8")
    # Strip full-line SQL comments before splitting statements
    cleaned_lines = [line for line in raw_sql.splitlines() if not line.strip().startswith("--")]
    statements = [s.strip() for s in "\n".join(cleaned_lines).split(";") if s.strip()]
    with db.connection() as conn:
        cursor = conn.cursor()
        try:
            for stmt in statements:
                cursor.execute(stmt)
        finally:
            cursor.close()
