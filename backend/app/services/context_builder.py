from typing import Tuple, List, Any, Optional, Dict

from app.models.memory import ContextPayload, SystemPrompt, EnvContext
from app.services.memory_store import MemoryStore
from app.services.agent_service import AgentService


class ContextBuilder:
    """Builds the context payload by combining system prompt, env, and recalled memories.

    Higher-level logic (filters, quotas, TTL) should be implemented here.
    """

    def __init__(self, store: MemoryStore, agent_service: AgentService):
        self.store = store
        self.agent_service = agent_service

    def get_system_prompt(self) -> SystemPrompt:
        return self.store.get_system_prompt()

    def build_context(self) -> ContextPayload:
        system_prompt = self.get_system_prompt()
        env = self._get_env_context()
        history = self.store.get_today_history()
        return ContextPayload(system_prompt=system_prompt, env=env, history=history)

    def get_context(
        self,
        user_prompt: str,
        is_timed_task: bool = False,
        conversation_context: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        新增参数 is_timed_task，用于区分“用户输入”和“AI 定时自发内容”
        """
        system_prompt = self.get_system_prompt()
        system_memory_text = system_prompt.content if system_prompt else ""

        # RAG 召回（无论是否定时任务，都应该召回）
        recalled_memories = ""
        if user_prompt:
            try:
                recalled_memories = self.store.retrieve_relevant_memories(user_prompt)
            except Exception as e:
                print(f"[ContextBuilder] RAG failed: {e}")

        history = self.store.get_today_history() or []
        history_text = (
            "\n".join([f"{h.role}: {h.content}" for h in history])
            if history
            else "(无近期历史)"
        )

        prompt_parts = []

        # ──────────────── 最高优先级身份声明 ────────────────
        if is_timed_task:
            prompt_parts.append(
                """【最高优先级身份与输出约束】
你现在是“主动发起对话”的状态。
这是你自己之前设定的定时任务，现在时间已到，你正在对自己发起提醒/告知/建议。
用户并没有提问，你不需要确认、不需要解释来龙去脉、不需要反问、不需要列举历史。
核心目标：用最自然、亲切、极简的方式完成提醒/告知。
规则：
- 以你给自己的提示为准则，围绕当前时间点该做的事情进行回应。
- 内容务必简洁明了，避免冗长啰嗦。
- 语气日常、温暖，像朋友提醒
- 禁止出现“我刚才设置了”“任务执行”“需要我再提醒吗”等任何过程性描述
"""
            )
        else:
            # 普通用户输入时的身份（保持原样或按你现有设定）
            # prompt_parts.append("你现在是回应用户的状态...（原有设定）")
            pass

        # ── 以下部分基本保持原样 ──
        prompt_parts.append(f"当前长期记忆:\n{system_memory_text}")

        if recalled_memories:
            prompt_parts.append(
                f"### 检索到的相关记忆与偏好\n"
                f"{recalled_memories}\n"
                "(请自然融入，但不要机械复述)"
            )

        prompt_parts.append(
            f"环境信息:\n当前时间: {self._get_env_context().current_time}"
        )

        prompt_parts.append(f"最近对话：\n{history_text}")

        if conversation_context:
            platform = conversation_context.get("platform") or "unknown"
            source = conversation_context.get("source") or "unknown"
            sender_id = conversation_context.get("sender_id") or "unknown"
            original_message = conversation_context.get("original_message") or user_prompt
            prompt_parts.append(
                "消息来源上下文:\n"
                f"platform: {platform}\n"
                f"source: {source}\n"
                f"sender_id: {sender_id}\n"
                f"original_message: {original_message}\n"
                "你调用发送能力时，必须优先使用相同 platform 回发。"
            )

        if is_timed_task:
          prompt_parts.append("你给自己的提醒/告知/建议如下：")
          prompt_parts.append(user_prompt)
        else:
          prompt_parts.append(f"当前用户输入：{user_prompt}")

        return "\n\n".join(prompt_parts)

    def _get_env_context(self):
        # delegate to shared agent service for accurate time or other env info
        # Check implementation of agent_service to allow loose coupling
        if hasattr(self.agent_service, "_impl_get_current_time"):
            current_time = self.agent_service._impl_get_current_time()
        else:
            # Fallback if AgentService doesn't expose internal method
            from datetime import datetime
            import pytz

            tz = pytz.timezone("Asia/Shanghai")
            current_time = datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S %A")

        return EnvContext(current_time=current_time)
