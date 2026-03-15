from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from app.services.ai_service import AIService
from app.services.agent_service import AgentService, get_shared_agent_service
from app.services.db_helper import DBHelper, get_db
from app.services.chatAPI import ChatConfig, ChatMessage, ChatReplyCallback


@dataclass
class PipelineContext:
    message: ChatMessage
    config: ChatConfig = field(default_factory=ChatConfig)
    on_reply: Optional[ChatReplyCallback] = None
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    trace: list[str] = field(default_factory=list)

    db: Optional[DBHelper] = None
    agent_service: Optional[AgentService] = None
    ai_service: Optional[AIService] = None

    prompt: str = ""
    conversation_context: Dict[str, Any] = field(default_factory=dict)
    rag_preview: str = ""
    evidence_blocked: bool = False
    evidence_reason: str = ""
    clarification_question: str = ""
    reply_text: str = ""
    error: Optional[str] = None

    def get_db(self) -> DBHelper:
        if self.db is None:
            self.db = get_db()
            self.trace.append("ctx.db.created")
        return self.db

    def get_agent_service(self) -> AgentService:
        if self.agent_service is None:
            self.agent_service = get_shared_agent_service()
            self.trace.append("ctx.agent.created")
        return self.agent_service

    def get_ai_service(self) -> AIService:
        if self.ai_service is None:
            self.ai_service = AIService(self.get_db(), self.get_agent_service())
            self.trace.append("ctx.ai.created")
        return self.ai_service
