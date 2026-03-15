from __future__ import annotations

from fastapi import APIRouter, Header, Request

from app.services.qq_service import create_qq_service_from_env


router = APIRouter(prefix="/qq", tags=["qq"])

_qq_service = create_qq_service_from_env()


@router.post("/callback")
async def qq_callback(
    request: Request,
    x_signature_ed25519: str | None = Header(default=None),
    x_signature_timestamp: str | None = Header(default=None),
):
    raw_body = await request.body()
    return _qq_service.receive_callback(
        raw_body=raw_body,
        signature_hex=x_signature_ed25519,
        timestamp=x_signature_timestamp,
    )


@router.get("/token")
async def qq_token():
    token = await _qq_service.get_access_token()
    return {"access_token": token}
