from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import importlib
import pkgutil
import threading
import time
from datetime import timedelta
import os

from app.services.db_helper import get_db
from app.services.agent_service import get_shared_agent_service
from app.services.ai_service import AIService
from app.services.util_service import now_tz
from app.middleware.security import SimpleIPBlockMiddleware


DOCS_URL = os.getenv("API_DOCS_URL", "/my-docs")
OPENAPI_URL = os.getenv("API_OPENAPI_URL", "/my-openapi.json")
REDOC_URL = os.getenv("API_REDOC_URL", "").strip() or None


app = FastAPI(
    title="MyAssistant API",
    docs_url=DOCS_URL,
    redoc_url=REDOC_URL,
    openapi_url=OPENAPI_URL,
)


def _parse_whitelist_ips() -> set[str]:
    raw = os.getenv("SECURITY_WHITELIST_IPS", "127.0.0.1,::1")
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return set(parts)


app.add_middleware(
    SimpleIPBlockMiddleware,
    max_404=int(os.getenv("SECURITY_MAX_404", "5")),
    window_seconds=int(os.getenv("SECURITY_WINDOW_SECONDS", "300")),
    block_seconds=int(os.getenv("SECURITY_BLOCK_SECONDS", "3600")),
    whitelist_ips=_parse_whitelist_ips(),
)

# CORS for frontend dev
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


# Auto register routers from app.routers package
def register_routers():
    from app import routers  # type: ignore

    for _, module_name, is_pkg in pkgutil.iter_modules(routers.__path__):
        if is_pkg:
            continue
        module = importlib.import_module(f"app.routers.{module_name}")
        router = getattr(module, "router", None)
        if router is not None:
            app.include_router(router, prefix="/api")


register_routers()


if os.getenv("ENABLE_DAILY_MEDITATION", "true").lower() == "true":
    _meditation_started = False

    def _start_daily_meditation():
        global _meditation_started
        if _meditation_started:
            return
        _meditation_started = True

        ai_service = AIService(get_db(), get_shared_agent_service())

        def worker():
            while True:
                now = now_tz()
                target = now.replace(hour=5, minute=0, second=0, microsecond=0)
                if now >= target:
                    target = target + timedelta(days=1)
                sleep_seconds = max(1, (target - now).total_seconds())
                time.sleep(sleep_seconds)
                print("= " * 20)
                print(f"[Meditation] Starting meditation at {now.isoformat()}")
                try:
                    ai_service.meditate()
                except Exception as e:
                    print(f"[Meditation] failed: {e}")
                # avoid tight loop in case of immediate resume
                time.sleep(1)

        threading.Thread(target=worker, daemon=True).start()

    _start_daily_meditation()
