# API Security Watchdog

![CI](https://github.com/russelryanguevarra-cmyk/api-security-watchdog/actions/workflows/ci.yml/badge.svg)
![Watchdog](https://github.com/russelryanguevarra-cmyk/api-security-watchdog/actions/workflows/watchdog.yml/badge.svg)

A small serverless monitor for API availability and JSON contracts, TLS certificate expiry, security-header drift, and dependency vulnerabilities reported by [OSV.dev](https://osv.dev/). It runs on GitHub Actions and stores its operational state and metrics in Git.

## Architecture

```mermaid
flowchart LR
  A[GitHub Actions schedule] --> B[Watchdog orchestrator]
  B --> C[Uptime and contract checks]
  B --> D[TLS and security headers]
  B --> E[OSV.dev dependency audit]
  C --> F[Incident and metric state in Git]
  D --> F
  E --> F
  B --> G[Telegram notifier]
  F --> H[README live status]
```

## Live Status

<!-- WATCHDOG_STATUS:START -->
| Check | Status | Last run |
|---|---|---|
| GitHub CPython repository / uptime | CRITICAL | 2026-12-09 21:57 UTC |
| GitHub CPython repository / contract | CRITICAL | 2026-12-09 21:57 UTC |
| Open-Meteo forecast / uptime | OK | 2026-12-09 21:57 UTC |
| Open-Meteo forecast / contract | OK | 2026-12-09 21:57 UTC |
| GitHub / tls | OK | 2026-12-09 21:57 UTC |
| GitHub / security_headers | CRITICAL | 2026-12-09 21:57 UTC |
| Python.org / tls | OK | 2026-12-09 21:57 UTC |
| Python.org / security_headers | WARNING | 2026-12-09 21:57 UTC |
| Project dependencies / cve | CRITICAL | 2026-12-09 21:57 UTC |
<!-- WATCHDOG_STATUS:END -->

## Design choices

- **Git as storage:** `data/state.json` and `data/metrics_history.csv` keep the scheduled runner stateless and make changes reviewable. The workflow commits only when monitored state changes.
- **Incident anti-spam:** alerts are sent on incident open, after a configurable reminder cooldown, and on resolution.
- **Credential safety:** Telegram credentials come from environment secrets; error logs omit request URLs and tokens. A failed notification never stops checks, and delivery flags advance only after Telegram confirms success.

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
# PowerShell
$env:PYTHONPATH = "src"; python -m watchdog.main
# macOS/Linux
PYTHONPATH=src python -m watchdog.main
```

Set `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID` to enable alerts. Set `FORCE_REPORT=true` to send the weekly summary outside its normal schedule. Checks use public read-only endpoints; never put credentials in `targets.json`.

## Test and lint

```bash
ruff check .
ruff format --check .
pytest
```

The network-facing checks are tested with mocked HTTP and TLS responses.
