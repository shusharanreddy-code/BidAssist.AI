"""Flask Blueprint and API endpoints for BidAssist AI.

Required Endpoints:
- GET    /chatbot              -> Render BidAssist AI chat interface
- POST   /chatbot/ask          -> Ask a tender/legal/compliance question
- GET    /chatbot/history      -> Fetch conversation history and messages
- POST   /chatbot/new          -> Start a new conversation
- DELETE /chatbot/clear        -> Clear conversation history
- POST   /chatbot/upload       -> Upload & index PDF/DOCX tender documents for RAG
- GET    /chatbot/suggestions  -> Get clickable suggested questions
- GET    /chatbot/sources      -> Get uploaded documents & cited sources

Additional Helpful Endpoints:
- GET    /chatbot/conversations -> List user's conversations & tenders for sidebar
- GET    /chatbot/export        -> Download conversation history (.txt or .json)
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from flask import Blueprint, Response, current_app, jsonify, render_template, request

from config.chatbot_config import ChatbotConfig, get_config
from database.db_adapter import DatabaseAdapter, init_chatbot_tables
from services.auth_adapter import AuthenticatedUser, require_chatbot_auth
from services.chatbot_service import ChatbotService
from services.document_retrieval import DocumentValidationError, save_validated_upload


chatbot_bp = Blueprint(
    "chatbot",
    __name__,
    template_folder="../templates",
    static_folder="../static",
    static_url_path="/chatbot/static",
)


def init_chatbot_module(
    app: Any,
    config: Optional[ChatbotConfig] = None,
    connection_factory: Optional[Callable[[], Any]] = None,
    user_resolver: Optional[Callable[[], Any]] = None,
    auto_create_tables: bool = True,
) -> ChatbotService:
    """Attach BidAssist AI configuration, DB adapter, and blueprint to an existing Flask app."""
    cfg = config or get_config()
    db = DatabaseAdapter(config=cfg, connection_factory=connection_factory)
    if auto_create_tables:
        init_chatbot_tables(db)

    service = ChatbotService(db=db, config=cfg)
    app.extensions["bidassist"] = {
        "config": cfg,
        "db": db,
        "service": service,
        "user_resolver": user_resolver,
    }
    if "chatbot" not in app.blueprints:
        app.register_blueprint(chatbot_bp)
    return service


def _get_service() -> ChatbotService:
    ext = current_app.extensions.get("bidassist")
    if not ext or "service" not in ext:
        raise RuntimeError("BidAssist AI is not initialized. Call init_chatbot_module(app) at startup.")
    return ext["service"]


def _get_config() -> ChatbotConfig:
    ext = current_app.extensions.get("bidassist", {})
    return ext.get("config") or get_config()


def _parse_optional_int(value: Any) -> Optional[int]:
    if value is None or value == "" or str(value).lower() == "null":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@chatbot_bp.route("/chatbot", methods=["GET"])
@require_chatbot_auth(is_api=False)
def chatbot_page(user: AuthenticatedUser):
    """Render the BidAssist AI chatbot UI inside the existing platform."""
    service = _get_service()
    cfg = _get_config()
    tenders = service.compliance_db.list_user_tenders(user.user_id)
    selected_tender_id = _parse_optional_int(request.args.get("tender_id"))
    return render_template(
        "chatbot.html",
        user=user,
        tenders=tenders,
        selected_tender_id=selected_tender_id,
        base_template=cfg.base_template,
    )


@chatbot_bp.route("/chatbot/ask", methods=["POST"])
@require_chatbot_auth(is_api=True)
def ask_chatbot(user: AuthenticatedUser):
    """Answer a tender, legal, or bid compliance question using RAG + MySQL compliance data."""
    payload = request.get_json(silent=True) or {}
    question = (payload.get("question") or payload.get("message") or "").strip()
    if not question:
        return jsonify({"error": "Please enter a question."}), 400
    if len(question) > 3000:
        return jsonify({"error": "Question exceeds maximum length of 3000 characters."}), 400

    conversation_id = _parse_optional_int(payload.get("conversation_id"))
    tender_id = _parse_optional_int(payload.get("tender_id"))
    language = (payload.get("language") or "").strip() or None

    service = _get_service()
    try:
        result = service.ask(
            user_id=user.user_id,
            question=question,
            conversation_id=conversation_id,
            tender_id=tender_id,
            language=language,
        )
        return jsonify({"success": True, **result}), 200
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        current_app.logger.exception("BidAssist /chatbot/ask error")
        return jsonify({"error": "An internal error occurred while processing your request."}), 500


@chatbot_bp.route("/chatbot/history", methods=["GET"])
@require_chatbot_auth(is_api=True)
def get_history(user: AuthenticatedUser):
    """Return messages for the requested (or most recent) conversation owned by the user."""
    conversation_id = _parse_optional_int(request.args.get("conversation_id"))
    service = _get_service()
    data = service.get_history(user_id=user.user_id, conversation_id=conversation_id)
    return jsonify({"success": True, **data}), 200


@chatbot_bp.route("/chatbot/conversations", methods=["GET"])
@require_chatbot_auth(is_api=True)
def list_conversations(user: AuthenticatedUser):
    """Return user's conversations and accessible tenders for sidebar navigation."""
    tender_id = _parse_optional_int(request.args.get("tender_id"))
    service = _get_service()
    conversations = service.list_conversations(user_id=user.user_id, tender_id=tender_id)
    tenders = service.compliance_db.list_user_tenders(user_id=user.user_id)
    return jsonify({"success": True, "conversations": conversations, "tenders": tenders}), 200


