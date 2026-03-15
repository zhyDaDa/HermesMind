import os
import re
from datetime import datetime, timezone, timedelta
from typing import List, Optional

import os
import re
from datetime import datetime
from typing import List

from app.models.memory import (
    SystemPrompt,
    EnvContext,
    ConversationTurn,
    ContextPayload,
)
from app.services.db_helper import DBHelper
from app.services.agent_service import AgentService, get_shared_agent_service
from app.services.util_service import get_tz_offset_str

from app.services.memory_store import MemoryStore
from app.services.memory_writer import MemoryWriter
from app.services.memory_refiner import MemoryRefiner
from app.services.context_builder import ContextBuilder


class MemoryService:
    """Compatibility wrapper that composes the new memory subsystems.

    This keeps existing callers working while the implementation is split into
    `MemoryWriter`, `MemoryStore` and `ContextBuilder`.
    """

    def __init__(self, db: DBHelper, agent_service: AgentService, llm_callable=None):
        self.db = db
        self.agent_service = agent_service
        # core subsystems
        self.store = MemoryStore(db)
        # pass llm callable (e.g. AIService.pure_chat) if provided
        self.writer = MemoryWriter(self.store, llm_callable=llm_callable)
        self.refiner = MemoryRefiner(self.store, llm_callable=llm_callable)
        self.context_builder = ContextBuilder(self.store, agent_service)

    # --- System prompt management (delegate to DB) ---
    def get_system_prompt(self) -> SystemPrompt:
        return self.context_builder.get_system_prompt()

    def set_system_prompt(self, content: str):
        # Persist as a memory change entry
        self.store.set_system_prompt(content)

    # --- Env info ---
    def get_env_context(self) -> EnvContext:
        current_time = get_shared_agent_service()._impl_get_current_time()
        return EnvContext(current_time=current_time)

    # --- History (today) ---
    def get_today_history(self, limit: int = 50) -> List[ConversationTurn]:
        return self.store.get_today_history(limit=limit)

    def get_history_since_till(
        self, fromTime: str, toTime: str, limit: int = 50
    ) -> List[ConversationTurn]:
        return self.store.get_history_since_till(fromTime, toTime, limit=limit)

    # --- Build context payload ---
    def build_context(self) -> ContextPayload:
        return self.context_builder.build_context()

    @staticmethod
    def _collapse_ws(text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip()
