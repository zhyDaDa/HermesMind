"""_summary_
AI对话服务

- check_balance: 查询余额
- chat: 带上下文对话
- pure_chat: 纯对话
- meditate: 生成反思记忆
"""

import os
import asyncio
import threading
from concurrent.futures import Future
import httpx
import inspect
from typing import Dict, Any, List, Optional, cast
import traceback

from dotenv import load_dotenv
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIModel
from openai import AsyncOpenAI

from app.services.db_helper import DBHelper
from app.services.agent_service import get_shared_agent_service, AgentService
from app.services.memory_service import MemoryService
from app.services.util_service import TimeUtil


class AIService:
    """单一入口的聊天服务，使用 pydantic-ai Agent 支持工具与上下文。"""

    def __init__(self, db: DBHelper, agent_service: Optional[AgentService] = None):
        load_dotenv()
        self.db = db
        self.agent_service = agent_service or get_shared_agent_service()
        self.memory_service = MemoryService(
            db, self.agent_service, llm_callable=self.pure_chat
        )

        # 回调必须返回 None，包装 chat 以丢弃返回值并捕获异常
        def _agent_default_callback(prompt: str, is_timed_task=False) -> None:
            try:
                response = self.chat(
                    prompt,
                    is_timed_task=is_timed_task,
                    raise_on_error=True,
                )
                if response:
                    self.agent_service._impl_send_text_message(response)
            except Exception as e:
                print(f"[AIService] default callback error: {e}")
            return None

        self.agent_service.set_default_callback(_agent_default_callback)

        # 注意该写法是正确的(即便有报错)
        model = OpenAIModel(
            os.getenv("AI_MODEL", "deepseek-chat"),
            base_url=os.getenv("OPENAI_API_BASE", None),
            api_key=os.getenv("OPENAI_API_KEY", None),
        )
        self.model = model
        tool_functions = self.agent_service.get_agent_tool_functions()
        self.agent = Agent(
            model=model,
            name="MyAgent",
            system_prompt=self.memory_service.get_system_prompt().content,
            tools=tool_functions,
        )

    # ===== 额度确认 =====
    async def check_balance(self) -> float | None:
        """查询主对话模型余额（deepseek）"""
        api_key = os.getenv("OPENAI_API_KEY")
        base_url_raw = os.getenv("OPENAI_API_BASE", "").strip()
        base_url = base_url_raw.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = f"{base_url}/v1"

        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    f"{base_url}/user/balance",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                resp.raise_for_status()
                data = resp.json()
                print(f"[AIService] 主模型余额查询结果: {data}")

                # 兼容多种返回格式，优先使用 balance_infos[0].total_balance
                try:
                    if isinstance(data, dict):
                        bis = (
                            data.get("balance_infos") or data.get("balanceInfos") or []
                        )
                        if isinstance(bis, list) and len(bis) > 0:
                            tb = bis[0].get("total_balance") or bis[0].get(
                                "totalBalance"
                            )
                            if tb is not None:
                                return float(tb)
                        # 回退：顶级 balance 字段
                        top_balance = data.get("balance")
                        if top_balance is not None:
                            return float(top_balance)
                except Exception as e:
                    print(f"[AIService] parse balance response failed: {e}")

                return float(-1)
        except Exception as e:
            print(f"[AIService] 主模型余额查询失败: {e}")
            return None

    async def check_embedding_balance(self) -> float | None:
        """查询 Embedding 模型余额(siliconflow)"""
        api_key = os.getenv("EMBEDDING_API_KEY")
        base_url_raw = os.getenv("EMBEDDING_API_BASE", "").strip()
        base_url = base_url_raw.rstrip("/")
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]

        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    f"{base_url}/v1/user/info",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                resp.raise_for_status()
                data = resp.json()
                print(f"[AIService] Embedding模型余额查询结果: {data}")

                # 同样的解析逻辑：优先 balance_infos[0].total_balance
                try:
                    if isinstance(data, dict):
                        data = data.get("data", data)
                        bis = data.get("totalBalance")
                        print(f"[AIService] Embedding模型余额解析结果: {bis}")
                        if bis is not None:
                            return float(bis)
                        else:
                            return -1

                except Exception as e:
                    print(f"[AIService] parse embedding balance response failed: {e}")

                return float(-1)
        except Exception as e:
            print(f"[AIService] Embedding模型余额查询失败: {e}")
            return None

    # ===== 对外唯一聊天入口 =====
    def pure_chat(self, prompt: str, raise_on_error: bool = False) -> str:
        """不带上下文和工具的纯聊天接口。"""
        print(f"[AIService] pure chat receives prompt: {prompt}")
        self._log_message("user", prompt)
        try:
            result = self.model.client.chat.completions.create(
                model=self.model.name(),
                messages=[
                    {
                        "role": "system",
                        "content": f"当前时间: {TimeUtil.get_time_str()}",
                    },
                    {"role": "user", "content": prompt},
                ],
            )
            reply_text = getattr(result, "data", None) or str(result)
        except Exception as e:
            if raise_on_error:
                raise RuntimeError(str(e)) from e
            reply_text = f"[AI错误] {e}"
            print(f"[AIService] pure chat failed: {e}")

        self._log_message("assistant", reply_text)

        return reply_text

    def chat(
        self,
        prompt: str,
        is_timed_task: bool = False,
        raise_on_error: bool = False,
        conversation_context: Optional[Dict[str, Any]] = None,
    ) -> str:
        """带上下文+工具的单一聊天接口，微信接收人取环境变量 WX_USER_ID。"""
        has_error = False
        try:
            # Use the ContextBuilder helper to build the final prompt string
            composed_prompt = self.memory_service.context_builder.get_context(
                prompt,
                is_timed_task=is_timed_task,
                conversation_context=conversation_context,
            )
            result = self._run_agent_sync(composed_prompt)
            reply_text = getattr(result, "data", None) or str(result)
        except Exception as e:
            has_error = True
            if raise_on_error:
                raise RuntimeError(str(e)) from e
            reply_text = f"[AI错误] {e}"
            print(f"[AIService] Agent run failed: {e}")

        if not is_timed_task:
            self._log_message("user", prompt)
        if not has_error:
            self._log_message("assistant", reply_text)

        # # 自动发给默认微信用户（若配置）
        # self._send_wechat_safe(None, reply_text)

        return reply_text

    def meditate(
        self, fromTime: Optional[str] = None, toTime: Optional[str] = None
    ) -> Optional[str]:
        """每日自我反思，生成新的长期记忆并写入 memory_changes。"""
        if not self.db.has_messages_today():
            print("[AIService] skip meditate: no conversation today")
            return None

        history = self.memory_service.get_today_history(limit=200)
        system_memory = self.memory_service.get_system_prompt().content
        today = TimeUtil.get_time_str()

        if fromTime and toTime:
            history = self.memory_service.get_history_since_till(
                fromTime, toTime, limit=200
            )
            today = f"{fromTime}~{toTime}"

        user_prompt = self._build_meditation_prompt(history, system_memory)

        summarizer = Agent(
            model=self.model,
            name="DailyReflection",
            system_prompt=(
                "你是负责每日0-shot自省，只输出凝练后的记忆文本。"
                "输出必须是可直接写入记忆库的一段话，语言简洁凝练，"
                "不要前后缀、不要项目符号、不要客套、不要重复日期。"
                "参考以下长期记忆和今天的对话，不要丢失篡改或凭空捏造任何细节, 注意分析性格偏好和行为风格并总结归纳为你的记忆。"
            ),
            tools=[],
        )

        try:
            result = self._run_agent_sync_generic(summarizer, user_prompt)
            reflection = getattr(result, "data", None) or str(result)
            key = f"Meditation_{today}"
            reason = "每日反思"
            self.db.add_memory_change(key, None, reflection, reason)
            print(f"[AIService] meditation stored: {key}")
            return reflection
        except Exception as e:
            print(f"[AIService] meditate failed: {e}")
            print(traceback.format_exc())
            return None

    def _build_meditation_prompt(self, history: List[Any], system_memory: str) -> str:
        def _turn_text(h: Any) -> str:
            role = getattr(h, "role", None)
            content = getattr(h, "content", None)
            if role is None and isinstance(h, dict):
                role = h.get("role", "")
            if content is None and isinstance(h, dict):
                content = h.get("content", "")
            return f"{role}: {content}"

        turns = "\n".join([_turn_text(h) for h in history]) if history else "(无对话)"
        return (
            "请基于今天的全部对话与当前长期记忆生成一段新的长期记忆。\n"
            f"当前长期记忆:\n{system_memory}\n\n"
            f"今天对话记录:\n{turns}\n\n"
        )

    # ===== 内部辅助 =====
    def _run_agent_sync(self, composed_prompt: str):
        """始终在当前线程创建事件循环执行，避免缺少事件循环。"""
        return self._run_agent_sync_generic(self.agent, composed_prompt)

    def _run_agent_sync_generic(self, agent: Agent, prompt: str):
        runtime_context = self.agent_service.get_runtime_context()
        print(
            "[AIService] 带agent的chat底层调用的prompt:\n",
            "=-" * 20,
            "\n",
            prompt,
            "\n",
            "=-" * 20,
        )
        result = agent.run(prompt)
        if inspect.isawaitable(result):
            try:
                asyncio.get_running_loop()
                return self._run_coroutine_in_thread(result, runtime_context)
            except RuntimeError:
                loop = asyncio.new_event_loop()
                try:
                    asyncio.set_event_loop(loop)
                    return loop.run_until_complete(result)
                finally:
                    loop.close()
                    asyncio.set_event_loop(None)
        return result

    def _run_coroutine_in_thread(
        self, coro, runtime_context: Optional[Dict[str, Any]] = None
    ):
        result_holder: Future = Future()

        def _runner():
            loop = asyncio.new_event_loop()
            try:
                asyncio.set_event_loop(loop)
                with self.agent_service.message_context(runtime_context):
                    result = loop.run_until_complete(coro)
                result_holder.set_result(result)
            except Exception as e:
                result_holder.set_exception(e)
            finally:
                loop.close()
                asyncio.set_event_loop(None)

        thread = threading.Thread(target=_runner, daemon=True)
        thread.start()
        return result_holder.result()

    def _load_chat_history(self, limit: int = 12) -> List[Dict[str, Any]]:
        try:
            rows = self.db.list_messages(limit=limit)
            return cast(List[Dict[str, Any]], list(reversed(rows)))  # 按时间正序
        except Exception as e:
            print(f"[AIService] load history failed: {e}")
            return []

    def _log_message(self, role: str, content: str) -> None:
        try:
            self.db.add_message(role, content)
        except Exception as e:
            print(f"[AIService] log message failed: {e}")
