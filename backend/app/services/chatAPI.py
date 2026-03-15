from __future__ import annotations

import asyncio
import json
import threading
import traceback
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Optional, Dict, Any, ClassVar, DefaultDict
from collections import defaultdict

from app.services.db_helper import get_db, DBHelper
from app.services.agent_service import AgentService, get_shared_agent_service
from app.services.ai_service import AIService
from app.services.memory_writer import MemoryWriter
from app.services.memory_store import MemoryStore


@dataclass
class ChatConfig:
    enable_memory_reflection: bool = True


@dataclass
class ChatMessage:
    message_type: str
    content: Optional[str] = None
    image_url: Optional[str] = None
    platform: str = "web"
    sender_id: Optional[str] = None
    sender_role: Optional[str] = None
    source: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


ChatReplyCallback = Callable[[ChatMessage], None]
PlatformDispatchCallback = Callable[[ChatMessage], bool]


class ChatAPI:
    _dispatch_lock: ClassVar[threading.Lock] = threading.Lock()
    _platform_dispatchers: ClassVar[Dict[str, PlatformDispatchCallback]] = {}
    _web_subscribers: ClassVar[DefaultDict[str, Dict[str, Any]]] = defaultdict(dict)
    _default_dispatchers_registered: ClassVar[bool] = False

    def __init__(
        self,
        db: Optional[DBHelper] = None,
        agent_service: Optional[AgentService] = None,
    ):
        self.db = db or get_db()
        self.agent_service = agent_service or get_shared_agent_service()
        self.ai_service = AIService(self.db, self.agent_service)
        self._ensure_default_dispatchers()

    @staticmethod
    def _normalize_user_reply(reply_text: str) -> str:
        text = (reply_text or "").strip()
        if not text:
            return text
        if text.startswith("（") and text.endswith("）"):
            body = text[1:-1]
            if "已设置" in body and (
                "定时" in body or "提醒" in body or "任务" in body
            ):
                return "好的"
        if text.startswith("(") and text.endswith(")"):
            body = text[1:-1]
            if "已设置" in body and (
                "定时" in body or "提醒" in body or "任务" in body
            ):
                return "好的"
        return text

    @classmethod
    def _ensure_default_dispatchers(cls):
        if cls._default_dispatchers_registered:
            return
        with cls._dispatch_lock:
            if cls._default_dispatchers_registered:
                return
            cls._platform_dispatchers["web"] = cls._dispatch_web_message
            cls._default_dispatchers_registered = True

    @classmethod
    def register_platform_dispatcher(
        cls, platform: str, callback: PlatformDispatchCallback
    ):
        with cls._dispatch_lock:
            cls._platform_dispatchers[platform.lower()] = callback

    @classmethod
    def send_platform_message(
        cls,
        platform: str,
        content: str,
        source: str = "agent",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        cls._ensure_default_dispatchers()
        message = ChatMessage(
            message_type="text",
            content=content,
            platform=(platform or "web").lower(),
            sender_role="assistant",
            source=source,
            metadata=metadata or {},
        )
        return cls.dispatch_message(message)

    @classmethod
    def dispatch_message(cls, message: ChatMessage) -> bool:
        platform = (message.platform or "web").lower()
        cls._ensure_default_dispatchers()
        dispatcher = cls._platform_dispatchers.get(platform)
        if dispatcher is None:
            print(f"[ChatAPI] no dispatcher for platform={platform}")
            return False
        try:
            return bool(dispatcher(message))
        except Exception as e:
            print(f"[ChatAPI] dispatch message failed: {e}")
            return False

    @classmethod
    def subscribe_web_events(
        cls, client_id: str, sender_id: Optional[str] = None
    ) -> asyncio.Queue:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        client_key = client_id or f"client-{uuid.uuid4().hex}"
        with cls._dispatch_lock:
            cls._web_subscribers[client_key] = {
                "queue": queue,
                "loop": loop,
                "sender_id": sender_id,
            }
        return queue

    @classmethod
    def unsubscribe_web_events(cls, client_id: str):
        with cls._dispatch_lock:
            if client_id in cls._web_subscribers:
                del cls._web_subscribers[client_id]

    @classmethod
    def format_sse_event(cls, event_name: str, data: Dict[str, Any]) -> str:
        event_id = str(data.get("event_id") or uuid.uuid4().hex)
        payload = json.dumps(data, ensure_ascii=False)
        return f"id: {event_id}\nevent: {event_name}\ndata: {payload}\n\n"

    @classmethod
    def _serialize_message(cls, message: ChatMessage) -> Dict[str, Any]:
        return {
            "event_id": uuid.uuid4().hex,
            "timestamp": int(time.time() * 1000),
            "message_type": message.message_type,
            "content": message.content,
            "image_url": message.image_url,
            "platform": message.platform,
            "sender_id": message.sender_id,
            "sender_role": message.sender_role,
            "source": message.source,
            "metadata": message.metadata or {},
        }

    @classmethod
    def _dispatch_web_message(cls, message: ChatMessage) -> bool:
        payload = cls._serialize_message(message)
        published = 0
        with cls._dispatch_lock:
            subscribers = list(cls._web_subscribers.values())
        for sub in subscribers:
            queue = sub.get("queue")
            loop = sub.get("loop")
            if queue is None or loop is None:
                continue
            sender_filter = sub.get("sender_id")
            if (
                sender_filter
                and message.sender_id
                and sender_filter != message.sender_id
            ):
                continue
            try:
                loop.call_soon_threadsafe(queue.put_nowait, payload)
                published += 1
            except Exception as e:
                print(f"[ChatAPI] publish to web subscriber failed: {e}")
        return published > 0

    def handle_message(
        self,
        message: ChatMessage,
        on_reply: Optional[ChatReplyCallback] = None,
        config: Optional[ChatConfig] = None,
    ) -> ChatMessage:
        from app.pipelines.chat_pipeline import run_chat_pipeline

        return run_chat_pipeline(
            message=message,
            config=config or ChatConfig(),
            on_reply=on_reply,
            ai_service=self.ai_service,
        )

    def _run_memory_pipeline(self, user_text: str, assistant_text: str) -> None:
        print("[MemoryPipeline] Starting background memory extraction...")
        try:
            db = get_db()
            store = MemoryStore(db)
            ai_service = AIService(db)

            def sync_llm_call(prompt: str) -> str:
                if hasattr(ai_service, "_run_agent_sync"):
                    try:
                        result = ai_service._run_agent_sync(prompt)
                        return getattr(result, "data", None) or str(result)
                    except Exception as e:
                        print(f"[MemoryPipeline] _run_agent_sync failed: {e}")
                        return ""

                return ai_service.pure_chat(prompt)

            writer = MemoryWriter(store, llm_callable=sync_llm_call)

            messages_to_analyze = [
                {"role": "user", "content": user_text},
                {"role": "assistant", "content": assistant_text},
            ]

            results = writer.extract_and_store(messages_to_analyze)
            print(f"[MemoryPipeline] Extracted {len(results)} items: {results}")

        except Exception as e:
            print(f"[MemoryPipeline] Failed: {e}")
            traceback.print_exc()
