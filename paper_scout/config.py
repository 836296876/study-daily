from __future__ import annotations

import os
import re
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .models import Journal

_ENV_RE = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")


def _env(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    match = _ENV_RE.match(value)
    return os.environ.get(match.group(1), "") if match else value


@dataclass(slots=True)
class Settings:
    root: Path
    timezone: str
    language: str
    lookback_days: int
    max_candidates: int
    batch_size: int
    min_relevance: float
    min_simplicity: float
    min_interest: float
    max_notifications: int
    state_file: Path
    profile_file: Path
    report_dir: Path
    mailto: str
    crossref_timeout: int
    max_per_journal: int
    arxiv_enabled: bool
    arxiv_categories: list[str]
    arxiv_timeout: int
    arxiv_max_results: int
    opencode_command: str
    opencode_model: str
    opencode_agent: str
    opencode_timeout: int
    notification_enabled: bool
    ntfy_server: str
    ntfy_topic: str
    ntfy_token: str
    calibration_sample_size: int
    calibration_min_answers: int
    calibration_prescreen_pool_size: int
    calibration_min_prescreen_relevance: float
    calibration_max_arxiv_fraction: float
    calibration_search_window_days: int
    calibration_max_search_days: int
    calibration_max_prescreen_candidates: int
    calibration_include_arxiv: bool
    calibration_batch_size: int
    journals: list[Journal]

    @classmethod
    def load(cls, path: Path) -> "Settings":
        path = path.resolve()
        if not path.exists():
            raise FileNotFoundError(
                f"找不到配置文件：{path}\n请先复制 config.example.toml 为 config.toml。"
            )
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
        root = path.parent
        general = raw.get("general", {})
        crossref = raw.get("crossref", {})
        arxiv = raw.get("arxiv", {})
        opencode = raw.get("opencode", {})
        notification = raw.get("notification", {})
        calibration = raw.get("calibration", {})

        def rel(value: str) -> Path:
            candidate = Path(_env(value))
            return candidate if candidate.is_absolute() else root / candidate

        journals_raw = raw.get("journals", [])
        journals_file = str(general.get("journals_file", "")).strip()
        if journals_file:
            journals_path = rel(journals_file)
            if not journals_path.exists():
                raise FileNotFoundError(f"找不到期刊配置文件：{journals_path}")
            with journals_path.open("rb") as handle:
                journals_raw = tomllib.load(handle).get("journals", [])

        journals = [
            Journal(
                name=str(item["name"]),
                issn=str(item["issn"]),
                enabled=bool(item.get("enabled", True)),
            )
            for item in journals_raw
        ]
        if not journals and not bool(arxiv.get("enabled", True)):
            raise ValueError("至少需要启用一个期刊或 arXiv 来源。")

        return cls(
            root=root,
            timezone=str(general.get("timezone", "Asia/Shanghai")),
            language=str(general.get("language", "zh-CN")),
            lookback_days=max(1, int(general.get("lookback_days", 3))),
            max_candidates=max(1, int(general.get("max_candidates", 250))),
            batch_size=max(1, int(general.get("batch_size", 20))),
            min_relevance=float(general.get("min_relevance", 7)),
            min_simplicity=float(general.get("min_simplicity", 5)),
            min_interest=float(general.get("min_interest", 6)),
            max_notifications=max(1, int(general.get("max_notifications", 8))),
            state_file=rel(str(general.get("state_file", "data/state.json"))),
            profile_file=rel(str(general.get("profile_file", "data/research-profile.md"))),
            report_dir=rel(str(general.get("report_dir", "reports"))),
            mailto=str(_env(crossref.get("mailto", ""))),
            crossref_timeout=max(5, int(crossref.get("timeout_seconds", 30))),
            max_per_journal=max(1, int(crossref.get("max_per_journal", 100))),
            arxiv_enabled=bool(arxiv.get("enabled", True)),
            arxiv_categories=[
                str(value).strip()
                for value in arxiv.get(
                    "categories",
                    [
                        "cond-mat.mes-hall",
                        "cond-mat.str-el",
                        "cond-mat.mtrl-sci",
                        "physics.optics",
                        "quant-ph",
                    ],
                )
                if str(value).strip()
            ],
            arxiv_timeout=max(5, int(arxiv.get("timeout_seconds", 30))),
            arxiv_max_results=max(1, int(arxiv.get("max_results", 100))),
            opencode_command=str(_env(opencode.get("command", "opencode"))),
            opencode_model=str(_env(opencode.get("model", ""))),
            opencode_agent=str(opencode.get("agent", "")),
            opencode_timeout=max(60, int(opencode.get("timeout_seconds", 1800))),
            notification_enabled=bool(notification.get("enabled", False)),
            ntfy_server=str(_env(notification.get("server", "https://ntfy.sh"))).rstrip("/"),
            ntfy_topic=str(_env(notification.get("topic", ""))),
            ntfy_token=str(_env(notification.get("token", ""))),
            calibration_sample_size=max(
                6, int(calibration.get("sample_size", 24))
            ),
            calibration_min_answers=max(
                4, int(calibration.get("min_answers", 8))
            ),
            calibration_prescreen_pool_size=max(
                12, int(calibration.get("prescreen_pool_size", 60))
            ),
            calibration_min_prescreen_relevance=max(
                0.0,
                min(
                    10.0,
                    float(calibration.get("min_prescreen_relevance", 3)),
                ),
            ),
            calibration_max_arxiv_fraction=max(
                0.0,
                min(
                    1.0,
                    float(calibration.get("max_arxiv_fraction", 0.25)),
                ),
            ),
            calibration_search_window_days=max(
                1, int(calibration.get("search_window_days", 30))
            ),
            calibration_max_search_days=max(
                1, int(calibration.get("max_search_days", 365))
            ),
            calibration_max_prescreen_candidates=max(
                12, int(calibration.get("max_prescreen_candidates", 240))
            ),
            calibration_include_arxiv=bool(
                calibration.get("include_arxiv", False)
            ),
            calibration_batch_size=max(
                1, min(8, int(calibration.get("batch_size", 4)))
            ),
            journals=journals,
        )

    def validate(self, require_profile: bool = False) -> list[str]:
        problems: list[str] = []
        command_path = Path(self.opencode_command)
        try:
            command_exists = command_path.exists()
        except OSError:
            # Sandboxed launchers may be unable to stat an otherwise valid
            # executable outside the project. The real invocation will still
            # provide a precise error if it is inaccessible.
            command_exists = command_path.is_absolute()
        if not command_exists and shutil.which(self.opencode_command) is None:
            problems.append(f"找不到 OpenCode 命令：{self.opencode_command}")
        if require_profile and not self.profile_file.exists():
            problems.append("研究画像不存在；请先运行 build-profile。")
        if self.notification_enabled and not self.ntfy_topic:
            problems.append("通知已开启，但 [notification].topic 为空。")
        if not any(j.enabled for j in self.journals) and not self.arxiv_enabled:
            problems.append("没有启用任何期刊或 arXiv 来源。")
        if self.arxiv_enabled and not self.arxiv_categories:
            problems.append("arXiv 已开启，但 categories 为空。")
        for label, value in (
            ("min_relevance", self.min_relevance),
            ("min_simplicity", self.min_simplicity),
            ("min_interest", self.min_interest),
        ):
            if not 0 <= value <= 10:
                problems.append(f"{label} 必须在 0 到 10 之间。")
        return problems
