from flask import Flask

from web import rate_limit


def make_client(monkeypatch, limit="3"):
    monkeypatch.setenv("K_SERVICE", "aruuz-nigar")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", limit)
    app = Flask(__name__)
    rate_limit.install(app)
    app.add_url_rule("/api/x", "x", lambda: "ok")
    app.add_url_rule("/heartbeat", "beat", lambda: "")
    return app.test_client()


def test_floods_are_refused_even_with_a_made_up_address(monkeypatch):
    client = make_client(monkeypatch)
    codes = [client.get("/api/x", headers={"X-Forwarded-For": f"1.2.3.{i}, 203.0.113.7"}).status_code for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    blocked = client.get("/api/x", headers={"X-Forwarded-For": "203.0.113.7"})
    assert int(blocked.headers["Retry-After"]) > 0
    assert client.get("/api/x", headers={"X-Forwarded-For": "203.0.113.8"}).status_code == 200
    assert client.get("/heartbeat", headers={"X-Forwarded-For": "203.0.113.7"}).status_code == 200


def test_can_be_switched_off(monkeypatch):
    client = make_client(monkeypatch, "0")
    assert all(client.get("/api/x").status_code == 200 for _ in range(10))


def test_opens_again_after_the_window():
    limiter = rate_limit.RateLimiter(1)
    assert limiter.wait("a", 0) == 0
    assert limiter.wait("a", 30) == 30
    assert limiter.wait("a", 60) == 0
