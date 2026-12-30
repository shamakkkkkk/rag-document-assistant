"""Rules for the public demo, applied to requests before they reach a router."""

import re
import threading
import time
from collections import deque

from fastapi import Header, HTTPException, Request

from app import config
from app.models import DEFAULT_WORKSPACE

WORKSPACE_ID = re.compile(r"[A-Za-z0-9-]{16,64}")


def get_workspace(x_workspace_id: str | None = Header(None)) -> str:
    """Whose library the request works with.

    Normally there is one library. In the public demo every browser sends its own random id, so
    visitors can't see or delete each other's files. The id works like a secret link: whoever
    knows it has access. It replaces a login for a demo, not for a real multi-user product.
    """
    if not config.DEMO_MODE:
        return DEFAULT_WORKSPACE
    if not x_workspace_id or not WORKSPACE_ID.fullmatch(x_workspace_id):
        raise HTTPException(400, "Send a random id of 16 to 64 letters and digits in the X-Workspace-Id header.")
    return x_workspace_id


class RateLimiter:
    """Allows `limit` requests per client within `seconds`. Kept in memory: there is one server process."""

    def __init__(self, limit: int, seconds: float = 60, clock=time.monotonic):
        self.limit, self.seconds, self._clock = limit, seconds, clock
        self._requests: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def wait_time(self, client: str) -> float:
        """0 if the request is allowed (and counted), otherwise seconds until the next free slot."""
        now = self._clock()
        with self._lock:
            for key in [k for k, times in self._requests.items() if now - times[-1] >= self.seconds]:
                del self._requests[key]
            times = self._requests.setdefault(client, deque())
            while times and now - times[0] >= self.seconds:
                times.popleft()
            if len(times) >= self.limit:
                return self.seconds - (now - times[0])
            times.append(now)
            return 0


DAY = 24 * 60 * 60

# For each kind of request: the limit of one visitor per minute, and of all visitors together per day.
_limiters = {
    "question": (RateLimiter(config.DEMO_QUESTIONS_PER_MINUTE), RateLimiter(config.DEMO_QUESTIONS_PER_DAY, DAY)),
    "upload": (RateLimiter(config.DEMO_UPLOADS_PER_MINUTE), RateLimiter(config.DEMO_UPLOADS_PER_DAY, DAY)),
}


def _visitor(request: Request) -> str:
    address = request.headers.get(config.CLIENT_IP_HEADER) if config.CLIENT_IP_HEADER else None
    return address or (request.client.host if request.client else "unknown")


def _refuse(wait: float, message: str) -> None:
    if wait:
        seconds = int(wait) + 1
        raise HTTPException(429, message.format(seconds=seconds), headers={"Retry-After": str(seconds)})


def rate_limit(kind: str):
    """Dependency that protects the AI quota, and the money behind it, in the public demo."""

    def check(request: Request) -> None:
        if not config.DEMO_MODE:
            return
        visitor, everyone = _limiters[kind]
        _refuse(
            visitor.wait_time(_visitor(request)),
            "That was a lot of requests in one minute. Try again in {seconds} seconds.",
        )
        _refuse(
            everyone.wait_time("everyone"),
            "This demo has reached its limit for today. Try again tomorrow, or run the app on your own computer.",
        )

    return check


def require_unlocked_settings() -> None:
    if config.DEMO_MODE:
        raise HTTPException(403, "Settings are read-only in this public demo.")
