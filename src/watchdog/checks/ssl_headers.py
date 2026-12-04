import socket
import ssl
from datetime import UTC, datetime

import requests

from watchdog.models import CheckResult, Target

SECURITY_HEADERS = (
    "Strict-Transport-Security",
    "Content-Security-Policy",
    "X-Content-Type-Options",
)


def check_tls_headers(target: Target, session: requests.Session, state: dict) -> list[CheckResult]:
    host = target.url.host
    results: list[CheckResult] = []
    try:
        context = ssl.create_default_context()
        with socket.create_connection((host, 443), timeout=10) as raw:
            with context.wrap_socket(raw, server_hostname=host) as connection:
                cert = connection.getpeercert()
        expires = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
        days = (expires - datetime.now(UTC)).days
        level = "CRITICAL" if days <= 14 else "WARNING" if days <= 30 else "OK"
        results.append(
            CheckResult(
                target=target.name,
                check="tls",
                status=level,
                message=f"Certificate expires in {days} days",
                details={"days_remaining": days},
            )
        )
    except (OSError, ssl.SSLError, KeyError, ValueError) as exc:
        results.append(
            CheckResult(
                target=target.name,
                check="tls",
                status="ERROR",
                message=f"TLS check failed: {type(exc).__name__}",
            )
        )
    try:
        response = session.get(str(target.url), timeout=15, allow_redirects=True)
        headers = {name: response.headers.get(name) for name in SECURITY_HEADERS}
        previous = state.setdefault("header_snapshots", {}).get(target.name)
        changed = previous is not None and previous != headers
        missing = [name for name, value in headers.items() if not value]
        status = "CRITICAL" if changed else "WARNING" if missing else "OK"
        results.append(
            CheckResult(
                target=target.name,
                check="security_headers",
                status=status,
                message="Header drift detected"
                if changed
                else f"Missing headers: {', '.join(missing)}"
                if missing
                else "Required security headers present",
                details={"headers": headers},
            )
        )
        state["header_snapshots"][target.name] = headers
    except requests.RequestException as exc:
        results.append(
            CheckResult(
                target=target.name,
                check="security_headers",
                status="ERROR",
                message=f"Header check failed: {type(exc).__name__}",
            )
        )
    return results
