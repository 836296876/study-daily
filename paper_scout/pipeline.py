from __future__ import annotations

from collections import deque
from collections.abc import Callable
from datetime import date, timedelta
import re
import time

from .arxiv import ArxivClient
from .config import Settings
from .crossref import CrossrefClient
from .models import Article, SelectedPaper
from .notifier import NtfyNotifier
from .opencode import OpenCodeClient
from .report import write_report
from .state import State

_TITLE_KEY_RE = re.compile(r"\W+", re.UNICODE)


def _chunks(values: list[Article], size: int):
    for start in range(0, len(values), size):
        yield values[start : start + size]


def _title_key(title: str) -> str:
    return _TITLE_KEY_RE.sub("", title).casefold()


def _fair_limit(values: list[Article], limit: int) -> list[Article]:
    """Round-robin journals so a high-volume title cannot crowd out all others."""
    buckets: dict[str, deque[Article]] = {}
    for article in sorted(
        values, key=lambda item: (item.journal, item.published, item.title)
    ):
        buckets.setdefault(article.journal, deque()).append(article)
    selected: list[Article] = []
    while buckets and len(selected) < limit:
        for journal in list(buckets):
            selected.append(buckets[journal].popleft())
            if not buckets[journal]:
                del buckets[journal]
            if len(selected) >= limit:
                break
    return selected


def collect_candidates(
    settings: Settings,
    run_date: date,
    include_seen: bool = False,
    lookback_days: int | None = None,
    progress: Callable[[str], None] | None = None,
    include_arxiv: bool | None = None,
) -> tuple[list[Article], list[str]]:
    days = settings.lookback_days if lookback_days is None else max(1, lookback_days)
    start = run_date - timedelta(days=days - 1)
    state = State(settings.state_file)
    crossref = CrossrefClient(settings)
    unique: dict[str, Article] = {}
    failures: list[str] = []
    enabled_journals = [journal for journal in settings.journals if journal.enabled]
    arxiv_active = settings.arxiv_enabled and include_arxiv is not False

    total_sources = len(enabled_journals) + int(arxiv_active)
    source_index = 0
    for journal in enabled_journals:
        source_index += 1
        source_started = time.perf_counter()
        if progress:
            progress(
                f"[搜索 {source_index}/{total_sources}] 正在检查 {journal.name}；"
                "网络较慢时请耐心等待……"
            )
        try:
            articles = crossref.fetch_journal(journal, start, run_date)
        except RuntimeError as error:
            failures.append(f"{journal.name}: {error}")
            if progress:
                elapsed = time.perf_counter() - source_started
                progress(
                    f"  未能读取 {journal.name}，已记录错误并继续"
                    f"（用时 {elapsed:.1f} 秒）。"
                )
            continue
        if progress:
            elapsed = time.perf_counter() - source_started
            progress(
                f"  找到 {len(articles)} 条本时间段候选"
                f"（用时 {elapsed:.1f} 秒）。"
            )
        for article in articles:
            if include_seen or not state.is_seen(article.id):
                unique.setdefault(article.id, article)

    enabled_source_count = len(enabled_journals)
    if arxiv_active:
        enabled_source_count += 1
        source_index += 1
        source_started = time.perf_counter()
        if progress:
            progress(
                f"[搜索 {source_index}/{total_sources}] 正在检查 arXiv；"
                "条目较多时可能需要一会儿……"
            )
        try:
            articles = ArxivClient(settings).fetch(start, run_date)
        except RuntimeError as error:
            failures.append(f"arXiv: {error}")
            if progress:
                elapsed = time.perf_counter() - source_started
                progress(
                    f"  未能读取 arXiv，已记录错误并继续"
                    f"（用时 {elapsed:.1f} 秒）。"
                )
        else:
            if progress:
                elapsed = time.perf_counter() - source_started
                progress(
                    f"  找到 {len(articles)} 条本时间段候选"
                    f"（用时 {elapsed:.1f} 秒）。"
                )
            existing_titles = {_title_key(article.title) for article in unique.values()}
            for article in articles:
                title_key = _title_key(article.title)
                if title_key in existing_titles:
                    continue
                if include_seen or not state.is_seen(article.id):
                    unique.setdefault(article.id, article)
                    existing_titles.add(title_key)

    if enabled_source_count and len(failures) == enabled_source_count:
        raise RuntimeError("全部论文来源抓取失败，为避免误报“今日无论文”，本次运行已中止。")

    return _fair_limit(list(unique.values()), settings.max_candidates), failures


def _status_order(article: Article) -> int:
    return {"published": 0, "accepted": 1, "preprint": 2}.get(
        article.publication_status, 3
    )


def run_daily(settings: Settings, run_date: date, include_seen: bool = False) -> dict:
    problems = settings.validate(require_profile=True)
    if problems:
        raise RuntimeError("\n".join(f"- {problem}" for problem in problems))

    candidates, failures = collect_candidates(settings, run_date, include_seen)
    state = State(settings.state_file)
    client = OpenCodeClient(settings)
    selected: list[SelectedPaper] = []
    for batch in _chunks(candidates, settings.batch_size):
        reviews = client.review(batch, settings.profile_file)
        for article, review in zip(batch, reviews, strict=True):
            passes = (
                review.relevance >= settings.min_relevance
                and review.simplicity >= settings.min_simplicity
                and review.interest >= settings.min_interest
            )
            if review.selected and passes:
                selected.append(SelectedPaper(article=article, review=review))

    selected.sort(
        key=lambda item: (
            _status_order(item.article),
            -item.review.relevance,
            -item.review.interest,
            -item.review.simplicity,
        ),
    )
    md_path, html_path = write_report(
        settings.report_dir, run_date, selected, len(candidates), failures
    )
    NtfyNotifier(settings).send(selected, run_date.isoformat())

    state.mark_seen([article.id for article in candidates], run_date.isoformat())
    state.add_run(
        {
            "date": run_date.isoformat(),
            "candidates": len(candidates),
            "selected": len(selected),
            "failures": failures,
            "report": str(md_path),
        }
    )
    state.save()
    return {
        "date": run_date.isoformat(),
        "candidates": len(candidates),
        "selected": len(selected),
        "failures": failures,
        "markdown_report": md_path,
        "html_report": html_path,
    }
