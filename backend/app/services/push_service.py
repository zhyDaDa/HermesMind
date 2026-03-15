import json
import os
from typing import Any, Dict, List

from pywebpush import WebPushException, webpush

from app.services.db_helper import DBHelper, get_db


class PushService:
    def __init__(self, db: DBHelper | None = None):
        self.db = db or get_db()
        self.vapid_public_key = os.getenv("VAPID_PUBLIC_KEY", "")
        self.vapid_private_key = os.getenv("VAPID_PRIVATE_KEY", "")
        self.vapid_subject = os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")

    def is_configured(self) -> bool:
        return bool(self.vapid_public_key and self.vapid_private_key)

    def save_subscription(self, payload: Dict[str, Any]):
        self.db.upsert_push_subscription(payload)

    def list_subscriptions(self, platform: str = "web") -> List[Dict[str, Any]]:
        return self.db.list_active_push_subscriptions(platform=platform)

    def _send_one(self, subscription: Dict[str, Any], payload: Dict[str, Any]) -> bool:
        endpoint = str(subscription.get("endpoint") or "")
        if not self.is_configured():
            print("[PushService] VAPID is not configured, skip send")
            return False
        try:
            webpush(
                subscription_info=subscription,
                data=json.dumps(payload, ensure_ascii=False),
                vapid_private_key=self.vapid_private_key,
                vapid_claims={"sub": self.vapid_subject},
            )
            return True
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            print(f"[PushService] send failed status={status_code}: {exc}")
            if status_code in (404, 410) and endpoint:
                self.db.deactivate_push_subscription(endpoint)
            return False
        except Exception as exc:
            print(f"[PushService] send failed: {exc}")
            return False

    def send_to_platform(self, platform: str, payload: Dict[str, Any]) -> Dict[str, int]:
        rows = self.db.list_active_push_subscriptions(platform=platform)
        total = len(rows)
        success = 0
        for row in rows:
            subscription = row.get("subscription") or {}
            if self._send_one(subscription, payload):
                success += 1
        return {"total": total, "success": success, "failed": total - success}
