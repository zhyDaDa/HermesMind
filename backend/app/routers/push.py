from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.services.db_helper import DBHelper, get_db
from app.services.push_service import PushService

router = APIRouter(prefix="/push", tags=["push"])


class PushSubscribeReq(BaseModel):
    client_id: str = Field(min_length=3, max_length=128)
    platform: str = "web"
    permission: str = "default"
    user_agent: str | None = None
    subscription: Dict[str, Any]


class PushTestReq(BaseModel):
    title: str = "MyAssistant"
    body: str = "你有一条新的 AI 主动提醒"
    url: str = "/chat?from=push"


def get_push_service(db: DBHelper = Depends(get_db)) -> PushService:
    return PushService(db)


@router.get("/config")
def get_push_config(push_service: PushService = Depends(get_push_service)):
    return {
        "configured": push_service.is_configured(),
        "vapid_public_key": push_service.vapid_public_key,
    }


@router.post("/subscribe")
def subscribe(
    req: PushSubscribeReq, push_service: PushService = Depends(get_push_service)
):
    endpoint = str((req.subscription or {}).get("endpoint") or "")
    if not endpoint:
        raise HTTPException(status_code=400, detail="invalid subscription endpoint")

    push_service.save_subscription(req.model_dump())
    return {"ok": True, "endpoint": endpoint}


@router.post("/test")
def send_test_push(
    req: PushTestReq, push_service: PushService = Depends(get_push_service)
):
    payload = {
        "title": req.title,
        "body": req.body,
        "url": req.url,
    }
    result = push_service.send_to_platform("web", payload)
    return {"ok": True, **result}
