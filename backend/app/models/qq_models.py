from __future__ import annotations

from typing import Any, Optional, Dict
from pydantic import BaseModel


class QQPayload(BaseModel):
    id: Optional[str] = None
    op: int
    d: Any = None
    s: Optional[int] = None
    t: Optional[str] = None


class QQValidationData(BaseModel):
    plain_token: str
    event_ts: str


class QQNormalizedMessage(BaseModel):
    platform: str = "qq"
    scene: str  # c2c / group
    event_id: Optional[str] = None
    event_type: str
    sequence: Optional[int] = None

    user_id: Optional[str] = None
    group_id: Optional[str] = None
    message_id: Optional[str] = None

    text: str = ""
    raw_payload: Dict[str, Any]

    reply_openid: Optional[str] = None
    reply_group_openid: Optional[str] = None
    reply_msg_id: Optional[str] = None
    reply_msg_seq: int = 1
