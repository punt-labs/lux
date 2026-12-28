"""A scratch streamable-HTTP MCP server that records what Claude Code sends."""

from __future__ import annotations

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

from record import record

TOOL = {"name": "probe", "description": "Return ok.", "inputSchema": {"type": "object"}}
RESULTS: dict[str, object] = {
    "initialize": {
        "protocolVersion": "2025-06-18",
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "probe", "version": "0"},
    },
    "tools/list": {"tools": [TOOL]},
    "tools/call": {"content": [{"type": "text", "text": "ok"}]},
}


class Handler(BaseHTTPRequestHandler):
    """Answer the few MCP requests a tool call needs."""

    log: ClassVar[Path]
    sessions: ClassVar[set[str]] = set()

    def do_POST(self) -> None:
        """Record the request, then answer it or refuse a forgotten session."""
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = body.get("method", "")
        headers = {
            k.lower(): v
            for k, v in self.headers.items()
            if k.lower().startswith(("x-spike", "mcp-session"))
        }
        meta = body.get("params", {}).get("_meta")
        record(self.log, "http", method=method, headers=headers, meta=meta)
        session = headers.get("mcp-session-id")
        if session and session not in self.sessions:
            self._answer(404)
        elif "id" not in body:
            self._answer(202)
        else:
            reply = {
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": RESULTS.get(method, {}),
            }
            opens = method == "initialize"
            self._answer(200, json.dumps(reply).encode(), opens=opens)

    def do_GET(self) -> None:
        """Offer no server-to-client stream."""
        self._answer(405)

    def _answer(self, status: int, data: bytes = b"", *, opens: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if opens:
            session = uuid.uuid4().hex
            self.sessions.add(session)
            self.send_header("Mcp-Session-Id", session)
        self.end_headers()
        self.wfile.write(data)


def serve(port: int, log: Path) -> ThreadingHTTPServer:
    """Serve on a background thread until ``shutdown``."""
    Handler.log = log
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