@chatbot_bp.route("/chatbot/new", methods=["POST"])
@require_chatbot_auth(is_api=True)
def new_conversation(user: AuthenticatedUser):
    """Create a fresh conversation thread (optionally bound to a tender)."""
    payload = request.get_json(silent=True) or {}
    tender_id = _parse_optional_int(payload.get("tender_id"))
    title = (payload.get("title") or "").strip() or None
    language = (payload.get("language") or "en").strip()

    service = _get_service()
    conv = service.create_conversation(
        user_id=user.user_id,
        tender_id=tender_id,
        title=title,
        language=language,
    )
    return jsonify({"success": True, "conversation": conv}), 201


@chatbot_bp.route("/chatbot/clear", methods=["DELETE"])
@require_chatbot_auth(is_api=True)
def clear_conversation(user: AuthenticatedUser):
    """Clear a specific conversation or all conversations for the authenticated user."""
    payload = request.get_json(silent=True) or {}
    conversation_id = _parse_optional_int(
        request.args.get("conversation_id") or payload.get("conversation_id")
    )
    service = _get_service()
    cleared = service.clear_conversation(user_id=user.user_id, conversation_id=conversation_id)
    return jsonify({"success": True, "cleared": cleared}), 200


@chatbot_bp.route("/chatbot/upload", methods=["POST"])
@require_chatbot_auth(is_api=True)
def upload_tender_document(user: AuthenticatedUser):
    """Validate, extract, chunk, embed, and index a tender PDF or DOCX document for RAG."""
    cfg = _get_config()
    service = _get_service()

    file_obj = request.files.get("file") or request.files.get("document")
    tender_id = _parse_optional_int(request.form.get("tender_id"))

    try:
        saved_path, safe_name = save_validated_upload(
            file_storage=file_obj,
            user_id=user.user_id,
            tender_id=tender_id,
            config=cfg,
        )
    except DocumentValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    # Optionally record in existing uploaded_documents table if it exists and accepts standard columns
    document_id: Optional[int] = None
    docs_tbl = service.compliance_db._table("uploaded_documents")
    if docs_tbl:
        try:
            document_id = service.db.execute(
                f"""
                INSERT INTO {docs_tbl} (user_id, tender_id, file_name, file_path, document_type, verification_status)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (int(user.user_id), tender_id, safe_name, str(saved_path), "Tender Document", "Indexed"),
            )
        except Exception:
            # Existing table may have different columns; RAG still indexes cleanly using document_embeddings
            document_id = None

    try:
        stats = service.rag_service.ingest_document(
            file_path=saved_path,
            document_name=safe_name,
            user_id=user.user_id,
            tender_id=tender_id,
            document_id=document_id,
        )
        return jsonify({"success": True, "document_id": document_id, **stats}), 201
    except Exception:
        current_app.logger.exception("BidAssist /chatbot/upload ingestion error")
        return jsonify({"error": "Failed to extract and index the uploaded document."}), 500


@chatbot_bp.route("/chatbot/suggestions", methods=["GET"])
@require_chatbot_auth(is_api=True)
def get_suggestions(user: AuthenticatedUser):
    """Return clickable suggested questions for the UI."""
    tender_id = _parse_optional_int(request.args.get("tender_id"))
    language = (request.args.get("language") or "en").strip()
    service = _get_service()
    suggestions = service.get_suggestions(
        user_id=user.user_id,
        tender_id=tender_id,
        language=language,
    )
    return jsonify({"success": True, "suggestions": suggestions}), 200


@chatbot_bp.route("/chatbot/sources", methods=["GET"])
@require_chatbot_auth(is_api=True)
def get_sources(user: AuthenticatedUser):
    """Return uploaded documents and cited sources for the user's conversation/tender."""
    conversation_id = _parse_optional_int(request.args.get("conversation_id"))
    tender_id = _parse_optional_int(request.args.get("tender_id"))
    service = _get_service()
    data = service.get_sources(
        user_id=user.user_id,
        conversation_id=conversation_id,
        tender_id=tender_id,
    )
    return jsonify({"success": True, **data}), 200


@chatbot_bp.route("/chatbot/export", methods=["GET"])
@require_chatbot_auth(is_api=True)
def export_history(user: AuthenticatedUser):
    """Download a conversation transcript as .txt or .json."""
    conversation_id = _parse_optional_int(request.args.get("conversation_id"))
    if conversation_id is None:
        return jsonify({"error": "conversation_id is required."}), 400
    fmt = (request.args.get("format") or "txt").strip().lower()
    if fmt not in {"txt", "json"}:
        fmt = "txt"

    service = _get_service()
    try:
        filename, mimetype, payload = service.export_conversation(
            user_id=user.user_id,
            conversation_id=conversation_id,
            fmt=fmt,
        )
        return Response(
            payload,
            mimetype=mimetype,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
