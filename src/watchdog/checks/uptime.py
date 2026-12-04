from time import perf_counter

import requests

from watchdog.models import CheckResult, Target


def check_uptime(
    target: Target, session: requests.Session
) -> tuple[CheckResult, requests.Response | None]:
    start = perf_counter()
    try:
        response = session.get(
            str(target.url), timeout=15, headers={"User-Agent": "api-security-watchdog/0.1"}
        )
        latency = (perf_counter() - start) * 1000
        if response.status_code != target.expected_status:
            return CheckResult(
                target=target.name,
                check="uptime",
                status="CRITICAL",
                message=f"Expected HTTP {target.expected_status}, got {response.status_code}",
                latency_ms=latency,
            ), response
        status = "WARNING" if latency > target.latency_warning_ms else "OK"
        return CheckResult(
            target=target.name,
            check="uptime",
            status=status,
            message="HTTP status matched" if status == "OK" else "Latency exceeded threshold",
            latency_ms=latency,
        ), response
    except requests.RequestException as exc:
        return CheckResult(
            target=target.name,
            check="uptime",
            status="ERROR",
            message=f"Request failed: {type(exc).__name__}",
        ), None
