"""Receive write-only reports without exposing request data in error responses."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from punt_lux.hub.publications import ReportDeniedError

if TYPE_CHECKING:
    from punt_lux.operations import Operations


def report_router(ops: Operations) -> APIRouter:
    """Keep secrets out of URLs and automatic request validation messages."""
    router = APIRouter(tags=["reports"])

    @router.post("/reports")
    async def publish_report(request: Request) -> JSONResponse:
        if request.headers.get("content-type") != "application/json":
            return JSONResponse({}, status_code=415)
        try:
            raw = await request.json()
            receipt = await run_in_threadpool(ops.publish_report, raw)
        except ReportDeniedError:
            return JSONResponse({}, status_code=403)
        except (ValueError, RecursionError):
            return JSONResponse({}, status_code=422)
        return JSONResponse(receipt, headers={"Cache-Control": "no-store"})

    return router
