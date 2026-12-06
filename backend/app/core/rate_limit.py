"""In-memory sliding-window limits.

1. Costly operations (AI generation, transcript fetching), per user. PRD §15: "Apply sensible
   request limits to costly transcript and AI-generation operations." Each user may make
   `AI_RATE_LIMIT_PER_MINUTE` calls in any 60-second window.
2. Failed logins (Phase 10B), per client IP + account and per client IP: see `LoginGuard`.
3. Sign-ups (audit S2), per client IP: see `check_registration`.

Single-worker limitation: the counters live in this process's memory. With several uvicorn
workers or containers each would count separately (an attacker gets N times the attempts), and
a restart forgets them. The image runs ONE worker on purpose; share the counters (e.g. Redis)
before scaling out.
"""

import ipaddress
import logging
import math
import time
from collections import deque
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import get_settings
from app.core.deps import CurrentUser
from app.core.errors import TooManyRequests
from app.models import User

WINDOW_SECONDS = 60.0
logger = logging.getLogger("learnpath.client_ip")


class SlidingWindowLimiter:
    """`limit` events per `window` seconds per key. Keys with no recent events are dropped, so
    keys chosen by outsiders (IP addresses, typed emails) can't grow memory without bound."""

    MAX_KEYS = 100_000

    def __init__(self) -> None:
        self._calls: dict[str, deque[float]] = {}

    def _recent(self, key: str, window: float, now: float) -> deque[float] | None:
        calls = self._calls.get(key)
        if calls is None:
            return None
        while calls and calls[0] <= now - window:
            calls.popleft()
        if not calls:
            del self._calls[key]
            return None
        return calls

    def wait(self, key: str, limit: int, window: float = WINDOW_SECONDS,
             now: float | None = None) -> float:
        """Seconds until one more event is allowed (0 = allowed now). Records nothing."""
        now = time.monotonic() if now is None else now
        calls = self._recent(key, window, now)
        if calls is None or len(calls) < limit:
            return 0.0
        return calls[-limit] + window - now

    def record(self, key: str, window: float = WINDOW_SECONDS, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        calls = self._recent(key, window, now)
        if calls is None:
            if len(self._calls) >= self.MAX_KEYS:
                self._evict_oldest()
            calls = self._calls[key] = deque()
        calls.append(now)

    def hit(self, key: str, limit: int, now: float | None = None,
            window: float = WINDOW_SECONDS) -> float:
        """Record a call if allowed. Returns 0 if allowed, else seconds until the next one."""
        now = time.monotonic() if now is None else now
        wait = self.wait(key, limit, window, now)
        if not wait:
            self.record(key, window, now)
        return wait

    def clear(self, key: str) -> None:
        self._calls.pop(key, None)

    def _evict_oldest(self) -> None:
        # Under a flood of distinct keys, forget the tenth whose last event is oldest.
        stale = sorted(self._calls, key=lambda k: self._calls[k][-1])[: self.MAX_KEYS // 10]
        for key in stale:
            del self._calls[key]

    def reset(self) -> None:
        self._calls.clear()


limiter = SlidingWindowLimiter()


async def generation_limit(user: CurrentUser) -> User:
    """Dependency for generation endpoints: 429 once the user is over the limit."""
    wait = limiter.hit(f"generate:{user.id}", get_settings().ai_rate_limit_per_minute)
    if wait:
        raise TooManyRequests("Too many generation requests. Try again shortly.",
                              details={"retry_after_seconds": math.ceil(wait)})
    return user


GenerationUser = Annotated[User, Depends(generation_limit)]


def client_ip(request: Request) -> str:
    """The caller's address, without letting the caller choose it.

    X-Forwarded-For is a list: anything the caller sends comes first (left), and each proxy
    appends the address it received the request from (right). So only the right-hand entries
    that YOUR proxies wrote can be trusted:
    - TRUSTED_PROXY_HOPS=0 (default): the header is ignored; the direct connection's address is
      used (as uvicorn reports it; uvicorn applies X-Forwarded-For only for FORWARDED_ALLOW_IPS).
    - TRUSTED_PROXY_HOPS=N: the N-th entry from the right is the client. Entries further left
      are the caller's own text and are never used. The header is believed only when the direct
      connection comes from a private-network address (where an internal proxy connects from):
      someone reaching the app straight from the internet has a public address and can't use
      it. Too few entries (the request didn't pass through all N proxies) or an entry that isn't
      an IP address → the direct address.
    """
    peer = request.client.host if request.client else "unknown"
    hops = get_settings().trusted_proxy_hops
    raw = ",".join(request.headers.getlist("x-forwarded-for"))
    entries = [entry.strip() for entry in raw.split(",") if entry.strip()]
    from_proxy = _is_private(peer)
    # Counts and a yes/no only, never addresses: measure the proxies on staging with
    # LOG_LEVEL=DEBUG without writing anyone's IP to the logs.
    logger.debug("client ip: %d X-Forwarded-For entries, peer on a private network: %s, "
                 "trusted proxy hops %d", len(entries), from_proxy, hops)
    if hops == 0 or not from_proxy or len(entries) < hops:
        return peer
    try:
        return str(ipaddress.ip_address(entries[-hops]))
    except ValueError:
        return peer


# Where an internal reverse proxy connects from. An explicit list: Python's `is_private` also
# counts documentation and other reserved ranges, which are not internal networks.
_INTERNAL_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",     # RFC 1918 private networks
    "100.64.0.0/10",                                     # RFC 6598 (cloud-internal load balancers)
    "127.0.0.0/8", "::1/128", "fc00::/7"))               # loopback, IPv6 unique-local


