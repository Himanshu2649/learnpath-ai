"""Phase 10B: failed-login limits (brute force) without an account-lockout DoS."""

import pytest
from httpx import ASGITransport, AsyncClient

PASSWORD = "correct-horse-battery"


@pytest.fixture
async def from_ip(app):
    """A client whose requests come from `ip` (the address uvicorn would report)."""
    clients = []

    async def _make(ip: str) -> AsyncClient:
        client = AsyncClient(transport=ASGITransport(app=app, client=(ip, 50000),
                                                     raise_app_exceptions=False),
                             base_url="http://test")
        clients.append(client)
        return client

    yield _make
    for client in clients:
        await client.aclose()


@pytest.fixture
def clock(monkeypatch):
    """Controls time.monotonic() inside the limiter, so the window can pass instantly."""
    from app.core import rate_limit

    now = {"t": 10_000.0}
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now["t"])
    return now


async def _login(client, email, password="wrong-password"):
    return await client.post("/api/auth/login", json={"email": email, "password": password})


async def test_five_failures_from_one_ip_block_that_ip_for_that_account(register, from_ip,
                                                                       clock):
    user = await register()
    email = user["user"]["email"]
    attacker = await from_ip("203.0.113.9")
    for _ in range(5):
        assert (await _login(attacker, email)).status_code == 401
    blocked = await _login(attacker, email, PASSWORD)          # even the right password now
    assert blocked.status_code == 429
    body = blocked.json()["error"]
    assert body["code"] == "rate_limited"
    assert body["message"] == "Too many login attempts. Please wait and try again."
    assert body["details"]["retry_after_seconds"] == 900
    assert blocked.headers["Retry-After"] == "900"


async def test_the_real_user_elsewhere_is_not_locked_out(register, from_ip, clock):
    """No account-wide lockout: failures from the attacker's IP don't block the owner."""
    user = await register()
    email = user["user"]["email"]
    attacker, owner = await from_ip("203.0.113.9"), await from_ip("198.51.100.7")
    for _ in range(6):
        await _login(attacker, email)
    response = await _login(owner, email.upper(), PASSWORD)
    assert response.status_code == 200 and response.json()["access_token"]


async def test_one_ip_trying_many_accounts_is_limited(register, from_ip, clock):
    sprayer = await from_ip("203.0.113.50")
    for i in range(20):
        assert (await _login(sprayer, f"victim{i}@example.com")).status_code == 401
    assert (await _login(sprayer, "victim99@example.com")).status_code == 429
    other = await from_ip("203.0.113.51")
    assert (await _login(other, "victim99@example.com")).status_code == 401   # per IP


async def test_unknown_emails_get_exactly_the_same_answers(register, from_ip, clock):
    """The limit mustn't reveal which accounts exist: same statuses and bodies."""
    user = await register()
    real, fake = user["user"]["email"], "nobody-here@example.com"
    a, b = await from_ip("192.0.2.1"), await from_ip("192.0.2.2")
    answers = []
    for client, email in ((a, real), (b, fake)):
        responses = [await _login(client, email) for _ in range(6)]
        answers.append([(r.status_code, r.json()) for r in responses])
    assert answers[0] == answers[1]
    assert [status for status, _ in answers[0]] == [401] * 5 + [429]


async def test_a_successful_login_resets_that_ip_and_account(register, from_ip, clock):
    user = await register()
    email = user["user"]["email"]
    me = await from_ip("198.51.100.20")
    for _ in range(4):
        await _login(me, email)                                 # typos
    assert (await _login(me, email, PASSWORD)).status_code == 200
    for _ in range(4):
        assert (await _login(me, email)).status_code == 401      # a fresh allowance
    assert (await _login(me, email, PASSWORD)).status_code == 200


async def test_the_block_expires_after_the_window(register, from_ip, clock):
    user = await register()
    email = user["user"]["email"]
    attacker = await from_ip("203.0.113.77")
    for _ in range(5):
        await _login(attacker, email)
    clock["t"] += 600
    retry = await _login(attacker, email, PASSWORD)
    assert retry.status_code == 429
    assert retry.json()["error"]["details"]["retry_after_seconds"] == 300   # counts down
    clock["t"] += 301
    assert (await _login(attacker, email, PASSWORD)).status_code == 200


