from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional, Set

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

logger = logging.getLogger("security")


class SimpleIPBlockMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,
        max_404: int = 5,
        window_seconds: int = 300,
        block_seconds: int = 3600,
        whitelist_ips: Optional[Set[str]] = None,
    ):
        super().__init__(app)
        self.max_404 = max_404
        self.window_seconds = window_seconds
        self.block_seconds = block_seconds
        self.whitelist_ips = whitelist_ips or set()
        self.not_found_records: Dict[str, Deque[float]] = defaultdict(deque)
        self.blocked_ips: Dict[str, float] = {}

    def _get_client_ip(self, request: Request) -> str:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()

        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip.strip()

        if request.client:
            return request.client.host
        return "unknown"

    def _cleanup_ip_records(self, ip: str, now: float) -> None:
        queue = self.not_found_records[ip]
        while queue and now - queue[0] > self.window_seconds:
            queue.popleft()
        if not queue:
            self.not_found_records.pop(ip, None)

    @staticmethod
    def _is_suspicious(path: str) -> bool:
        normalized = (path or "").lower()
        if normalized.startswith("/api/"):
            return True

        keywords = [
            ".env",
            ".git",
            "wp-config",
            "phpinfo",
            "docker-compose",
            "credentials",
            "secrets",
            "config.yml",
            "settings.py",
        ]
        return any(key in normalized for key in keywords)

    async def dispatch(self, request: Request, call_next):
        now = time.time()
        ip = self._get_client_ip(request)

        if ip in self.whitelist_ips:
            return await call_next(request)

        unblock_at = self.blocked_ips.get(ip)
        if unblock_at:
            if now < unblock_at:
                logger.warning("Blocked IP tried again: ip=%s path=%s", ip, request.url.path)
                return JSONResponse(status_code=403, content={"detail": "forbidden"})
            self.blocked_ips.pop(ip, None)

        response = await call_next(request)

        if response.status_code == 404 and self._is_suspicious(request.url.path):
            queue = self.not_found_records[ip]
            queue.append(now)
            self._cleanup_ip_records(ip, now)

            if len(queue) >= self.max_404:
                self.blocked_ips[ip] = now + self.block_seconds
                self.not_found_records.pop(ip, None)
                logger.warning("IP blocked: ip=%s due to suspicious 404s", ip)
                return JSONResponse(status_code=403, content={"detail": "ip blocked"})

        return response
