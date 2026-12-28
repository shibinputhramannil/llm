"""Request ids, access logs, metrics and the upload limit, for every request."""

import json
import logging
import sys
import time
from uuid import uuid4

from prometheus_client import CollectorRegistry, Histogram
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Form fields and boundaries around the audio itself.
FORM_BYTES = 64 * 1024
QUIET_PATHS = {"/health", "/metrics"}

access_log = logging.getLogger("gateway.access")


def log_to_stdout() -> None:
    """Write access logs as plain JSON lines."""
    if not access_log.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        access_log.addHandler(handler)
        access_log.setLevel(logging.INFO)


class ObserveMiddleware:
    def __init__(self, app: ASGIApp, registry: CollectorRegistry, max_audio_bytes: int) -> None:
        self._app = app
        self._max_bytes = max_audio_bytes + FORM_BYTES
        self._duration = Histogram(
            "gateway_request_seconds",
            "Time to answer a request, by route and status",
            ["method", "route", "status"],
            buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 13, 21, 45),
            registry=registry,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        started = time.perf_counter()
        request_id = uuid4().hex
        status = 500

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        try:
            app = self._refusal(scope) or self._app
            await app(scope, receive, send_with_id)
        finally:
            seconds = time.perf_counter() - started
            # The route's template, not the address, so that metrics stay few.
            route = getattr(scope.get("route"), "path", "other")
            method = scope["method"] if route != "other" else "other"
            self._duration.labels(method, route, status).observe(seconds)
            if route not in QUIET_PATHS:
                # No IP address, question or answer: they are personal.
                entry = {"request_id": request_id, "method": method, "route": route}
                entry |= {"status": status, "ms": round(seconds * 1000)}
                access_log.info(json.dumps(entry))

    def _refusal(self, scope: Scope) -> JSONResponse | None:
        """Turn away an upload that is too large before reading it."""
        if scope["method"] != "POST":
            return None
        length = Headers(scope=scope).get("content-length", "")
        # The server cuts the body off at this length, so it can be trusted.
        if not length.isdecimal():
            return JSONResponse({"detail": "The request has no length."}, status_code=411)
        if int(length) > self._max_bytes:
            return JSONResponse({"detail": "The upload is too large."}, status_code=413)
        return None