async def test_a_forged_forwarded_for_header_does_not_change_the_ip(register, from_ip, clock):
    """In the app, the client address is what uvicorn reports; X-Forwarded-For is only applied
    by uvicorn for proxies in FORWARDED_ALLOW_IPS (the image trusts only itself)."""
    user = await register()
    email = user["user"]["email"]
    attacker = await from_ip("203.0.113.99")
    for i in range(5):
        await attacker.post("/api/auth/login", json={"email": email, "password": "x"},
                            headers={"X-Forwarded-For": f"10.9.9.{i}"})
    response = await attacker.post("/api/auth/login", json={"email": email, "password": PASSWORD},
                                   headers={"X-Forwarded-For": "10.9.9.200"})
    assert response.status_code == 429


async def test_registration_and_other_endpoints_are_not_affected(client, register, from_ip,
                                                                  clock):
    attacker = await from_ip("203.0.113.10")
    for i in range(25):
        await _login(attacker, f"x{i}@example.com")
    user = await register()                                     # default test client IP
    assert (await client.get("/api/me/profile", headers=user["headers"])).status_code == 200


@pytest.fixture
def behind_proxy(monkeypatch):
    """The app runs behind ONE proxy we control (TRUSTED_PROXY_HOPS=1) whose address is the
    direct connection; the proxy appends the real client to X-Forwarded-For."""
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)


async def test_behind_a_proxy_a_rotating_forged_ip_is_still_blocked(register, from_ip, clock,
                                                                     behind_proxy):
    """Regression (Phase 10I hardening): an attacker forges a new address in front of every
    attempt; the proxy-appended (real) address stays the same, so the limit still applies."""
    user = await register()
    email = user["user"]["email"]
    proxy = await from_ip("10.0.0.5")
    for i in range(5):
        response = await proxy.post("/api/auth/login", json={"email": email, "password": "x"},
                                    headers={"X-Forwarded-For": f"6.6.6.{i}, 198.51.100.7"})
        assert response.status_code == 401
    blocked = await proxy.post("/api/auth/login", json={"email": email, "password": PASSWORD},
                               headers={"X-Forwarded-For": "6.6.6.200, 198.51.100.7"})
    assert blocked.status_code == 429


async def test_behind_a_proxy_different_clients_are_counted_separately(register, from_ip, clock,
                                                                        behind_proxy):
    """Legitimate identification is kept: two real clients behind the same proxy don't share a
    limit, so one attacker can't block everyone else's logins."""
    user = await register()
    email = user["user"]["email"]
    proxy = await from_ip("10.0.0.5")
    for _ in range(5):
        await proxy.post("/api/auth/login", json={"email": email, "password": "x"},
                         headers={"X-Forwarded-For": "198.51.100.7"})
    attacker = await proxy.post("/api/auth/login", json={"email": email, "password": PASSWORD},
                                headers={"X-Forwarded-For": "198.51.100.7"})
    owner = await proxy.post("/api/auth/login", json={"email": email, "password": PASSWORD},
                             headers={"X-Forwarded-For": "198.51.100.8"})
    assert (attacker.status_code, owner.status_code) == (429, 200)


async def test_a_request_that_bypasses_the_proxy_cant_use_the_header(register, from_ip, clock,
                                                                      behind_proxy):
    """Fewer entries than trusted proxies → the direct address, so a caller reaching the app
    directly can't pick an IP either (here: the header is missing on later attempts)."""
    user = await register()
    email = user["user"]["email"]
    direct = await from_ip("203.0.113.50")
    for i in range(5):
        await direct.post("/api/auth/login", json={"email": email, "password": "x"},
                          headers={"X-Forwarded-For": f"6.6.6.{i}"} if i % 2 else {})
    response = await direct.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 429
