from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


class State:
    def __init__(self, path: Path):
        self.path = path
        self.data = {"seen": {}, "runs": []}
        if path.exists():
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        self.data.setdefault("seen", {})
        self.data.setdefault("runs", [])

    def is_seen(self, article_id: str) -> bool:
        return article_id in self.data["seen"]

    def mark_seen(self, article_ids: list[str], run_date: str) -> None:
        for article_id in article_ids:
            self.data["seen"][article_id] = run_date

    def add_run(self, record: dict) -> None:
        self.data["runs"].append(record)
        self.data["runs"] = self.data["runs"][-60:]

    def save(self) -> None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=180)).date().isoformat()
        self.data["seen"] = {
            key: value for key, value in self.data["seen"].items() if value >= cutoff
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary.replace(self.path)

