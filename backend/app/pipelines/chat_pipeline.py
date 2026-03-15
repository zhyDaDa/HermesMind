from __future__ import annotations

import re
import threading
import traceback
from typing import Optional

from app.models.pipeline_context import PipelineContext
from app.services.chatAPI import ChatConfig, ChatMessage, ChatReplyCallback, ChatAPI
from app.services.memory_writer import MemoryWriter
from app.services.memory_store import MemoryStore


class ChatPipeline:
    """Router-facing message pipeline.

    Keep existing behavior while moving orchestration to a clear, extensible flow.
    """

    def __init__(self, context: PipelineContext):
        self.ctx = context

    def run(self) -> ChatMessage:
        self._prepare_request()
        self._evidence_gate()
        if self.ctx.evidence_blocked:
            self.ctx.reply_text = self.ctx.clarification_question
            self.ctx.trace.append("pipeline.evidence_blocked")
        else:
            self._execute_ai()
        reply = self._build_reply()
        self._emit_reply(reply)
        self._run_memory_reflection_async()
        return reply

    def _prepare_request(self) -> None:
        message = self.ctx.message
        platform = (message.platform or "web").lower()
        on_reply = self.ctx.on_reply

        def _reply_to_channel(content: str) -> bool:
            if not on_reply:
                return False
            on_reply(
                ChatMessage(
                    message_type="text",
                    content=content,
                    platform=platform,
                    sender_role="assistant",
                    source=message.source,
                )
            )
            return True

        self.ctx.conversation_context = {
            "platform": platform,
            "source": message.source,
            "sender_id": message.sender_id,
            "sender_role": message.sender_role,
            "message_type": message.message_type,
            "original_message": message.content,
            "metadata": message.metadata,
            "reply_callback": _reply_to_channel if on_reply else None,
            "request_id": self.ctx.request_id,
        }

        self.ctx.prompt = message.content or f"[非文本消息，类型: {message.message_type}]"
        self.ctx.trace.append("pipeline.request_prepared")

    def _evidence_gate(self) -> None:
        prompt = (self.ctx.prompt or "").strip()
        if not prompt:
            return
        if not self._should_gate(prompt):
            self.ctx.trace.append("pipeline.evidence_gate_skipped")
            return

        try:
            ai = self.ctx.get_ai_service()
            memory_service = getattr(ai, "memory_service", None)
            store = getattr(memory_service, "store", None)
            if store is None:
                self.ctx.trace.append("pipeline.evidence_gate_no_store")
                return

            rag_text = store.retrieve_relevant_memories(prompt)
            self.ctx.rag_preview = rag_text or ""
            max_score = self._extract_max_score(self.ctx.rag_preview)
            ambiguous = self._is_ambiguous_reference(prompt)

            if not rag_text:
                self.ctx.evidence_blocked = True
                self.ctx.evidence_reason = "no_retrieval"
            elif ambiguous and max_score < 0.78:
                self.ctx.evidence_blocked = True
                self.ctx.evidence_reason = f"ambiguous_low_score:{max_score:.3f}"

            if self.ctx.evidence_blocked:
                self.ctx.clarification_question = self._build_clarification(prompt)
                self.ctx.trace.append(f"pipeline.evidence_gate_block:{self.ctx.evidence_reason}")
            else:
                self.ctx.trace.append(f"pipeline.evidence_gate_pass:{max_score:.3f}")
        except Exception as e:
            self.ctx.trace.append(f"pipeline.evidence_gate_error:{e}")

    def _should_gate(self, prompt: str) -> bool:
        factual_patterns = [
            r"你知道.*吗",
            r"是什么",
            r"叫什么",
            r"哪家",
            r"谁是",
            r"哪个",
            r"哪一个",
        ]
        return any(re.search(p, prompt) for p in factual_patterns) or self._is_ambiguous_reference(prompt)

    @staticmethod
    def _is_ambiguous_reference(prompt: str) -> bool:
        hints = ["那个", "这件事", "那件事", "这个项目", "那个项目", "那个人", "这家公司"]
        return any(h in prompt for h in hints)

    @staticmethod
    def _extract_max_score(rag_text: str) -> float:
        if not rag_text:
            return 0.0
        vals = re.findall(r"score:\s*([0-9.]+)", rag_text)
        if not vals:
            return 0.0
        try:
            return max(float(v) for v in vals)
        except Exception:
            return 0.0

    @staticmethod
    def _build_clarification(prompt: str) -> str:
        return (
            f"我这边关于“{prompt}”的证据还不够完整，"
            "为了避免我乱猜，你可以补充下你指的是哪一件事/哪一个对象吗？"
        )

    def _execute_ai(self) -> None:
        ai = self.ctx.get_ai_service()
        agent = self.ctx.get_agent_service()
        try:
            with agent.message_context(self.ctx.conversation_context):
                self.ctx.reply_text = (
                    ai.chat(
                        self.ctx.prompt,
                        raise_on_error=True,
                        conversation_context=self.ctx.conversation_context,
                    )
                    or f'已收到你的消息: "{self.ctx.prompt}"; 但HermesMind回复了空字符串。'
                )
            self.ctx.reply_text = ChatAPI._normalize_user_reply(self.ctx.reply_text)
            self.ctx.trace.append("pipeline.ai_executed")
        except Exception as e:
            self.ctx.error = str(e)
            self.ctx.reply_text = f"[AI错误] {self.ctx.error}"
            self.ctx.trace.append("pipeline.ai_failed")

    def _build_reply(self) -> ChatMessage:
        message = self.ctx.message
        metadata = {"trace": self.ctx.trace, "request_id": self.ctx.request_id}
        if self.ctx.error:
            metadata["error"] = self.ctx.error
        if self.ctx.evidence_blocked:
            metadata["evidence_blocked"] = True
            metadata["evidence_reason"] = self.ctx.evidence_reason

        self.ctx.trace.append("pipeline.reply_built")
        return ChatMessage(
            message_type="text",
            content=self.ctx.reply_text,
            platform=(message.platform or "web").lower(),
            sender_role="assistant",
            sender_id=None,
            source=message.source,
            metadata=metadata,
        )

    def _emit_reply(self, reply: ChatMessage) -> None:
        if self.ctx.on_reply:
            self.ctx.on_reply(reply)
        self.ctx.trace.append("pipeline.reply_emitted")

    def _run_memory_reflection_async(self) -> None:
        if (
            self.ctx.error
            or self.ctx.evidence_blocked
            or not self.ctx.config.enable_memory_reflection
        ):
            self.ctx.trace.append("pipeline.memory_reflection_skipped")
            return

        memory_thread = threading.Thread(
            target=self._run_memory_pipeline,
            args=(self.ctx.prompt, self.ctx.reply_text),
            daemon=True,
        )
        memory_thread.start()
        self.ctx.trace.append("pipeline.memory_reflection_started")

    def _run_memory_pipeline(self, user_text: str, assistant_text: str) -> None:
        print("[MemoryPipeline] Starting background memory extraction...")
        try:
            ai_service = self.ctx.get_ai_service()
            memory_service = getattr(ai_service, "memory_service", None)
            store = (
                memory_service.store
                if memory_service is not None and hasattr(memory_service, "store")
                else MemoryStore(self.ctx.get_db())
            )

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


def run_chat_pipeline(
    message: ChatMessage,
    config: Optional[ChatConfig] = None,
    on_reply: Optional[ChatReplyCallback] = None,
    ai_service=None,
) -> ChatMessage:
    ctx = PipelineContext(
        message=message,
        config=config or ChatConfig(),
        on_reply=on_reply,
        ai_service=ai_service,
        db=getattr(ai_service, "db", None) if ai_service else None,
        agent_service=getattr(ai_service, "agent_service", None) if ai_service else None,
    )
    pipeline = ChatPipeline(ctx)
    return pipeline.run()
