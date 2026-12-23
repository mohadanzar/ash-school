"""In-memory sliding-window rate limits and security headers (pure ASGI middleware).

Limits (per minute): sign-in/reset endpoints 10 per IP, AI endpoints 30 per user, everything else 300 per user
(or per IP when not signed in). In-memory state is per process; use Redis when running several workers.
"""
import json
import time
from collections import defaultdict, deque

from app.core.config import settings
from app.core.security import decode_access_token

AUTH_PATHS = ("/api/v1/auth/login", "/api/v1/auth/forgot-password", "/api/v1/auth/reset-password", "/api/v1/auth/refresh")
WINDOW = 60.0


class RateLimiter:
    def __init__(self) -> None:
        self.hits: dict[tuple, deque] = defaultdict(deque)
        self._last_sweep = time.monotonic()

    def check(self, key: tuple, limit: int, now: float | None = None) -> int | None:
        """Returns None if allowed, else seconds until the oldest hit leaves the window."""
        now = now if now is not None else time.monotonic()
        q = self.hits[key]
        while q and now - q[0] >= WINDOW:
            q.popleft()
        if len(q) >= limit:
            return max(1, int(WINDOW - (now - q[0])) + 1)
        q.append(now)
        if now - self._last_sweep > 300:  # drop idle keys
            self._last_sweep = now
            for k in [k for k, v in self.hits.items() if not v or now - v[-1] >= WINDOW]:
                self.hits.pop(k, None)
        return None


limiter = RateLimiter()


def _client_ip(scope) -> str:
    headers = dict(scope.get("headers") or [])
    fwd = headers.get(b"x-forwarded-for")
    if fwd:
        return fwd.decode().split(",")[0].strip()
    client = scope.get("client")
    return client[0] if client else "unknown"


def _user_key(scope) -> str | None:
    auth = dict(scope.get("headers") or []).get(b"authorization", b"").decode()
    if auth.lower().startswith("bearer "):
        return decode_access_token(auth[7:].strip())
    return None


SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"cache-control", b"no-store"),
]


class SecurityMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if settings.rate_limit_enabled and path.startswith("/api/"):
            ip = _client_ip(scope)
            retry = None
            if scope["method"] == "POST" and path in AUTH_PATHS:
                retry = limiter.check(("auth", ip), settings.rate_limit_auth_per_min)
            else:
                uid = _user_key(scope)
                who = uid or ip
                if path.startswith("/api/v1/ai/"):
                    retry = limiter.check(("ai", who), settings.rate_limit_ai_per_min)
                if retry is None:
                    retry = limiter.check(("all", who), settings.rate_limit_default_per_min)
            if retry is not None:
                body = json.dumps({"error": {"code": "RATE_LIMITED", "message": "Too many requests. Please slow down.", "details": []}}).encode()
                await send({"type": "http.response.start", "status": 429, "headers": [
                    (b"content-type", b"application/json"), (b"retry-after", str(retry).encode()),
                    (b"content-length", str(len(body)).encode())] + SECURITY_HEADERS})
                await send({"type": "http.response.body", "body": body})
                return

        async def send_with_headers(message):
            if message["type"] == "http.response.start" and path.startswith("/api/"):
                existing = {k.lower() for k, _ in message.get("headers", [])}
                message["headers"] = list(message.get("headers", [])) + [h for h in SECURITY_HEADERS if h[0] not in existing]
            await send(message)

        await self.app(scope, receive, send_with_headers)
