from typing import List, Callable, Dict, Any, Optional, TYPE_CHECKING
import inspect
import threading
import os
from contextlib import contextmanager
from datetime import timedelta, datetime

from app.services.util_service import make_datetime, now_tz, seconds_until, now_weekday
from app.models.agent import AgentTool, TOOLS as AGENT_TOOL_DEFS

if TYPE_CHECKING:
    from app.services.db_helper import DBHelper


_shared_agent_service: "AgentService | None" = None


class AgentService:
    """Agent utilities + scheduled task manager with persistence."""

    def __init__(self, db: Optional["DBHelper"] = None):
        from app.services.db_helper import get_db
        from app.services.ai_service import AIService

        self.db: "DBHelper" = db or get_db()

        self._restored_from_db = False
        self.scheduled_tasks: Dict[str, threading.Timer] = {}
        self.task_records: Dict[str, Dict[str, Any]] = {}
        self.ai_callback: Optional[Callable[[str, bool], None]] = None
        self._runtime_context = threading.local()
        self._runtime_context_fallback: Dict[str, Any] = {}
        self._runtime_context_lock = threading.Lock()
        self._platform_senders: Dict[str, Callable[[str, Dict[str, Any]], bool]] = {}
        self.max_tasks_per_message = int(os.getenv("AGENT_MAX_TASKS_PER_MESSAGE", "3"))
        self.max_pending_tasks = int(os.getenv("AGENT_MAX_PENDING_TASKS", "30"))
        self.max_schedule_days_ahead = int(
            os.getenv("AGENT_MAX_SCHEDULE_DAYS_AHEAD", "14")
        )

        self._impls: Dict[str, Callable] = {}
        self._register_default_impls()
        self._register_default_platform_senders()

        # 现在再创建 ai_service（此时所有属性都已安全存在）
        self.ai_service: AIService = AIService(self.db, self)

    def _register_default_impls(self):
        # 仅在 service 中实现具体逻辑
        self._impls["get_current_time"] = self._impl_get_current_time
        self._impls["create_scheduled_task"] = self._impl_create_scheduled_task
        self._impls["list_scheduled_tasks"] = self._impl_list_scheduled_tasks
        self._impls["delete_scheduled_task"] = self._impl_delete_scheduled_task
        self._impls["send_text_message"] = self._impl_send_text_message
        self._impls["search_chat_history"] = self._impl_search_chat_history

    # ========== Tool implementation ========== #
    def _impl_get_current_time(self) -> str:
        return now_tz().strftime("%Y-%m-%d %H:%M:%S") + (f" {now_weekday()}")

    def _impl_send_text_message(self, content: str) -> bool:
        return self._impl_send_text_message_platform(content)

    def _impl_send_text_message_platform(
        self, content: str, platform: Optional[str] = None
    ) -> bool:
        try:
            context = self.get_runtime_context()
            reply_callback = context.get("reply_callback")
            if callable(reply_callback):
                ok = bool(reply_callback(content))
                if ok:
                    context["tool_sent_message"] = True
                    self.set_runtime_context(context)
                return ok
            target_platform = (platform or context.get("platform") or "wechat").lower()
            sender = self._platform_senders.get(target_platform)
            if sender is None:
                print(
                    f"[AgentService] no sender registered for platform: {target_platform}"
                )
                return False
            ok = bool(sender(content, context))
            if ok:
                context["tool_sent_message"] = True
                self.set_runtime_context(context)
            return ok
        except Exception as e:
            print(f"[AgentService] send_text_message failed: {e}")
            return False

    def _impl_create_scheduled_task(
        self, prompt: str, year: int, month: int, day: int, hour: int, minute: int
    ) -> dict:
        # 保持现有 schedule/persist 流程
        context = self.get_runtime_context()
        platform = context.get("platform") or "wechat"
        sender_id = context.get("sender_id")
        created_count = int(context.get("created_task_count") or 0)
        if created_count >= self.max_tasks_per_message:
            return {
                "status": "rejected",
                "reason": "too_many_tasks_in_one_message",
                "message": f"单次回复最多只能创建 {self.max_tasks_per_message} 个计划任务",
            }

        pending_count = self._count_unfinished_tasks()
        if pending_count >= self.max_pending_tasks:
            return {
                "status": "rejected",
                "reason": "too_many_pending_tasks",
                "message": f"当前未完成任务过多（{pending_count}），请先清理后再创建",
            }

        try:
            run_at = make_datetime(year, month, day, hour, minute)
            now = now_tz()
            delta_seconds = (run_at - now).total_seconds()
            if delta_seconds > self.max_schedule_days_ahead * 24 * 3600:
                return {
                    "status": "rejected",
                    "reason": "too_far_in_future",
                    "message": f"任务时间超过允许范围（最多 {self.max_schedule_days_ahead} 天）",
                }
        except Exception:
            return {
                "status": "rejected",
                "reason": "invalid_datetime",
                "message": "任务时间参数无效",
            }

        return self.create_task(
            prompt,
            year,
            month,
            day,
            hour,
            minute,
            self.ai_callback,
            platform=platform,
            sender_id=sender_id,
        )

    def _count_unfinished_tasks(self) -> int:
        try:
            rows = self.db.list_tasks()
            unfinished = [
                r
                for r in rows
                if str(r.get("status") or "").lower() in {"pending", "scheduled"}
            ]
            return len(unfinished)
        except Exception as e:
            print(f"[AgentService] count_unfinished_tasks failed: {e}")
            return 0

    def _impl_list_scheduled_tasks(self) -> List[Dict[str, Any]]:
        """返回当前持久化/调度的任务列表。"""
        try:
            return self.list_tasks()
        except Exception as e:
            print(f"[AgentService] list_scheduled_tasks failed: {e}")
            return []

    def _impl_delete_scheduled_task(self, task_id: str) -> bool:
        """删除指定任务，返回是否成功（True 表示至少删除 1 条）。"""
        try:
            deleted = self.delete_tasks([task_id])
            return deleted > 0
        except Exception as e:
            print(f"[AgentService] delete_scheduled_task failed: {e}")
            return False

    def _impl_search_chat_history(self, keyword: str) -> List[Dict[str, Any]]:
        """根据关键词搜索聊天记录。"""
        try:
            return self.search_chat_records(keyword)
        except Exception as e:
            print(f"[AgentService] search_chat_history failed: {e}")
            return []

    def get_agent_tool_functions(self) -> List[Callable]:
        """返回可被 pydantic-ai Agent 使用的工具函数列表。

         为避免修改绑定方法对象（会导致 AttributeError）并保证 pydantic-ai
         能读取到参数名与类型注解，我们为每个实现动态生成一个具有相同
         签名的包装函数（不使用 *args/**kwargs）。包装函数会调用原实现
        （对于绑定方法，impl 本身已把 self 绑定），并将名称/文档/注解复制。
        """
        funcs: List[Callable] = []
        for meta in AGENT_TOOL_DEFS:
            key = meta.executor_key or meta.name
            impl = self._impls.get(key)
            if not impl:
                print(
                    f"[AgentService] Warning: No implementation for agent tool: {key}"
                )
                continue

            sig = inspect.signature(impl)
            params = ", ".join([str(p) for p in sig.parameters.values()])
            # 安全的函数名（必须是有效标识符）
            func_name = (
                meta.name
                if isinstance(meta.name, str) and meta.name.isidentifier()
                else f"tool_{key}"
            )

            # 构造调用参数列表（只取参数名，用于传给 impl）
            call_args = ", ".join([p.name for p in sig.parameters.values()])

            # 生成函数源码并在局部作用域中编译，_impl 捕获原始实现
            src = f"def {func_name}({params}):\n    return _impl({call_args})\n"
            local_ns: Dict[str, Any] = {}
            try:
                # 将原实现注入到 exec 的全局命名空间，保证 wrapper 能调用到它
                exec_globals = {"_impl": impl, "__builtins__": __builtins__}
                exec(src, exec_globals, local_ns)
                wrapper = local_ns[func_name]
            except Exception:
                # 回退到直接使用 impl（有可能是可接受的绑定调用）
                wrapper = impl

            # 复制注解与文档
            try:
                wrapper.__annotations__ = getattr(impl, "__annotations__", {})
            except Exception:
                pass
            try:
                wrapper.__doc__ = f"{meta.description}。{meta.usage}"
            except Exception:
                pass

            funcs.append(wrapper)

        return funcs

    def _register_default_platform_senders(self):
        self._platform_senders["wechat"] = self._send_via_wechat
        self._platform_senders["web"] = self._send_via_web
        self._platform_senders["qq"] = self._send_via_qq

    def register_platform_sender(
        self, platform: str, sender: Callable[[str, Dict[str, Any]], bool]
    ):
        self._platform_senders[platform.lower()] = sender

    def _send_via_wechat(self, content: str, context: Dict[str, Any]) -> bool:
        from app.services.wechat_client import WeChatClient

        client = WeChatClient()
        touser = context.get("sender_id") or context.get("touser")
        if touser:
            return client.send_text_message(content, touser=touser)
        return client.send_text_message(content)

    def _send_via_web(self, content: str, context: Dict[str, Any]) -> bool:
        from app.services.chatAPI import ChatAPI
        from app.services.push_service import PushService

        metadata = {
            "source": context.get("source") or "agent",
            "task_id": context.get("task_id"),
            "origin_prompt": context.get("origin_prompt"),
        }
        sse_ok = ChatAPI.send_platform_message(
            platform="web",
            content=content,
            source=str(context.get("source") or "agent"),
            metadata=metadata,
        )
        push_ok = False
        if str(context.get("source") or "") == "scheduled_task":
            task_id = context.get("task_id")
            push_payload = {
                "title": "MyAssistant 定时提醒",
                "body": content,
                "url": f"/chat?from=push&task_id={task_id or ''}",
                "taskId": task_id,
            }
            try:
                push_service = PushService(self.db)
                push_result = push_service.send_to_platform("web", push_payload)
                push_ok = push_result.get("success", 0) > 0
            except Exception as e:
                print(f"[AgentService] web push send failed: {e}")

        return bool(sse_ok or push_ok)

    def _send_via_qq(self, content: str, context: Dict[str, Any]) -> bool:
        from app.services.qq_service import create_qq_service_from_env

        qq_service = create_qq_service_from_env()
        openid = context.get("sender_id") or os.getenv("QQ_BOT_DEFAULT_OPENID", "")
        if not openid:
            print("[AgentService] qq sender_id(openid) missing, cannot send proactively")
            return False
        return qq_service.send_proactive_c2c_text_sync(str(openid), content)

    def get_runtime_context(self) -> Dict[str, Any]:
        context = getattr(self._runtime_context, "value", None)
        if isinstance(context, dict) and context:
            return context
        with self._runtime_context_lock:
            fallback = dict(self._runtime_context_fallback)
        if fallback:
            return fallback
        return {}

    def set_runtime_context(self, context: Optional[Dict[str, Any]]):
        self._runtime_context.value = context or {}

    @contextmanager
    def message_context(self, context: Optional[Dict[str, Any]]):
        previous = self.get_runtime_context()
        merged = {**previous, **(context or {})}
        self.set_runtime_context(merged)
        with self._runtime_context_lock:
            self._runtime_context_fallback = dict(merged)
        try:
            yield
        finally:
            self.set_runtime_context(previous)
            with self._runtime_context_lock:
                self._runtime_context_fallback = dict(previous)

    # ========== Default callback binding ========== #
    def set_default_callback(self, cb: Callable[[str, bool], None]):
        self.ai_callback = cb
        if not self._restored_from_db:
            self._restore_pending_tasks()

    # ========== Scheduling core ========== #
    def schedule_task(
        self,
        task_dict: Dict[str, Any],
        callback: Optional[Callable[[str, bool], None]] = None,
    ) -> str:
        cb = callback or self.ai_callback
        if not cb:
            print("[AgentService] No callback provided; skip scheduling")
            return ""
        try:
            now = now_tz()
            year = task_dict.get("run_year", now.year)
            month = task_dict.get("run_month", now.month)
            day = task_dict.get("run_day", now.day)
            hour = task_dict.get("run_hour", 0)
            minute = task_dict.get("run_minute", 0)
            task_prompt = task_dict.get("task_prompt", "")
            platform = str(task_dict.get("platform") or "wechat").lower()

            target_time = make_datetime(year, month, day, hour, minute)

            delay_seconds = seconds_until(target_time, now)
            if delay_seconds <= 0:
                target_time = now + timedelta(minutes=1)
                delay_seconds = seconds_until(target_time, now)

            if delay_seconds <= 0:
                print(f"[AgentService] Task time has passed, skipping: {target_time}")
                return ""

            task_id = (
                task_dict.get("task_id")
                or f"task_{int(now.timestamp())}_{id(task_dict)}"
            )

            def task_wrapper():
                try:
                    # 构造极简的、但带有完整上下文的 prompt
                    with self.message_context(
                        {
                            "platform": platform,
                            "sender_id": task_dict.get("sender_id"),
                            "origin_prompt": task_prompt,
                            "task_id": task_id,
                            "source": "scheduled_task",
                        }
                    ):
                        cb(task_prompt, True)

                    self._mark_task_done(task_id)
                    print(f"[AgentService] Scheduled task executed: {task_id}")

                except Exception as e:
                    print(f"[TimedTask] 执行失败: {e}")

            timer = threading.Timer(delay_seconds, task_wrapper)
            timer.daemon = True
            timer.start()

            record = {
                "task_id": task_id,
                "task_prompt": task_prompt,
                "platform": platform,
                "run_at": target_time.isoformat(),
                "run_year": target_time.year,
                "run_month": target_time.month,
                "run_day": target_time.day,
                "run_hour": target_time.hour,
                "run_minute": target_time.minute,
                "status": task_dict.get("status", "pending"),
            }

            self.scheduled_tasks[task_id] = timer
            self.task_records[task_id] = record
            self._persist_task(record)
            print(
                f"[AgentService] Task scheduled: {task_id}, platform={platform}, will execute in {delay_seconds:.0f} seconds at {target_time}"
            )
            return task_id

        except Exception as e:
            print(f"[AgentService] Error scheduling task: {e}")
            return ""

    # ========== Public APIs for router/tools ========== #
    def list_tasks(self) -> List[Dict[str, Any]]:
        return self.db.list_tasks()

    def create_task(
        self,
        prompt: str,
        year: int,
        month: int,
        day: int,
        hour: int,
        minute: int,
        callback: Optional[Callable[[str, bool], None]] = None,
        platform: str = "wechat",
        sender_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        task_dict = self._create_scheduled_task_dict(
            prompt, year, month, day, hour, minute, platform, sender_id=sender_id
        )
        task_id = self.schedule_task(task_dict, callback)
        if task_id:
            context = self.get_runtime_context()
            context["created_task_count"] = (
                int(context.get("created_task_count") or 0) + 1
            )
            self.set_runtime_context(context)
            task_dict["task_id"] = task_id
            self.task_records[task_id] = {
                **self.task_records.get(task_id, {}),
                **task_dict,
            }
            self._persist_task(self.task_records[task_id])
        return self.task_records.get(task_id, task_dict) or task_dict

    def update_task(
        self,
        task_id: str,
        prompt: str,
        year: int,
        month: int,
        day: int,
        hour: int,
        minute: int,
        callback: Optional[Callable[[str, bool], None]] = None,
        platform: str = "wechat",
        sender_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if task_id in self.scheduled_tasks:
            self.scheduled_tasks[task_id].cancel()
            del self.scheduled_tasks[task_id]
        task_dict = self._create_scheduled_task_dict(
            prompt, year, month, day, hour, minute, platform, sender_id=sender_id
        )
        task_dict["task_id"] = task_id
        task_dict["status"] = "pending"
        new_id = self.schedule_task(task_dict, callback)
        if new_id:
            self.task_records[task_id] = {
                **self.task_records.get(task_id, {}),
                **task_dict,
            }
            self._persist_task(self.task_records[task_id])
        return self.task_records.get(task_id, task_dict)

    def delete_tasks(self, ids: List[str]) -> int:
        for task_id in ids:
            if task_id in self.scheduled_tasks:
                self.scheduled_tasks[task_id].cancel()
                del self.scheduled_tasks[task_id]
            if task_id in self.task_records:
                del self.task_records[task_id]
        return self.db.delete_tasks(ids)

    def search_chat_records(self, keyword: str) -> List[Dict[str, Any]]:
        """根据关键词搜索聊天记录。"""
        return self.db.search_chat_records(keyword)

    # ========== Internal helpers ========== #
    def _create_scheduled_task_dict(
        self,
        prompt: str,
        year: int,
        month: int,
        day: int,
        hour: int,
        minute: int,
        platform: str,
        sender_id: Optional[str] = None,
    ) -> dict:
        return {
            "status": "scheduled",
            "task_prompt": prompt,
            "platform": platform,
            "sender_id": sender_id,
            "run_year": year,
            "run_month": month,
            "run_day": day,
            "run_hour": hour,
            "run_minute": minute,
            "message": f"任务已安排在 {year}-{month:02d}-{day:02d} {hour:02d}:{minute:02d} 执行",
        }

    def _persist_task(self, record: Dict[str, Any]):
        payload = {
            **record,
            "platform": str(record.get("platform") or "wechat").lower(),
            "sender_id": record.get("sender_id"),
            "run_at": self._parse_run_at(record.get("run_at")),
            "status": record.get("status", "pending"),
        }
        self.db.upsert_task(payload)

    def _parse_run_at(self, run_at: Any) -> datetime:
        if isinstance(run_at, datetime):
            return run_at.replace(tzinfo=None)
        if isinstance(run_at, str):
            dt = datetime.fromisoformat(run_at)
            return dt.replace(tzinfo=None)
        return now_tz().replace(tzinfo=None)

    def _mark_task_done(self, task_id: str):
        if task_id in self.task_records:
            self.task_records[task_id]["status"] = "done"
        self.db.update_task_status(task_id, "done")

    def _restore_pending_tasks(self):
        rows = self.db.list_tasks()
        for r in rows:
            status = r.get("status") or "pending"
            self.task_records[r["task_id"]] = r
            if status != "pending":
                continue
            task_dict = {
                "task_id": r["task_id"],
                "task_prompt": r["task_prompt"],
                "platform": str(r.get("platform") or "wechat").lower(),
                "sender_id": r.get("sender_id"),
                "run_year": r["run_year"],
                "run_month": r["run_month"],
                "run_day": r["run_day"],
                "run_hour": r["run_hour"],
                "run_minute": r["run_minute"],
                "status": status,
            }
            self.schedule_task(task_dict, self.ai_callback)
        self._restored_from_db = True


def get_shared_agent_service() -> "AgentService":
    global _shared_agent_service
    if _shared_agent_service is None:
        _shared_agent_service = AgentService()
    return _shared_agent_service
