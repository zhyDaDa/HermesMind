import asyncio
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Annotated

from app.services.ai_service import AIService
from app.services.chatAPI import ChatAPI, ChatMessage, ChatConfig
from app.pipelines.chat_pipeline import run_chat_pipeline
from app.dependencies import check_quota  # 导入我们修改后的 check_quota

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatReq(BaseModel):
    prompt: str


@router.post("")
async def chat(req: ChatReq, ai: Annotated[AIService, Depends(check_quota)]):
    """单一聊天入口（带上下文 + 工具）"""
    reply_message = run_chat_pipeline(
        ChatMessage(
            message_type="text",
            content=req.prompt,
            platform="web",
            sender_role="user",
            source="api",
        ),
        config=ChatConfig(enable_memory_reflection=True),
        ai_service=ai,
    )
    return {"reply": reply_message.content}


@router.get("/events")
async def chat_events(request: Request, client_id: str = "web-default"):
    """Web SSE 订阅接口，用于接收主动提醒/异步消息。"""
    queue = ChatAPI.subscribe_web_events(client_id=client_id)

    async def event_stream():
        try:
            yield ": connected\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15)
                    yield ChatAPI.format_sse_event("message", payload)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            ChatAPI.unsubscribe_web_events(client_id)

    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(
        event_stream(), media_type="text/event-stream", headers=headers
    )


@router.get("/chatContext")
async def chat_context(
    ai: Annotated[AIService, Depends(check_quota)],
    prompt: str = "",
):
    """检查上下文"""
    input_text = prompt.strip() or "[用户的输入]"
    composed_context = ai.memory_service.context_builder.get_context(input_text)
    return {"context": composed_context}
