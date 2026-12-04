import re

import requests

from watchdog.models import CheckResult, Target

REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)\s*(?:#.*)?$")
OSV_QUERY_BATCH = "https://api.osv.dev/v1/querybatch"


def parse_requirements(path: str) -> list[tuple[str, str]]:
    packages = []
    for line in open(path, encoding="utf-8"):
        match = REQUIREMENT.match(line)
        if match:
            packages.append((match.group(1), match.group(2)))
    return packages


def check_vulnerabilities(target: Target, state: dict, session: requests.Session) -> CheckResult:
    packages = parse_requirements(target.requirements or "requirements.txt")
    queries = [
        {"package": {"name": name, "ecosystem": "PyPI"}, "version": version}
        for name, version in packages
    ]
    try:
        response = session.post(OSV_QUERY_BATCH, json={"queries": queries}, timeout=20)
        response.raise_for_status()
        findings = []
        active_findings = []
        notified = set(state.setdefault("notified_cves", []))
        for package, result in zip(packages, response.json().get("results", []), strict=False):
            for vulnerability in result.get("vulns", []):
                identifier = vulnerability.get("id", "unknown")
                active_findings.append({"package": package[0], "id": identifier})
                if identifier not in notified:
                    findings.append({"package": package[0], "id": identifier})
                    notified.add(identifier)
        state["notified_cves"] = sorted(notified)
        return CheckResult(
            target=target.name,
            check="cve",
            status="CRITICAL" if active_findings else "OK",
            message=f"{len(findings)} new vulnerability finding(s)",
            details={"findings": findings, "active_findings": active_findings},
        )
    except (requests.RequestException, ValueError, KeyError) as exc:
        return CheckResult(
            target=target.name,
            check="cve",
            status="ERROR",
            message=f"OSV query failed: {type(exc).__name__}",
        )
