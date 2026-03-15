from dataclasses import dataclass
from typing import List, Dict, Any


@dataclass
class SystemPrompt:
    content: str


@dataclass
class EnvContext:
    current_time: str
    location: str = ""
    weather: str = ""


@dataclass
class ConversationTurn:
    role: str
    content: str


@dataclass
class ContextPayload:
    system_prompt: SystemPrompt
    env: EnvContext
    history: List[ConversationTurn]

    def to_messages(self) -> List[Dict[str, Any]]:
        """Convert to a list of message dicts for LLM consumption."""
        msgs: List[Dict[str, Any]] = []
        # System prompt placed first with highest priority
        msgs.append({"role": "system", "content": self.system_prompt.content})
        msgs.append({"role": "system", "content": f"当前时间: {self.env.current_time}"})
        if self.env.location:
            msgs.append({"role": "system", "content": f"位置: {self.env.location}"})
        if self.env.weather:
            msgs.append({"role": "system", "content": f"天气: {self.env.weather}"})
        # 历史对话放在后面，确保system prompt优先级更高
        for turn in self.history:
            msgs.append({"role": turn.role, "content": turn.content})
        return msgs
