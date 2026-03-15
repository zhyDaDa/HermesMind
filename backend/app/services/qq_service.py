from __future__ import annotations

import asyncio
import binascii
import json
import os
import threading
import traceback
from collections import deque
from typing import Any, Dict, Optional

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from app.models.qq_models import QQPayload, QQValidationData, QQNormalizedMessage
from app.services.chatAPI import ChatAPI, ChatMessage, ChatConfig
from app.services.db_helper import get_db
from app.services.agent_service import get_shared_agent_service
from app.services.qq_token_service import QQTokenService


class QQService:
    _inbound_queue = deque(maxlen=1000)

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        token_service: QQTokenService,
        api_base: str = "https://api.sgroup.qq.com",
    ):
        self.app_id = app_id
        self.app_secret = app_secret
        self.token_service = token_service
        self.api_base = api_base.rstrip("/")

    def _seed32(self) -> bytes:
        seed = self.app_secret or ""
        while len(seed) < 32:
            seed = seed * 2
        return seed[:32].encode("utf-8")

    def _private_key(self) -> Ed25519PrivateKey:
        return Ed25519PrivateKey.from_private_bytes(self._seed32())

    def _sign_message(self, message: bytes) -> bytes:
        private_key = self._private_key()
        return private_key.sign(message)

    def _verify_message_signature(self, message: bytes, signature: bytes) -> None:
        private_key = self._private_key()
        public_key: Ed25519PublicKey = private_key.public_key()
        public_key.verify(signature, message)

    def verify_callback_signature(
        self,
        signature_hex: Optional[str],
        timestamp: Optional[str],
        raw_body: bytes,
    ) -> bool:
        if not signature_hex or not timestamp:
            return False

        try:
            signature = binascii.unhexlify(signature_hex)
            message = timestamp.encode("utf-8") + raw_body
            self._verify_message_signature(message, signature)
            return True
        except (binascii.Error, InvalidSignature, ValueError):
            return False

    def build_validation_response(self, plain_token: str, event_ts: str) -> Dict[str, str]:
        message = (event_ts + plain_token).encode("utf-8")
        signature = self._sign_message(message).hex()
        return {"plain_token": plain_token, "signature": signature}

    def normalize_payload(self, payload: QQPayload) -> Optional[QQNormalizedMessage]:
        if payload.op != 0 or not payload.t or not isinstance(payload.d, dict):
            return None

        data = payload.d
        if payload.t == "C2C_MESSAGE_CREATE":
            author = data.get("author") or {}
            return QQNormalizedMessage(
                scene="c2c",
                event_id=payload.id,
                event_type=payload.t,
                sequence=payload.s,
                user_id=author.get("user_openid") or data.get("author_id"),
                message_id=data.get("id"),
                text=(data.get("content") or "").strip(),
                raw_payload=data,
                reply_openid=author.get("user_openid") or data.get("author_id"),
                reply_msg_id=data.get("id"),
                reply_msg_seq=1,
            )

        if payload.t == "GROUP_AT_MESSAGE_CREATE":
            author = data.get("author") or {}
            return QQNormalizedMessage(
                scene="group",
                event_id=payload.id,
                event_type=payload.t,
                sequence=payload.s,
                user_id=author.get("member_openid") or data.get("author_id"),
                group_id=data.get("group_openid"),
                message_id=data.get("id"),
                text=(data.get("content") or "").strip(),
                raw_payload=data,
                reply_group_openid=data.get("group_openid"),
                reply_msg_id=data.get("id"),
                reply_msg_seq=1,
            )

        return None

    async def get_access_token(self) -> str:
        return await self.token_service.get_access_token()

    def receive_callback(
        self,
        raw_body: bytes,
        signature_hex: Optional[str],
        timestamp: Optional[str],
    ) -> Dict[str, Any]:
        if not self.verify_callback_signature(signature_hex, timestamp, raw_body):
            return {"error": "invalid signature"}

        try:
            payload = QQPayload.model_validate(json.loads(raw_body.decode("utf-8")))
        except Exception as e:
            return {"error": f"invalid payload: {e}"}

        if payload.op == 13:
            try:
                validation_data = QQValidationData.model_validate(payload.d or {})
                return self.build_validation_response(
                    validation_data.plain_token, validation_data.event_ts
                )
            except Exception as e:
                return {"error": f"invalid validation payload: {e}"}

        self.enqueue_for_async_pipeline(payload)
        return {"status": "success"}

    def enqueue_for_async_pipeline(self, payload: QQPayload) -> None:
        self._inbound_queue.append(payload)
        threading.Thread(
            target=self._process_inbound_payload,
            args=(payload,),
            daemon=True,
        ).start()

    def _process_inbound_payload(self, payload: QQPayload) -> None:
        normalized = self.normalize_payload(payload)
        if normalized is None:
            return
        if not normalized.text:
            return

        try:
            chat_api = ChatAPI(get_db(), get_shared_agent_service())
            chat_message = ChatMessage(
                message_type="text",
                content=normalized.text,
                platform="qq",
                sender_id=normalized.user_id,
                sender_role="user",
                source="qq",
                metadata={
                    "raw": normalized.raw_payload,
                    "scene": normalized.scene,
                    "event_id": normalized.event_id,
                    "event_type": normalized.event_type,
                    "message_id": normalized.message_id,
                },
            )

            def _reply_callback(reply: ChatMessage) -> None:
                if not reply or not reply.content:
                    return
                self.send_text_reply_sync(normalized, reply.content)

            chat_api.handle_message(
                chat_message,
                on_reply=_reply_callback,
                config=ChatConfig(enable_memory_reflection=True),
            )
        except Exception as e:
            print(f"QQ pipeline processing error: {e}")
            traceback.print_exc()

    def send_text_reply_sync(self, normalized: QQNormalizedMessage, content: str) -> None:
        try:
            if normalized.scene == "c2c" and normalized.reply_openid:
                asyncio.run(
                    self.send_c2c_text_reply(
                        openid=normalized.reply_openid,
                        content=content,
                        msg_id=normalized.reply_msg_id,
                        msg_seq=normalized.reply_msg_seq,
                        event_id=normalized.event_id,
                    )
                )
                return

            if normalized.scene == "group" and normalized.reply_group_openid:
                asyncio.run(
                    self.send_group_text_reply(
                        group_openid=normalized.reply_group_openid,
                        content=content,
                        msg_id=normalized.reply_msg_id,
                        msg_seq=normalized.reply_msg_seq,
                        event_id=normalized.event_id,
                    )
                )
        except Exception as e:
            print(f"QQ send reply error: {e}")

    def send_proactive_c2c_text_sync(self, openid: str, content: str) -> bool:
        try:
            asyncio.run(
                self.send_c2c_text_reply(
                    openid=openid,
                    content=content,
                    is_wakeup=True,
                )
            )
            return True
        except Exception as e:
            print(f"QQ proactive send error: {e}")
            return False

    async def send_c2c_text_reply(
        self,
        openid: str,
        content: str,
        msg_id: Optional[str] = None,
        msg_seq: int = 1,
        event_id: Optional[str] = None,
        is_wakeup: Optional[bool] = None,
    ) -> Dict[str, Any]:
        token = await self.token_service.get_access_token()
        url = f"{self.api_base}/v2/users/{openid}/messages"

        body: Dict[str, Any] = {"content": content, "msg_type": 0}
        if msg_id:
            body["msg_id"] = msg_id
            body["msg_seq"] = msg_seq
        if event_id:
            body["event_id"] = event_id
        if is_wakeup is not None:
            body["is_wakeup"] = is_wakeup

        headers = {
            "Authorization": f"QQBot {token}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=body, headers=headers)
            resp.raise_for_status()
            if not resp.text:
                return {"status": "ok"}
            return resp.json()

    async def send_group_text_reply(
        self,
        group_openid: str,
        content: str,
        msg_id: Optional[str] = None,
        msg_seq: int = 1,
        event_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        token = await self.token_service.get_access_token()
        url = f"{self.api_base}/v2/groups/{group_openid}/messages"

        body: Dict[str, Any] = {"content": content, "msg_type": 0}
        if msg_id:
            body["msg_id"] = msg_id
            body["msg_seq"] = msg_seq
        if event_id:
            body["event_id"] = event_id

        headers = {
            "Authorization": f"QQBot {token}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=body, headers=headers)
            resp.raise_for_status()
            if not resp.text:
                return {"status": "ok"}
            return resp.json()


def create_qq_service_from_env() -> QQService:
    app_id = os.getenv("QQ_BOT_APP_ID", "")
    app_secret = os.getenv("QQ_BOT_SECRET", "")
    api_base = os.getenv("QQ_BOT_API_BASE", "https://api.sgroup.qq.com")
    token_url = os.getenv("QQ_BOT_TOKEN_URL", "https://bots.qq.com/app/getAppAccessToken")
    token_service = QQTokenService(app_id=app_id, app_secret=app_secret, token_url=token_url)
    return QQService(
        app_id=app_id,
        app_secret=app_secret,
        token_service=token_service,
        api_base=api_base,
    )
