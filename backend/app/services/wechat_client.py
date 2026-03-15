import os
import time
import requests
import hashlib
import json
import traceback
import threading
from collections import deque
from typing import Optional, Dict, Any
import xml.etree.ElementTree as ET

from app.services.db_helper import get_db
from app.services.agent_service import AgentService, get_shared_agent_service
from app.services.chatAPI import ChatAPI, ChatMessage, ChatConfig


CONTENT_MAX_LENGTH = 500  # 微信文本消息最大长度限制


class WeChatClient:
    _inbound_queue = deque(maxlen=1000)

    def __init__(
        self,
        appid: str = os.getenv("WX_APPID", ""),
        secret: str = os.getenv("WX_SECRET", ""),
        token: str = os.getenv("WX_TOKEN", ""),
    ):
        self.appid = appid
        self.secret = secret
        self.token = token
        self._token: Optional[str] = None
        self._expire_at: float = 0
        self.agent = get_shared_agent_service()

    @staticmethod
    def parse_xml_message(raw_body: bytes) -> Dict[str, Any]:
        root = ET.fromstring(raw_body)
        message_obj: Dict[str, Any] = {}
        for child in root:
            message_obj[child.tag] = child.text
        return message_obj

    @staticmethod
    def _normalize_content(message: Dict[str, Any]) -> str:
        msg_type = (message.get("MsgType") or "text").lower()
        content = (message.get("Content") or "").strip()
        if content:
            return content
        fallbacks = {
            "image": "[用户发送了一张图片]",
            "voice": "[用户发送了一段语音]",
            "video": "[用户发送了一段视频]",
            "event": "[用户触发了微信事件]",
        }
        return fallbacks.get(msg_type, f"[收到非文本消息: {msg_type}]")

    def validate_callback_signature(
        self, signature: str, timestamp: str, nonce: str
    ) -> bool:
        return self.tokenCertificate(signature, timestamp, nonce)

    def verify_server(self, signature: str, timestamp: str, nonce: str, echostr: str) -> str:
        if self.validate_callback_signature(signature, timestamp, nonce):
            return echostr
        return ""

    def receive_callback(
        self,
        raw_body: bytes,
        signature: str,
        timestamp: str,
        nonce: str,
    ) -> str:
        if not self.validate_callback_signature(signature, timestamp, nonce):
            return "error"
        try:
            message_obj = self.parse_xml_message(raw_body)
            self.enqueue_for_async_pipeline(message_obj)
            return "success"
        except Exception as e:
            print(f"WeChat callback parse/process error: {e}")
            return "error"

    def receive_json_message(self, payload: Dict[str, Any]) -> Dict[str, str]:
        self.enqueue_for_async_pipeline(payload)
        return {"status": "success"}

    def enqueue_for_async_pipeline(self, message_obj: Dict[str, Any]) -> None:
        self._inbound_queue.append(message_obj)
        threading.Thread(
            target=self._process_inbound_message,
            args=(message_obj,),
            daemon=True,
        ).start()

    def _process_inbound_message(self, message_obj: Dict[str, Any]) -> None:
        try:
            self.handle_message(message_obj)
        except Exception as e:
            print(f"Process message error: {e}")

    def tokenCertificate(self, signature: str, timestamp: str, nonce: str) -> bool:
        """验证微信服务器发送的签名"""
        if not self.token:
            return False

        # 将 token、timestamp、nonce 三个参数进行字典序排序
        tmp_list = [self.token, timestamp, nonce]
        tmp_list.sort()

        # 将三个参数字符串拼接成一个字符串进行 sha1 加密
        tmp_str = "".join(tmp_list)
        sha1 = hashlib.sha1()
        sha1.update(tmp_str.encode("utf-8"))
        hashcode = sha1.hexdigest()

        # 将加密后的字符串与 signature 对比
        return hashcode == signature

    def get_token(self, force_refresh: bool = False) -> str:
        if (not force_refresh) and self._token and time.time() < self._expire_at - 60:
            return self._token
        url = f"https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&appid={self.appid}&secret={self.secret}"
        resp = requests.get(url, timeout=10)
        data = resp.json()
        if "access_token" not in data:
            raise RuntimeError(f"WeChat token error: {data}")
        self._token = data["access_token"]
        self._expire_at = time.time() + int(data.get("expires_in", 7200))
        if self._token:
            print("WeChat access token obtained.")
            return self._token
        else:
            # raise RuntimeError("Failed to obtain WeChat access token.")
            print("Critical error: Failed to obtain WeChat access token.")
            return ""

    def send_text_message(
        self, content: str, touser: str = os.getenv("WX_USER_ID", "")
    ) -> bool:
        """发送文本消息给用户（调用微信客服接口）

        Args:
            touser: 用户的 OpenID
            content: 文本内容

        Returns:
            是否发送成功
        """

        # 字数限制
        if len(content) > CONTENT_MAX_LENGTH:
            contents = [
                content[i : i + CONTENT_MAX_LENGTH]
                for i in range(0, len(content), CONTENT_MAX_LENGTH)
            ]
            print(
                f"***Content with {len(content)} characters is too long, split into {len(contents)} parts."
            )
            for part in contents:
                self.send_text_message(part, touser)
            return True

        try:
            token = self.get_token()
            url = f"https://api.weixin.qq.com/cgi-bin/message/custom/send?access_token={token}"

            payload = {
                "touser": touser,
                "msgtype": "text",
                "text": {"content": content},
            }

            # 使用 ensure_ascii=False 确保中文正常编码，然后手动指定 UTF-8
            headers = {"Content-Type": "application/json; charset=utf-8"}
            data = json.dumps(payload, ensure_ascii=False, indent=2)
            resp = requests.post(
                url, data=data.encode("utf-8"), headers=headers, timeout=10
            )
            result = resp.json()

            if result.get("errcode") == 0:
                print(f"Message sent to {touser}: {content}")
                return True
            else:
                print(f"WeChat send message error: {result}")
                return False
        except Exception as e:
            print(f"Send text message error: {e}")
            return False

    def handle_message(self, message: dict):
        """平台翻译层：把微信消息标准化后交给 ChatAPI pipeline。"""
        msg_type = (message.get("MsgType") or "text").lower()
        from_user = message.get("FromUserName") or os.getenv("WX_USER_ID", "")
        content = self._normalize_content(message)

        try:
            chat_api = ChatAPI(get_db(), self.agent)
            chat_message = ChatMessage(
                message_type=msg_type or "text",
                content=content,
                platform="wechat",
                sender_id=from_user,
                sender_role="user",
                source="wechat",
                metadata={"raw": message},
            )

            def _reply_callback(reply: ChatMessage) -> None:
                if reply and reply.content:
                    self.send_text_message(reply.content, touser=from_user)

            chat_api.handle_message(
                chat_message,
                on_reply=_reply_callback,
                config=ChatConfig(enable_memory_reflection=True),
            )

        except Exception as e:
            print(f"AI processing error: {e}")
            traceback.print_exc()
            self.send_text_message("抱歉，处理消息时出错了")
