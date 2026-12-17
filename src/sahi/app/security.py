"""Security middleware (pure ASGI, no dependencies).

- Strict security headers on every response (CSP without inline scripts, nosniff, Referrer-Policy,
  frame-ancestors none, Permissions-Policy that also switches OFF the microphone: we never use speech
  recognition).
- Request body size cap (Content-Length check plus a streaming byte counter).
- Simple in-memory per-IP sliding-window rate limit, per bucket.
- Same-origin check for state-changing requests (Origin/Referer must match Host when present).
No CORS middleware is installed, so cross-origin reads are blocked by the browser (no wildcard).
"""
from __future__ import annotations

import json
import threading
import time
from collections import deque
from urllib.parse import urlsplit

from starlette.exceptions import HTTPException

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "media-src 'self'; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'; manifest-src 'self'; worker-src 'self'"
)
SECURITY_HEADERS = [
    (b"content-security-policy", CSP.encode()),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"permissions-policy", b"microphone=(), camera=(), geolocation=(), payment=(), usb=(), interest-cohort=()"),
]


class RateLimiter:
    """Sliding window: at most `limit` requests per `window` seconds per (bucket, ip)."""

    def __init__(self, limits: dict[str, tuple[int, float]]):
        self.limits = limits
        self.hits: dict[tuple[str, str], deque] = {}
        self.lock = threading.Lock()
        self._last_sweep = time.monotonic()

    def allow(self, bucket: str, ip: str) -> tuple[bool, int]:
        limit, window = self.limits.get(bucket, self.limits["default"])
        now = time.monotonic()
        with self.lock:
            if now - self._last_sweep > 300:  # bound memory: drop idle keys
                for k in [k for k, q in self.hits.items() if not q or now - q[-1] > 600]:
                    del self.hits[k]
                self._last_sweep = now
            q = self.hits.setdefault((bucket, ip), deque())
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False, int(window - (now - q[0])) + 1
            q.append(now)
            return True, 0


def bucket_for(method: str, path: str) -> str:
    if path == "/api/analyze":
        return "analyze"
    if path == "/api/voice-note" and method == "POST":
        return "upload"
    if path == "/api/desk/login":
        return "login"
    if method in ("POST", "PUT", "PATCH", "DELETE"):
        return "write"
    if path.startswith("/static/"):
        return "static"
    return "default"


DEFAULT_LIMITS = {
    "analyze": (30, 60.0),
    "upload": (10, 60.0),
    "login": (10, 300.0),
    "write": (60, 60.0),
    "static": (600, 60.0),
    "default": (240, 60.0),
}


def _client_ip(scope, trust_proxy: bool) -> str:
    if trust_proxy:
        for k, v in scope.get("headers", []):
            if k == b"x-forwarded-for":
                return v.decode("latin-1").split(",")[0].strip()[:64]
    c = scope.get("client")
    return c[0] if c else "unknown"


class SecurityMiddleware:
    def __init__(self, app, *, max_body: int = 64 * 1024, max_upload: int = 5 * 1024 * 1024,
                 limiter: RateLimiter | None = None, trust_proxy: bool = False):
        self.app = app
        self.max_body = max_body
        self.max_upload = max_upload
        self.limiter = limiter
        self.trust_proxy = trust_proxy

    async def _reply(self, send, status: int, msg: str, extra: list | None = None):
        body = json.dumps({"error": msg}).encode()
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                   (b"cache-control", b"no-store")] + SECURITY_HEADERS + (extra or [])
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        method = scope.get("method", "GET")
        path = scope.get("path", "/")
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}

        # 1. same-origin check for state-changing requests (defence against CSRF)
        if method not in ("GET", "HEAD", "OPTIONS"):
            host = headers.get("host", "")
            origin = headers.get("origin") or headers.get("referer")
            if origin and origin != "null":
                if urlsplit(origin).netloc != host:
                    return await self._reply(send, 403, "cross-origin request refused")
            elif origin == "null":
                return await self._reply(send, 403, "cross-origin request refused")

        # 2. rate limit
        if self.limiter is not None:
            ok, retry = self.limiter.allow(bucket_for(method, path), _client_ip(scope, self.trust_proxy))
            if not ok:
                return await self._reply(send, 429, "too many requests, please wait a moment",
                                         [(b"retry-after", str(retry).encode())])

        # 3. body size cap
        cap = self.max_upload if (path == "/api/voice-note" and method == "POST") else self.max_body
        cl = headers.get("content-length")
        if cl is not None:
            try:
                if int(cl) > cap:
                    return await self._reply(send, 413, "request too large")
            except ValueError:
                return await self._reply(send, 400, "bad content-length")
        seen = 0
        too_big = False

        async def limited_receive():
            nonlocal seen, too_big
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > cap:
                    too_big = True
                    raise _BodyTooLarge()
            return msg

        started = False

        async def send_with_headers(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                own = message.get("headers", [])
                has_csp = any(k.lower() == b"content-security-policy" for k, _ in own)  # stricter per-response CSP wins
                names = {h for h, _ in SECURITY_HEADERS} - ({b"content-security-policy"} if has_csp else set())
                hs = [(k, v) for k, v in own if k.lower() not in names]
                hs.extend((k, v) for k, v in SECURITY_HEADERS if k in names)
                if path.startswith("/api/") and not any(k.lower() == b"cache-control" for k, _ in hs):
                    hs.append((b"cache-control", b"no-store"))
                message = {**message, "headers": hs}
            await send(message)

        try:
            await self.app(scope, limited_receive, send_with_headers)
        except _BodyTooLarge:
            if not started:
                await self._reply(send, 413, "request too large")


class _BodyTooLarge(HTTPException):
    """Raised mid-stream when the body exceeds the cap; FastAPI re-raises HTTPException as a 413."""

    def __init__(self):
        super().__init__(status_code=413, detail="request too large")
