"""Receive write-only reports without exposing request data in error responses."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from punt_lux.hub.publications import ReportCapacityError, ReportDeniedError
from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.scope import Scope

if TYPE_CHECKING:
    from punt_lux.operations import Operations

_MAX_BYTES = 1_048_576


async def _bounded_body(request: Request) -> bytearray:
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > _MAX_BYTES - len(body):
            raise OverflowError
        body.extend(chunk)
    return body


def report_router(ops: Operations) -> APIRouter:
    """Keep secrets out of URLs and automatic request validation messages."""
    router = APIRouter(tags=["reports"])

    @router.post("/reports")
    async def publish_report(request: Request) -> JSONResponse:
        media = request.headers.get("content-type", "").partition(";")[0]
        if media.strip().lower() != "application/json":
            return JSONResponse({}, status_code=415)
        try:
            raw = json.loads(await _bounded_body(request))
            peer = ClientHost.of_connection(request)
            publisher = (
                Scope.observed(ConnectionId("\x1fpassive"), peer).from_socket(
                    request.scope
                )
                if peer.observed
                else None
            )
            receipt = await run_in_threadpool(
                ops.publish_report, raw, publisher=publisher
            )
        except OverflowError:
            return JSONResponse({"error": "Report exceeds 1 MiB"}, status_code=413)
        except ReportCapacityError as exc:
            return JSONResponse({"error": str(exc)}, status_code=429)
        except ReportDeniedError:
            return JSONResponse({}, status_code=403)
        except (ValueError, RecursionError):
            return JSONResponse({}, status_code=422)
        return JSONResponse(receipt, headers={"Cache-Control": "no-store"})

    return router
