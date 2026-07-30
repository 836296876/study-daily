from __future__ import annotations

import json
import urllib.error
import urllib.request

from .config import Settings
from .models import SelectedPaper


def _status_label(status: str) -> str:
    return {
        "published": "已发表",
        "accepted": "已接受，尚未发表",
        "preprint": "arXiv 预印本",
    }.get(status, "状态未知")


class NtfyNotifier:
    def __init__(self, settings: Settings):
        self.settings = settings

    def send(self, papers: list[SelectedPaper], report_date: str) -> None:
        if not self.settings.notification_enabled:
            return
        if not papers:
            self._post(
                title=f"{report_date} 每日论文",
                message="今天没有论文同时满足相关、简单、有趣三个阈值。",
                tags="books",
                priority=4,
            )
            return
        count = min(len(papers), self.settings.max_notifications)
        published_count = sum(
            paper.article.publication_status == "published" for paper in papers
        )
        self._post(
            title=f"{report_date} 每日论文",
            message=(
                f"今天选出 {len(papers)} 篇，其中已发表 {published_count} 篇；"
                f"下面按发表状态和评分推送前 {count} 篇。"
            ),
            tags="books,sparkles",
            priority=4,
        )
        for paper in papers[:count]:
            article, review = paper.article, paper.review
            message = (
                f"{review.one_liner}\n\n{review.detail}\n\n"
                f"为什么适合我：{review.why_for_me}\n"
                f"评分：相关 {review.relevance:g}｜简单 {review.simplicity:g}｜"
                f"有趣 {review.interest:g}\n证据：{review.evidence_level}"
            )
            self._post(
                title=(
                    f"[{_status_label(article.publication_status)}] "
                    f"{article.journal}｜{article.title}"
                ),
                message=message[:3800],
                tags="microscope",
                click=article.url,
            )

    def send_test(self, priority: int = 4) -> None:
        if not self.settings.notification_enabled:
            raise RuntimeError(
                "ntfy 通知尚未启用。请重新运行一键配置并选择启用通知。"
            )
        if not self.settings.ntfy_topic:
            raise RuntimeError("config.toml 中的 ntfy 主题为空。")
        self._post(
            title="Daily Paper Scout 通知测试",
            message=(
                "测试成功：电脑已经能够向这个 ntfy 主题发送通知。\n\n"
                "若消息只出现在 ntfy 应用内、手机顶部没有横幅，请检查 "
                "High priority 通知渠道是否允许“悬浮通知/在屏幕上弹出”。"
            ),
            tags="white_check_mark,bell",
            priority=priority,
        )

    def _post(
        self,
        title: str,
        message: str,
        tags: str,
        click: str | None = None,
        priority: int = 3,
    ) -> None:
        payload = {
            "topic": self.settings.ntfy_topic,
            "title": title,
            "message": message,
            "tags": tags.split(","),
            "markdown": True,
            "priority": priority,
        }
        if click:
            payload["click"] = click
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if self.settings.ntfy_token:
            headers["Authorization"] = f"Bearer {self.settings.ntfy_token}"
        request = urllib.request.Request(
            self.settings.ntfy_server,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=30):
                pass
        except urllib.error.URLError as error:
            raise RuntimeError(f"ntfy 通知发送失败：{error}") from error
