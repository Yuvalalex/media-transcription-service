"""HTTP routes: parse input, call a service, return a schema. No domain rules here."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()


@router.get("/health", tags=["ops"], summary="Liveness: 200 while the process is alive")
async def health() -> dict[str, str]:
    return {"status": "ok"}
