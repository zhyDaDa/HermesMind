import re
import json
import traceback
from typing import List, Dict, Callable, Optional, Any

from app.services.memory_store import MemoryStore


class MemoryWriter:
    """
    负责从对话历史中提取结构化记忆。
    """

    def __init__(
        self, store: MemoryStore, llm_callable: Optional[Callable[[str], str]] = None
    ):
        self.store = store
        self.llm_callable = llm_callable

    def extract_and_store(self, messages: List[Dict]):
        """
        messages 格式: [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]
        """
        if not self.llm_callable:
            return self._heuristic_fallback(messages)

        try:
            prompt = self._build_dialogue_aware_prompt(messages)
            resp = self.llm_callable(prompt)
            cleaned_resp = self._clean_json_string(resp)
            parsed = json.loads(cleaned_resp)

            out = []
            for cat in parsed:
                ctype = (cat.get("type") or "").strip().lower()
                items = cat.get("items") or []
                if not isinstance(items, list):
                    continue

                for it in items:
                    payload = self._ensure_payload_dict(ctype, it)
                    if not payload:
                        continue

                    self.store.put_item(
                        ctype, payload, metadata={"source": "llm_extraction"}
                    )
                    out.append({"type": ctype, "payload": payload})
            return out

        except Exception as e:
            print(f"[MemoryWriter] LLM extraction failed: {e}")
            traceback.print_exc()
            return self._heuristic_fallback(messages)

    def _ensure_payload_dict(self, ctype: str, it: Any) -> Optional[Dict]:
        """
        兼容 LLM 偶尔返回 items=["xxx", "yyy"] 或 items=[{"text":...}, ...]
        并保证有 text 字段，便于 embedding/去重/连边。
        """
        if it is None:
            return None

        if isinstance(it, str):
            payload = {"text": it.strip()}
        elif isinstance(it, dict):
            payload = dict(it)
        else:
            payload = {"text": str(it)}

        # 统一把 content 也映射到 text
        if not payload.get("text") and payload.get("content"):
            payload["text"] = str(payload.get("content"))

        # schedule 兜底：如果只有 start_time 没 text，补一句
        if ctype == "schedule" and not payload.get("text"):
            st = payload.get("start_time") or payload.get("time") or ""
            payload["text"] = f"日程：{st}".strip()

        if ctype == "schedule":
            if payload.get("ttl_hours") is None and not payload.get("expire_at"):
                payload["ttl_hours"] = "72"  # 或者读 env MEMORY_SCHEDULE_TTL_HOURS

        # 最终兜底
        if not payload.get("text"):
            return None

        payload["text"] = str(payload["text"]).strip()
        return payload

    def _clean_json_string(self, text: str) -> str:
        """去除 markdown 符号，确保 json.loads 能跑"""
        text = text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            if len(lines) >= 2:
                lines = [l for l in lines if not l.strip().startswith("```")]
                text = "\n".join(lines)
        return text

    def _build_dialogue_aware_prompt(self, messages: List[Dict]) -> str:
        dialogue_text = ""
        for m in messages:
            role = m.get("role", "unknown").capitalize()
            content = m.get("content", "")
            dialogue_text += f"{role}: {content}\n"

        instruct = (
            "你是一个专业的记忆架构师。你的任务是阅读一段“用户”与“AI助理”的对话，并从中提取需要长期保存的结构化信息。\n\n"
            "### 核心原则\n"
            "1. **只提取事实与指令**：重点关注用户的新要求、偏好、计划或传授的知识。\n"
            "2. **忽略客套话**：AI助理的回复通常是确认（如“好的我记住了”），**不需要**作为记忆保存。除非AI在回复中生成了新的分析结论或总结。\n"
            "3. **信息重写**：不要直接复制原话。请把用户的口语转化为简洁、客观的陈述句。\n"
            "   - 错误：payload: '以后叫我要叫A'\n"
            "   - 正确：payload: '用户要求被称呼为“A”'\n"
            "4. **严格JSON输出**：只返回 JSON 数组，不要任何 Markdown 标记。\n\n"
            "**必须**只输出合法的 JSON 数组，不要输出任何其他文字、思考过程、Markdown 或解释。即使没有任何可提取的内容，也输出空数组 []。\n"
            "### 强制规则（非常重要）\n"
            "A) 任何“提醒/闹钟/xx后提醒/到点提醒/定时/过一会/分钟/小时/今天下午/明天/下周/具体日期时间”等，都必须归类为 `schedule`，绝对不允许归类为 instruction/profile。\n"
            "B) 所有 schedule item 必须携带 `ttl_hours` 或 `expire_at`（二选一，必须有一个）：\n"
            "   - 如果用户说“2小时后/30分钟后/过一会”，用 ttl_hours（例如 2 小时 => ttl_hours=2；30分钟 => ttl_hours=0.5）。\n"
            "   - 如果用户给了明确时间点（如“2026-02-03 14:00/明天下午2点”），必须给 start_time，并尽量给 expire_at（建议等于 start_time 或 start_time+若干小时）。\n"
            "C) 如果用户是“长期偏好/永久规则”（如“以后都叫我A”），才归类 instruction，并且不得带 ttl_hours/expire_at。\n"
            "### 记忆类别 (Type)\n"
            "- `instruction`: 用户的明确指令、偏好、约束条件（优先级高）。\n"
            "- `schedule`: 具体的时间安排、日程、会议。\n"
            "- `skill`: 用户教给AI的方法论、步骤、技巧。\n"
            "- `profile`: 关于用户的个人事实（职业、关系、背景）。\n"
            "\n"
            "### Few-Shot 示例\n"
            "输入对话：\n"
            "User: 请你记住, 以后叫我要叫A, 你自称为B, 不需要表明你是私人助理\n"
            "Assistant: 好的A，我记住了。以后我就称呼您为A，我自称B。\n\n"
            "输出 JSON：\n"
            "[\n"
            '  {"type": "instruction", "items": [{"text": "称呼用户为“A”", "priority": 5}, {"text": "AI自称为“B”，不提及私人助理身份", "priority": 5}]}\n'
            "]\n\n"
            "输入对话：\n"
            "User: 下周三下午2点我要去上海出差，帮我记一下。\n"
            "Assistant: 好的，已为您记录下周三去上海的行程。\n\n"
            "输出 JSON：\n"
            "[\n"
            '  {"type": "schedule", "items": [{"text": "去上海出差", "start_time": "下周三 14:00"}]}\n'
            "]\n\n"
            "输入对话：\n"
            "User: 两小时后提醒我起来活动一下\n"
            "Assistant: 好的，我会在两小时后提醒你起来活动。\n\n"
            "输出 JSON：\n"
            "[\n"
            '{"type":"schedule","items":[{"text":"提醒用户起来活动一下","ttl_hours":"2"}]}\n'
            "]\n"
            "### 开始处理\n"
            f"输入对话：\n{dialogue_text}\n\n"
            "输出 JSON："
        )
        return instruct

    def _heuristic_fallback(self, messages: List[Dict]):
        out = []
        for m in messages:
            if m.get("role") != "user":
                continue

            content = m.get("content", "")
            if len(content) < 5:
                continue

            if self._looks_like_schedule(content):
                item_type = "schedule"
            elif self._looks_like_instruction(content):
                item_type = "instruction"
            elif self._looks_like_skill(content):
                item_type = "skill"
            else:
                item_type = "profile"

            payload = {"text": content}
            self.store.put_item(
                item_type, payload, metadata={"source": "writer_fallback"}
            )
            out.append({"type": item_type, "payload": payload})
        return out

    @staticmethod
    def _looks_like_schedule(text: str) -> bool:
        return bool(
            re.search(
                r"\d{1,4}[-/年]\d{1,2}[-/月]\d{1,2}|\d{1,2}:\d{2}|明天|下周", text
            )
        )

    @staticmethod
    def _looks_like_instruction(text: str) -> bool:
        return any(
            k in text
            for k in ["以后", "请", "记住", "优先", "偏好", "遵循", "不要", "必须"]
        )

    @staticmethod
    def _looks_like_skill(text: str) -> bool:
        return any(k in text for k in ["步骤", "方法", "流程", "技巧", "怎么做"])
