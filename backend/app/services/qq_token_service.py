from __future__ import annotations

import time
from typing import Optional

import httpx


class QQTokenService:
    def __init__(
        self,
        app_id: str,
        app_secret: str,
        token_url: str = "https://bots.qq.com/app/getAppAccessToken",
    ):
        self.app_id = app_id
        self.app_secret = app_secret
        self.token_url = token_url
        self._access_token: Optional[str] = None
        self._expire_at: float = 0

    async def get_access_token(self) -> str:
        now = time.time()
        if self._access_token and now < self._expire_at - 90:
            return self._access_token

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                self.token_url,
                json={"appId": self.app_id, "clientSecret": self.app_secret},
                headers={"Content-Type": "application/json"},
            )
            resp.raise_for_status()
            data = resp.json()

        token = data.get("access_token")
        if not token:
            raise RuntimeError(f"QQ token error: {data}")
        expires_in = int(data.get("expires_in", 7200))

        self._access_token = str(token)
        self._expire_at = now + expires_in
        return self._access_token
