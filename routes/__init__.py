"""Flask Blueprint routes package for BidAssist AI."""

from .chatbot_routes import chatbot_bp, init_chatbot_module

__all__ = ["chatbot_bp", "init_chatbot_module"]
