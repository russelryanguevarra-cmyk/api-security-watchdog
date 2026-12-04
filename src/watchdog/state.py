import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class StateStore:
    def __init__(
        self,
        path: Path = Path("data/state.json"),
        metrics_path: Path = Path("data/metrics_history.csv"),
    ) -> None:
        self.path, self.metrics_path = path, metrics_path
        self.data: dict[str, Any] = {
            "incidents": {},
            "header_snapshots": {},
            "notified_cves": [],
            "last_weekly_report": None,
        }
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            self.data.update(loaded)

    def incident(
        self, key: str, active: bool, message: str, cooldown_hours: int = 24
    ) -> str | None:
        now = datetime.now(UTC).isoformat()
        incidents = self.data["incidents"]
        current = incidents.get(key)
        if active and current is None:
            incidents[key] = {
                "status": "OPEN",
                "message": message,
                "opened_at": now,
                "last_alert_at": now,
            }
            return "OPEN"
        if active and current and current["status"] == "OPEN":
            last = datetime.fromisoformat(current["last_alert_at"])
            if (datetime.now(UTC) - last).total_seconds() >= cooldown_hours * 3600:
                current["last_alert_at"] = now
                return "REMINDER"
            return None
        if not active and current and current["status"] == "OPEN":
            current.update(status="RESOLVED", resolved_at=now)
            return "RESOLVED"
        return None

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    def append_metrics(self, results) -> None:
        self.metrics_path.parent.mkdir(parents=True, exist_ok=True)
        exists = self.metrics_path.exists()
        with self.metrics_path.open("a", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=["timestamp", "target", "check", "status", "latency_ms"]
            )
            if not exists:
                writer.writeheader()
            for result in results:
                writer.writerow(
                    {
                        "timestamp": datetime.now(UTC).isoformat(),
                        "target": result.target,
                        "check": result.check,
                        "status": result.status,
                        "latency_ms": result.latency_ms or "",
                    }
                )