def _is_private(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in network for network in _INTERNAL_NETWORKS if ip.version == network.version)


class LoginGuard:
    """Failed-login limits (brute force) that don't hand attackers an account lockout.

    - per client IP + account (lower-cased email): stops guessing one account's password;
    - per client IP: stops one machine trying many accounts ("password spraying").
    There is deliberately NO per-account limit across all IPs: anyone could then lock any
    user out by failing on purpose. Only failures count; a success clears that IP+account
    counter. Unknown emails count exactly like wrong passwords, so the 429 reveals nothing
    about which accounts exist.
    """

    def __init__(self, request: Request, email: str) -> None:
        settings = get_settings()
        ip = client_ip(request)
        self.window = float(settings.login_window_seconds)
        self.pair = f"login:{ip}:{email.strip().lower()}"
        self.ip = f"login-ip:{ip}"
        self.limits = ((self.pair, settings.login_max_failures_per_account_ip),
                       (self.ip, settings.login_max_failures_per_ip))

    def check(self) -> None:
        wait = max(limiter.wait(key, limit, self.window) for key, limit in self.limits)
        if wait:
            raise TooManyRequests("Too many login attempts. Please wait and try again.",
                                  details={"retry_after_seconds": math.ceil(wait)})

    def failed(self) -> None:
        for key, _ in self.limits:
            limiter.record(key, self.window)

    def succeeded(self) -> None:
        limiter.clear(self.pair)


def check_registration(request: Request) -> None:
    """Sign-ups per client IP (audit S2). Every attempt counts, successful or not, so a script
    can neither create accounts in bulk nor probe many emails through the 409 answer."""
    settings = get_settings()
    wait = limiter.hit(f"register-ip:{client_ip(request)}", settings.register_max_per_ip,
                       window=float(settings.register_window_seconds))
    if wait:
        raise TooManyRequests("Too many sign-ups from this network. Please try again later.",
                              details={"retry_after_seconds": math.ceil(wait)})


def check_password_reset(request: Request, kind: str) -> None:
    """Reset requests and reset attempts per client IP (every attempt counts). `kind` keeps the
    two counters apart ("forgot" emails, "reset" token submissions)."""
    settings = get_settings()
    wait = limiter.hit(f"pwreset-{kind}-ip:{client_ip(request)}",
                       settings.password_reset_max_per_ip * (1 if kind == "forgot" else 4),
                       window=float(settings.password_reset_window_seconds))
    if wait:
        raise TooManyRequests("Too many password-reset requests. Please wait and try again.",
                              details={"retry_after_seconds": math.ceil(wait)})


def allow_reset_email(email: str) -> bool:
    """At most PASSWORD_RESET_MAX_PER_EMAIL emails per address per window. Over it, the request
    still gets the usual answer (so the limit reveals nothing), but no email is sent."""
    settings = get_settings()
    return not limiter.hit(f"pwreset-email:{email}", settings.password_reset_max_per_email,
                           window=float(settings.password_reset_window_seconds))
