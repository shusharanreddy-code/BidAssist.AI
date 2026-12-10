"""Example host Flask application demonstrating BidAssist AI integration.

To integrate BidAssist AI into your EXISTING Flask app, you only need:
    from routes.chatbot_routes import init_chatbot_module
    init_chatbot_module(app)

Run locally in demo mode (uses SQLite + seeded sample tender/compliance data) with:
    python app.py --demo
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, redirect, render_template_string, session, url_for

from config.chatbot_config import ChatbotConfig
from database.db_adapter import DatabaseAdapter
from routes.chatbot_routes import init_chatbot_module


load_dotenv()


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:
        return False


def _should_use_demo_mode(demo_mode: bool | None) -> bool:
    if demo_mode is not None:
        return demo_mode
    if "--demo" in sys.argv or os.getenv("BIDASSIST_DEMO_MODE", "").lower() == "true":
        return True
    explicit_backend = os.getenv("BIDASSIST_DB_BACKEND", "").strip().lower()
    if explicit_backend == "sqlite":
        return True
    if explicit_backend == "mysql":
        return False
    # Fall back to demo SQLite mode if MySQL isn't configured or drivers aren't installed yet
    has_mysql_driver = _has_module("mysql.connector") or _has_module("pymysql")
    has_mysql_env = bool(os.getenv("MYSQL_HOST") and os.getenv("MYSQL_DATABASE"))
    return not (has_mysql_driver and has_mysql_env)


def seed_demo_platform_data(db: DatabaseAdapter) -> None:
    """Create and seed sample platform tables ONLY for local --demo verification."""
    statements = [
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL DEFAULT 'bidder'
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bidders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            company_name TEXT NOT NULL,
            annual_turnover TEXT,
            net_worth TEXT,
            experience_years INTEGER,
            gst_number TEXT,
            pan_number TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tenders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            tender_code TEXT NOT NULL,
            title TEXT NOT NULL,
            department TEXT,
            submission_deadline TEXT,
            emd_amount TEXT,
            min_turnover TEXT,
            min_net_worth TEXT,
            experience_years INTEGER,
            status TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS uploaded_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            tender_id INTEGER,
            file_name TEXT NOT NULL,
            file_path TEXT,
            document_type TEXT,
            verification_status TEXT,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tender_requirements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tender_id INTEGER NOT NULL,
            requirement_name TEXT NOT NULL,
            category TEXT NOT NULL,
            required_value TEXT,
            is_mandatory INTEGER DEFAULT 1
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS compliance_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            tender_id INTEGER NOT NULL,
            requirement_name TEXT NOT NULL,
            category TEXT NOT NULL,
            status TEXT NOT NULL,
            remarks TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS verification_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            tender_id INTEGER NOT NULL,
            compliance_score REAL NOT NULL,
            summary TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ]
    with db.connection() as conn:
        for stmt in statements:
            conn.execute(stmt)

    existing_user = db.fetch_one("SELECT id FROM users WHERE id = %s", (1,))
    if existing_user is not None:
        return

    db.execute(
        "INSERT INTO users (id, name, email, role) VALUES (%s, %s, %s, %s)",
        (1, "Demo Contractor", "contractor@example.com", "bidder"),
    )
    db.execute(
        """
        INSERT INTO bidders (user_id, company_name, annual_turnover, net_worth, experience_years, gst_number, pan_number)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (1, "Apex Infra Solutions Pvt Ltd", "INR 8.5 Crore", "INR 2.1 Crore", 6, "29ABCDE1234F1Z5", "ABCDE1234F"),
    )
    db.execute(
        """
        INSERT INTO tenders (
            id, user_id, tender_code, title, department, submission_deadline,
            emd_amount, min_turnover, min_net_worth, experience_years, status
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            101,
            1,
            "KPWD/2026/BLR/448",
            "Smart Street Lighting & Grid Automation Upgrade",
            "Karnataka Public Works Department",
            "2026-12-28 17:00 IST",
            "INR 5,00,000",
            "INR 6.0 Crore",
            "INR 1.5 Crore",
            5,
            "Under Verification",
        ),
    )
    db.execute_many(
        "INSERT INTO uploaded_documents (user_id, tender_id, file_name, document_type, verification_status) VALUES (%s, %s, %s, %s, %s)",
        [
            (1, 101, "Audited_Balance_Sheet_FY25.pdf", "Financial", "Verified"),
            (1, 101, "GST_Registration_Certificate.pdf", "Statutory", "Verified"),
            (1, 101, "Work_Completion_Cert_2023.pdf", "Technical", "Verified"),
        ],
    )
    db.execute_many(
        "INSERT INTO tender_requirements (tender_id, requirement_name, category, required_value, is_mandatory) VALUES (%s, %s, %s, %s, %s)",
        [
            (101, "Audited Financial Statements (Last 3 Years)", "Financial", "Min Turnover INR 6.0 Crore", 1),
            (101, "EMD Bank Guarantee / DD", "Financial", "INR 5,00,000", 1),
            (101, "Prior Experience Certificate", "Technical", "5 years in electrical/grid works", 1),
            (101, "Non-Blacklisting Affidavit", "Legal", "Notarized on Rs. 100 Stamp Paper", 1),
            (101, "ISO 9001:2015 Quality Certificate", "Technical", "Valid ISO certificate", 1),
        ],
    )
    db.execute_many(
        "INSERT INTO compliance_results (user_id, tender_id, requirement_name, category, status, remarks) VALUES (%s, %s, %s, %s, %s, %s)",
        [
            (1, 101, "Audited Financial Statements (Last 3 Years)", "Financial", "Compliant", "Turnover INR 8.5 Cr exceeds INR 6.0 Cr requirement."),
            (1, 101, "Prior Experience Certificate", "Technical", "Compliant", "6 years verified vs 5 years required."),
            (1, 101, "Non-Blacklisting Affidavit", "Legal", "Missing", "Notarized non-blacklisting declaration has not been uploaded yet."),
            (1, 101, "EMD Bank Guarantee / DD", "Financial", "Non-Compliant", "Submitted receipt shows INR 4,00,000 instead of required INR 5,00,000."),
            (1, 101, "ISO 9001:2015 Quality Certificate", "Technical", "Missing", "Valid ISO 9001:2015 certificate is missing."),
        ],
    )
    db.execute(
        "INSERT INTO verification_reports (user_id, tender_id, compliance_score, summary) VALUES (%s, %s, %s, %s)",
        (1, 101, 60.0, "2 Compliant, 1 Non-Compliant (EMD shortfall), 2 Missing documents."),
    )


def create_app(demo_mode: bool | None = None) -> Flask:
    """Create and configure the Flask application with BidAssist AI integrated."""
    use_demo = _should_use_demo_mode(demo_mode)

    app = Flask(__name__)
    app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-only-change-in-production")

    cfg = ChatbotConfig()
    is_vercel = os.getenv("VERCEL") == "1"
    if use_demo:
        cfg.db_backend = "sqlite"
        base_tmp = Path("/tmp/bidassist") if is_vercel else Path(__file__).resolve().parent
        cfg.sqlite_path = str(
            (base_tmp / "demo_bidassist.db") if is_vercel else (base_tmp / "database" / "demo_bidassist.db")
        )
        if is_vercel:
            cfg.upload_folder = str(base_tmp / "uploads")
            cfg.chroma_persist_dir = str(base_tmp / "chroma_db")

    service = init_chatbot_module(app, config=cfg, auto_create_tables=True)

    if use_demo:
        seed_demo_platform_data(service.db)

        @app.route("/")
        def demo_home():
            if not session.get("user_id"):
                return redirect(url_for("demo_login"))
            return render_template_string(
                """
                <div style="font-family:sans-serif;max-width:640px;margin:60px auto;padding:24px;border:1px solid #dce6f5;border-radius:12px;">
                  <h2>AI-Powered Integrated Bid Compliance Verification Platform (Demo Host)</h2>
                  <p>Logged in as: <strong>{{ name }}</strong></p>
                  <p><a href="/chatbot" style="background:#0d6efd;color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none;">Open BidAssist AI</a></p>
                </div>
                """,
                name=session.get("user_name", "Demo Contractor"),
            )

        @app.route("/login")
        def demo_login():
            session["user_id"] = 1
            session["user_name"] = "Demo Contractor"
            session["user_role"] = "bidder"
            return redirect("/chatbot")

    return app


# Vercel / WSGI entrypoint
app = create_app()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run BidAssist AI integration host.")
    parser.add_argument("--demo", action="store_true", help="Run in local SQLite demo mode with sample tender data.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()

    if args.demo and app.extensions["bidassist"]["config"].db_backend != "sqlite":
        app = create_app(demo_mode=True)
    app.run(host=args.host, port=args.port, debug=True)
