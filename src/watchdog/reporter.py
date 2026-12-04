from datetime import UTC, datetime
from pathlib import Path

START = "<!-- WATCHDOG_STATUS:START -->"
END = "<!-- WATCHDOG_STATUS:END -->"


def update_live_status(readme: Path, results) -> None:
    text = readme.read_text(encoding="utf-8")
    start, end = text.index(START) + len(START), text.index(END)
    rows = ["| Check | Status | Last run |", "|---|---|---|"]
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    rows.extend(f"| {r.target} / {r.check} | {r.status} | {now} |" for r in results)
    readme.write_text(text[:start] + "\n" + "\n".join(rows) + "\n" + text[end:], encoding="utf-8")


def weekly_report(state: dict, results, force: bool = False) -> str | None:
    now = datetime.now(UTC)
    week = f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
    if not force and (now.weekday() != 4 or state.get("last_weekly_report") == week):
        return None
    attention = sum(result.status != "OK" for result in results)
    return f"Weekly watchdog report: {len(results)} checks completed; {attention} need attention."
