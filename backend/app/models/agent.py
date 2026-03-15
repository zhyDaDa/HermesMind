from dataclasses import dataclass
from typing import Optional, List
from datetime import datetime, timezone, timedelta
from app.services.util_service import now_tz


# ===== Models =====
@dataclass
class AgentTool:
    name: str
    description: str
    usage: str
    # executor_key 用于在 AgentService 中找到具体实现
    executor_key: Optional[str] = None


@dataclass
class AgentTask:
    """Represents a scheduled agent task."""

    user_id: str
    prompt: str
    run_at: float  # epoch seconds
    task_id: Optional[str] = None
    status: str = "pending"  # pending | running | done | failed


# ===== Agent Tools =====
TOOLS: List[AgentTool] = [
    AgentTool(
        name="get_current_time",
        description="获取当前时间（本地时区，东八区）。",
        usage="调用后返回人类可读的时间字符串",
        executor_key="get_current_time",
    ),
    # AgentTool(
    #     name="send_text_message",
    #     description="按当前消息平台发送文本消息（请不要使用markdown格式）。",
    #     usage="参数: content",
    #     executor_key="send_text_message",
    # ),
    AgentTool(
        name="create_scheduled_task",
        description="创建一个新的定时任务。年月日时分确定执行时间，AI自己生成待执行的prompt。",
        usage="参数: prompt, year, month, day, hour, minute",
        executor_key="create_scheduled_task",
    ),
    AgentTool(
        name="list_scheduled_tasks",
        description="列出所有存在的定时任务。",
        usage="无参数",
        executor_key="list_scheduled_tasks",
    ),
    AgentTool(
        name="delete_scheduled_task",
        description="删除指定的定时任务。",
        usage="参数: task_id",
        executor_key="delete_scheduled_task",
    ),
    AgentTool(
        name="search_chat_history",
        description="按照关键词搜索聊天记录。",
        usage="参数: keyword",
        executor_key="search_chat_history",
    )
]
