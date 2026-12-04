import logging

import requests

from watchdog.checks.contract import check_contract
from watchdog.checks.cve import check_vulnerabilities
from watchdog.checks.ssl_headers import check_tls_headers
from watchdog.models import Target
from watchdog.notifier import send_telegram
from watchdog.state import StateStore


class Response:
    status_code = 200
    headers = {"Strict-Transport-Security": "max-age=31536000", "X-Content-Type-Options": "nosniff"}

    def json(self):
        return {
            "full_name": "python/cpython",
            "html_url": "https://github.com/python/cpython",
            "default_branch": "main",
        }

    def raise_for_status(self):
        return None


def test_contract_detects_breaking_change():
    target = Target(
        name="GitHub", kind="api", url="https://api.github.com", contract="github_repository"
    )
    result = check_contract(target, Response())
    assert result.status == "OK"

    class Broken(Response):
        def json(self):
            return {"full_name": "missing fields"}

    assert check_contract(target, Broken()).status == "CRITICAL"


def test_tls_expiry_and_header_drift(monkeypatch):
    import watchdog.checks.ssl_headers as module

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def getpeercert(self):
            return {"notAfter": "Jan 01 00:00:00 2027 GMT"}

    class Context:
        def wrap_socket(self, raw, server_hostname):
            return Socket()

    monkeypatch.setattr(module.ssl, "create_default_context", lambda: Context())
    monkeypatch.setattr(module.socket, "create_connection", lambda *a, **k: Socket())
    target = Target(name="site", kind="domain", url="https://example.com")
    state = {"header_snapshots": {"site": {"Strict-Transport-Security": "old"}}}
    result = check_tls_headers(
        target, type("Session", (), {"get": lambda *a, **k: Response()})(), state
    )
    assert result[0].status == "WARNING"
    assert result[1].status == "CRITICAL"


def test_osv_new_cve_only_once(tmp_path, monkeypatch):
    req = tmp_path / "requirements.txt"
    req.write_text("sample==1.0\n")
    monkeypatch.setattr("watchdog.checks.cve.parse_requirements", lambda _: [("sample", "1.0")])

    class Session:
        def post(self, *a, **k):
            return type(
                "R",
                (),
                {
                    "raise_for_status": lambda self: None,
                    "json": lambda self: {"results": [{"vulns": [{"id": "CVE-1"}]}]},
                },
            )()

    target = Target(name="deps", kind="dependencies", requirements=str(req))
    state = {}
    assert check_vulnerabilities(target, state, Session()).status == "CRITICAL"
    repeated = check_vulnerabilities(target, state, Session())
    assert repeated.status == "CRITICAL"
    assert repeated.details["findings"] == []


def test_incident_open_repeat_resolve(tmp_path):
    store = StateStore(tmp_path / "state.json", tmp_path / "metrics.csv")
    assert store.incident("api", True, "down") == "OPEN"
    assert store.incident("api", True, "down") is None
    assert store.incident("api", False, "up") == "RESOLVED"


def test_telegram_failure_does_not_log_token(monkeypatch, caplog):
    token = "private-test-token"
    monkeypatch.setenv("TELEGRAM_TOKEN", token)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")

    def fail(*args, **kwargs):
        raise requests.ConnectionError(f"failed for {args[0]}")

    monkeypatch.setattr("watchdog.notifier.requests.post", fail)
    with caplog.at_level(logging.WARNING):
        assert send_telegram("test") is False
    assert token not in caplog.text
