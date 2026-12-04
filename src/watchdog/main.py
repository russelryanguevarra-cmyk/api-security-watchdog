import logging
import os
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import requests

from watchdog.checks.contract import check_contract
from watchdog.checks.cve import check_vulnerabilities
from watchdog.checks.ssl_headers import check_tls_headers
from watchdog.checks.uptime import check_uptime
from watchdog.models import CheckResult, TargetConfig
from watchdog.notifier import send_telegram
from watchdog.reporter import update_live_status, weekly_report
from watchdog.state import StateStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def run(
    config_path: Path = Path("config/targets.json"),
    readme: Path = Path("README.md"),
    store: StateStore | None = None,
    session: requests.Session | None = None,
) -> list[CheckResult]:
    config = TargetConfig.model_validate_json(config_path.read_text(encoding="utf-8"))
    store = store or StateStore()
    session = session or requests.Session()
    cves_before_run = set(store.data.get("notified_cves", []))
    results: list[CheckResult] = []
    for target in config.targets:
        try:
            if target.kind == "api":
                uptime, response = check_uptime(target, session)
                results.append(uptime)
                if target.contract:
                    results.append(check_contract(target, response))
            elif target.kind == "domain":
                results.extend(check_tls_headers(target, session, store.data))
            else:
                results.append(check_vulnerabilities(target, store.data, session))
        except Exception as exc:
            logging.exception("Check failed for target %s", target.name)
            results.append(
                CheckResult(
                    target=target.name,
                    check=target.kind,
                    status="ERROR",
                    message=f"Unhandled error: {type(exc).__name__}",
                )
            )
    for result in results:
        key = f"{result.target}:{result.check}"
        previous_incident = deepcopy(store.data["incidents"].get(key))
        transition = store.incident(
            key, result.status in {"WARNING", "CRITICAL", "ERROR"}, result.message
        )
        if transition in {"OPEN", "REMINDER"}:
            message = f"<b>{transition}: {result.target} / {result.check}</b>\n{result.message}"
            if result.check == "cve" and result.details.get("findings"):
                identifiers = ", ".join(item["id"] for item in result.details["findings"])
                message += f"\nNew findings: {identifiers}"
            if not send_telegram(message):
                if previous_incident is None:
                    store.data["incidents"].pop(key, None)
                else:
                    store.data["incidents"][key] = previous_incident
                if result.check == "cve":
                    store.data["notified_cves"] = sorted(cves_before_run)
        elif transition == "RESOLVED":
            if not send_telegram(f"<b>RESOLVED: {result.target} / {result.check}</b>"):
                store.data["incidents"][key] = previous_incident
    report = weekly_report(
        store.data, results, os.getenv("FORCE_REPORT", "false").lower() == "true"
    )
    if report and send_telegram(report):
        now = datetime.now(UTC).isocalendar()
        store.data["last_weekly_report"] = f"{now.year}-W{now.week:02d}"
    update_live_status(readme, results)
    store.append_metrics(results)
    store.save()
    return results


if __name__ == "__main__":
    run()
