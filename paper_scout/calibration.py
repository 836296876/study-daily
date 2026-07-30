from __future__ import annotations

import itertools
import json
import random
import re
import time
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from .config import Settings
from .models import Article, Review
from .opencode import OpenCodeClient, OpenCodeError
from .pipeline import collect_candidates


def _ask_yes_no(prompt: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        value = input(f"{prompt} [{hint}]: ").strip().lower()
        if not value:
            return default
        if value in {"y", "yes"}:
            return True
        if value in {"n", "no"}:
            return False
        print("请输入 y（是）或 n（否），直接回车使用默认选项。")


def _eligible_for_calibration(article: Article) -> bool:
    title = article.title.strip()
    abstract = article.abstract.strip()
    parsed_url = urlparse(article.url)
    placeholder = re.search(
        r"\b(no abstract|abstract unavailable|not available)\b|暂无摘要|无摘要",
        abstract,
        re.IGNORECASE,
    )
    has_identifier = bool(
        article.doi.strip()
        or article.source == "arxiv"
        or article.id.lower().startswith("arxiv:")
    )
    return bool(
        len(title) >= 6
        and len(abstract) >= 40
        and not placeholder
        and parsed_url.scheme in {"http", "https"}
        and parsed_url.netloc
        and has_identifier
    )


def _eligible_for_prescreen(article: Article) -> bool:
    title = article.title.strip()
    parsed_url = urlparse(article.url)
    has_identifier = bool(
        article.doi.strip()
        or article.source == "arxiv"
        or article.id.lower().startswith("arxiv:")
    )
    return bool(
        len(title) >= 6
        and parsed_url.scheme in {"http", "https"}
        and parsed_url.netloc
        and has_identifier
    )


def _balanced_limit(articles: list[Article], limit: int) -> list[Article]:
    """Round-robin journals so one high-volume title does not dominate."""
    groups: dict[str, list[Article]] = {}
    rng = random.SystemRandom()
    for article in articles:
        groups.setdefault(article.journal, []).append(article)
    for group in groups.values():
        rng.shuffle(group)
    chosen: list[Article] = []
    while groups and len(chosen) < limit:
        for journal in list(groups):
            chosen.append(groups[journal].pop())
            if not groups[journal]:
                del groups[journal]
            if len(chosen) >= limit:
                break
    return chosen


def _balanced_scored_limit(
    items: list[tuple[Article, Review]], limit: int
) -> list[tuple[Article, Review]]:
    groups: dict[str, list[tuple[Article, Review]]] = {}
    rng = random.SystemRandom()
    for item in items:
        groups.setdefault(item[0].journal, []).append(item)
    for group in groups.values():
        rng.shuffle(group)
    chosen: list[tuple[Article, Review]] = []
    while groups and len(chosen) < limit:
        for journal in list(groups):
            chosen.append(groups[journal].pop())
            if not groups[journal]:
                del groups[journal]
            if len(chosen) >= limit:
                break
    return chosen


def _prescreen_pool(
    candidates: list[Article],
    pool_size: int,
    max_arxiv_fraction: float,
) -> list[Article]:
    candidates = [item for item in candidates if _eligible_for_prescreen(item)]
    journal_articles = [item for item in candidates if item.source != "arxiv"]
    arxiv_articles = [item for item in candidates if item.source == "arxiv"]
    arxiv_limit = int(pool_size * max_arxiv_fraction)
    if max_arxiv_fraction > 0 and arxiv_articles:
        arxiv_limit = max(1, arxiv_limit)
    arxiv_chosen = _balanced_limit(arxiv_articles, arxiv_limit)
    journal_limit = max(0, pool_size - len(arxiv_chosen))
    chosen = _balanced_limit(journal_articles, journal_limit)
    chosen.extend(arxiv_chosen)
    return chosen


def _related_sample(
    scored: list[tuple[Article, Review]],
    sample_size: int,
    min_relevance: float,
    max_arxiv_fraction: float,
) -> list[tuple[Article, Review]]:
    related = [
        (article, review)
        for article, review in scored
        if review.calibration_eligible
        and review.relevance >= min_relevance
        and _eligible_for_calibration(article)
    ]
    journal_items = [item for item in related if item[0].source != "arxiv"]
    arxiv_items = [item for item in related if item[0].source == "arxiv"]
    arxiv_limit = int(sample_size * max_arxiv_fraction)
    if max_arxiv_fraction > 0 and arxiv_items:
        arxiv_limit = max(1, arxiv_limit)
    arxiv_chosen = _balanced_scored_limit(arxiv_items, arxiv_limit)
    journal_chosen = _balanced_scored_limit(
        journal_items, max(0, sample_size - len(arxiv_chosen))
    )
    chosen = journal_chosen + arxiv_chosen
    random.SystemRandom().shuffle(chosen)
    return chosen


def _format_elapsed(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f} 秒"
    minutes, remaining = divmod(int(round(seconds)), 60)
    if minutes < 60:
        return f"{minutes} 分 {remaining} 秒"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} 小时 {minutes} 分 {remaining} 秒"


def _review_with_recovery(
    client: OpenCodeClient,
    articles: list[Article],
    profile_path: Path,
    translate: bool,
    context: str,
) -> tuple[list[Review], list[str]]:
    try:
        return (
            client.review(
                articles,
                profile_path,
                calibration=True,
                calibration_translate=translate,
            ),
            [],
        )
    except OpenCodeError as error:
        if len(articles) > 1:
            midpoint = len(articles) // 2
            print(
                f"{context} 返回格式不完整，自动拆成 {midpoint} 篇和 "
                f"{len(articles) - midpoint} 篇重试。"
            )
            left_reviews, left_failures = _review_with_recovery(
                client,
                articles[:midpoint],
                profile_path,
                translate,
                context,
            )
            right_reviews, right_failures = _review_with_recovery(
                client,
                articles[midpoint:],
                profile_path,
                translate,
                context,
            )
            return (
                left_reviews + right_reviews,
                left_failures + right_failures,
            )
        article = articles[0]
        message = f"{article.title}｜{error}"
        print(
            f"{context} 单篇重试仍失败，已跳过《{article.title}》，"
            "程序将继续搜集其他论文。"
        )
        return (
            [
                Review(
                    article_id=article.id,
                    selected=False,
                    relevance=0,
                    simplicity=0,
                    interest=0,
                    caveat=str(error),
                    calibration_eligible=False,
                )
            ],
            [message],
        )


def _shorten(text: str, limit: int = 1200) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "……"


def _label_articles(
    articles: list[Article], reviews_by_id: dict[str, Review]
) -> list[tuple[Article, bool]]:
    labeled: list[tuple[Article, bool]] = []
    print("\n请只按你自己的判断回答；程序不会显示 AI 分数。")
    print("y = 值得推送")
    print("n = 不值得推送")
    print("s = 跳过这一篇，不计入本次校准")
    print("q = 提前结束本轮，使用此前已经回答的内容\n")
    for index, article in enumerate(articles, 1):
        review = reviews_by_id[article.id]
        status = {
            "published": "已发表",
            "accepted": "已接受，尚未发表",
            "preprint": "arXiv 预印本",
        }.get(article.publication_status, article.publication_status)
        print("=" * 72)
        print(f"[{index}/{len(articles)}]")
        print(f"原标题：{article.title}")
        print(f"中文标题：{review.title_zh}")
        print(f"{article.journal}｜{status}｜{article.published}")
        print(article.url)
        print(f"\n原文摘要：\n{_shorten(article.abstract)}")
        print(f"\n中文摘要：\n{_shorten(review.abstract_zh)}\n")
        while True:
            answer = input(
                "这篇达到你的推送标准吗？"
                "[y=推送 / n=不推送 / s=跳过 / q=结束]: "
            ).strip().lower()
            if answer in {"y", "yes"}:
                labeled.append((article, True))
                break
            if answer in {"n", "no"}:
                labeled.append((article, False))
                break
            if answer in {"s", "skip", ""}:
                break
            if answer in {"q", "quit", "exit"}:
                return labeled
            print(
                "请输入 y（推送）、n（不推送）、s（跳过本篇）或 q（结束本轮）。"
            )
    return labeled


def _best_thresholds(
    reviews: list[Review],
    labels: list[bool],
    current: tuple[float, float, float],
) -> tuple[tuple[float, float, float], dict[str, int]]:
    values = [step / 2 for step in range(21)]
    best_key: tuple[float, ...] | None = None
    best_thresholds = current
    best_metrics: dict[str, int] = {}
    for thresholds in itertools.product(values, repeat=3):
        predictions = [
            review.relevance >= thresholds[0]
            and review.simplicity >= thresholds[1]
            and review.interest >= thresholds[2]
            for review in reviews
        ]
        tp = sum(prediction and label for prediction, label in zip(predictions, labels))
        fp = sum(prediction and not label for prediction, label in zip(predictions, labels))
        fn = sum(not prediction and label for prediction, label in zip(predictions, labels))
        tn = sum(
            not prediction and not label for prediction, label in zip(predictions, labels)
        )
        # False-positive pushes are weighted twice: an overly noisy daily feed
        # quickly teaches users to ignore it.
        weighted_errors = 2 * fp + fn
        distance = sum(abs(a - b) for a, b in zip(thresholds, current))
        key = (weighted_errors, fp, fn, -tp, distance, -sum(thresholds))
        if best_key is None or key < best_key:
            best_key = key
            best_thresholds = thresholds
            best_metrics = {"tp": tp, "fp": fp, "fn": fn, "tn": tn}
    return best_thresholds, best_metrics


def _write_thresholds(
    config_path: Path, thresholds: tuple[float, float, float]
) -> Path:
    text = config_path.read_text(encoding="utf-8")
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = config_path.parent / "data" / "config-backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / f"config-before-calibration-{timestamp}.toml"
    backup_path.write_text(text, encoding="utf-8")
    for key, value in zip(
        ("min_relevance", "min_simplicity", "min_interest"), thresholds
    ):
        replacement = f"{key} = {value:g}"
        text, count = re.subn(
            rf"(?m)^{re.escape(key)}\s*=\s*[0-9.]+\s*$",
            replacement,
            text,
            count=1,
        )
        if count != 1:
            raise RuntimeError(f"config.toml 中找不到 {key}，未修改配置。")
    config_path.write_text(text, encoding="utf-8")
    return backup_path


def run_calibration(
    settings: Settings,
    config_path: Path,
    run_date: date,
    sample_size: int | None = None,
) -> dict:
    total_started = time.perf_counter()
    sample_size = sample_size or settings.calibration_sample_size
    print(
        "校准不再限制论文必须是当天发表。程序会分时间段向前搜索，"
        "直到获得足够的合格题目；"
    )
    print(
        f"每轮搜索 {settings.calibration_search_window_days} 天，最多回看 "
        f"{settings.calibration_max_search_days} 天、初筛 "
        f"{settings.calibration_max_prescreen_candidates} 篇。窗口暂时没有新文字"
        "不代表程序停止，请不要关闭。本操作不会改动日报去重记录。"
    )
    print(
        "校准中的 arXiv 搜索"
        f"{'已开启' if settings.calibration_include_arxiv else '已关闭'}；"
        "这不会改变每日推送的来源设置。"
    )

    client = OpenCodeClient(settings)
    calibration_batch_size = settings.calibration_batch_size
    failures: list[str] = []
    ai_failures: list[str] = []
    scored: list[tuple[Article, Review]] = []
    analyzed_ids: set[str] = set()
    searched_days = 0
    round_index = 0
    excluded_basic_total = 0
    prescreen_journals = 0
    prescreen_arxiv = 0
    round_records: list[dict] = []
    sample_pairs: list[tuple[Article, Review]] = []

    while (
        len(sample_pairs) < sample_size
        and searched_days < settings.calibration_max_search_days
        and len(scored) < settings.calibration_max_prescreen_candidates
    ):
        round_index += 1
        round_started = time.perf_counter()
        round_days = min(
            settings.calibration_search_window_days,
            settings.calibration_max_search_days - searched_days,
        )
        window_end = run_date - timedelta(days=searched_days)
        window_start = window_end - timedelta(days=round_days - 1)
        print(
            f"\n===== 搜集轮次 {round_index}：{window_start.isoformat()} 至 "
            f"{window_end.isoformat()} ====="
        )
        search_started = time.perf_counter()
        candidates, round_failures = collect_candidates(
            settings,
            window_end,
            include_seen=True,
            lookback_days=round_days,
            progress=print,
            include_arxiv=settings.calibration_include_arxiv,
        )
        search_elapsed = time.perf_counter() - search_started
        failures.extend(
            f"{window_start.isoformat()}..{window_end.isoformat()}｜{failure}"
            for failure in round_failures
        )
        print(
            f"[轮次 {round_index}] 来源搜索完成：取得 {len(candidates)} 条，"
            f"用时 {_format_elapsed(search_elapsed)}。"
        )

        valid_candidates = [
            article
            for article in candidates
            if article.id not in analyzed_ids and _eligible_for_prescreen(article)
        ]
        excluded_basic_total += len(candidates) - len(valid_candidates)
        remaining_budget = (
            settings.calibration_max_prescreen_candidates - len(scored)
        )
        round_pool_size = min(
            settings.calibration_prescreen_pool_size,
            remaining_budget,
        )
        prescreen = _prescreen_pool(
            valid_candidates,
            round_pool_size,
            settings.calibration_max_arxiv_fraction,
        )
        searched_days += round_days
        if not prescreen:
            round_elapsed = time.perf_counter() - round_started
            print(
                f"[轮次 {round_index}] 没有新的可初筛候选，将继续搜索更早日期"
                f"（本轮用时 {_format_elapsed(round_elapsed)}）。"
            )
            round_records.append(
                {
                    "start": window_start.isoformat(),
                    "end": window_end.isoformat(),
                    "candidates": len(candidates),
                    "prescreened": 0,
                    "qualified_total": len(sample_pairs),
                    "elapsed_seconds": round(round_elapsed, 3),
                }
            )
            continue

        analyzed_ids.update(article.id for article in prescreen)
        round_journals = sum(item.source != "arxiv" for item in prescreen)
        round_arxiv = len(prescreen) - round_journals
        prescreen_journals += round_journals
        prescreen_arxiv += round_arxiv
        print(
            f"[轮次 {round_index}] OpenCode 将初筛 {len(prescreen)} 篇："
            f"期刊 {round_journals} 篇，arXiv {round_arxiv} 篇。"
        )
        print(
            "AI 此时只做快速评分、页面核实和必要的摘要补全，不翻译全文摘要；"
            "每批结束前可能暂时没有输出。"
        )

        reviews: list[Review] = []
        batch_count = (
            len(prescreen) + calibration_batch_size - 1
        ) // calibration_batch_size
        ai_started = time.perf_counter()
        for batch_index, start in enumerate(
            range(0, len(prescreen), calibration_batch_size), 1
        ):
            batch = prescreen[start : start + calibration_batch_size]
            batch_started = time.perf_counter()
            print(
                f"[轮次 {round_index}｜AI {batch_index}/{batch_count}] "
                f"正在处理 {len(batch)} 篇论文……",
                flush=True,
            )
            recovered_reviews, recovered_failures = _review_with_recovery(
                client,
                batch,
                settings.profile_file,
                translate=False,
                context=f"[轮次 {round_index}｜AI {batch_index}/{batch_count}]",
            )
            reviews.extend(recovered_reviews)
            ai_failures.extend(recovered_failures)
            batch_elapsed = time.perf_counter() - batch_started
            print(
                f"[轮次 {round_index}｜AI {batch_index}/{batch_count}] 已完成，"
                f"用时 {_format_elapsed(batch_elapsed)}。",
                flush=True,
            )
        ai_elapsed = time.perf_counter() - ai_started

        for article, review in zip(prescreen, reviews, strict=True):
            if review.source_abstract:
                article.abstract = review.source_abstract
            scored.append((article, review))
        sample_pairs = _related_sample(
            scored,
            sample_size,
            settings.calibration_min_prescreen_relevance,
            settings.calibration_max_arxiv_fraction,
        )
        round_elapsed = time.perf_counter() - round_started
        print(
            f"[轮次 {round_index}] AI 初筛用时 {_format_elapsed(ai_elapsed)}；"
            f"当前已有 {len(sample_pairs)}/{sample_size} 篇合格题目；"
            f"本轮总用时 {_format_elapsed(round_elapsed)}。"
        )
        round_records.append(
            {
                "start": window_start.isoformat(),
                "end": window_end.isoformat(),
                "candidates": len(candidates),
                "prescreened": len(prescreen),
                "qualified_total": len(sample_pairs),
                "search_seconds": round(search_elapsed, 3),
                "ai_seconds": round(ai_elapsed, 3),
                "elapsed_seconds": round(round_elapsed, 3),
            }
        )

    screening_elapsed = time.perf_counter() - total_started
    sample = [article for article, _ in sample_pairs]
    verified_count = sum(
        review.calibration_eligible and _eligible_for_calibration(article)
        for article, review in scored
    )
    discarded_unverified = len(scored) - verified_count
    discarded_unrelated = sum(
        review.calibration_eligible
        and _eligible_for_calibration(article)
        and review.relevance < settings.calibration_min_prescreen_relevance
        for article, review in scored
    )
    print(
        f"\n全部搜集与初筛完成，用时 {_format_elapsed(screening_elapsed)}。"
    )
    print(
        f"共向前搜索 {searched_days} 天、AI 初筛 {len(scored)} 篇；"
        f"基础信息不完整的 {excluded_basic_total} 条，"
        f"无法核实论文或摘要的 {discarded_unverified} 篇，"
        f"相关性低于 {settings.calibration_min_prescreen_relevance:g} 分的 "
        f"{discarded_unrelated} 篇，均不展示。"
    )
    if len(sample) < settings.calibration_min_answers:
        raise RuntimeError(
            f"已经搜索到配置的安全上限，但只有 {len(sample)} 篇达到展示条件，"
            f"少于所需的 {settings.calibration_min_answers} 篇。为避免拿无关论文"
            "凑数，本次不开始答题，也不修改配置。可以在 config.toml 中增加 "
            "max_search_days 或 max_prescreen_candidates。"
        )
    if len(sample) < sample_size:
        print(
            f"未达到目标 {sample_size} 篇，但已有 {len(sample)} 篇满足最低校准要求；"
            "程序将使用这些论文，不会拿无关论文凑数。"
        )

    print(
        f"\n开始为最终 {len(sample)} 篇题目生成中文标题和中文摘要。"
        "只有这一阶段会输出完整译文。"
    )
    translation_started = time.perf_counter()
    translated_reviews: list[Review] = []
    translation_batch_count = (
        len(sample) + calibration_batch_size - 1
    ) // calibration_batch_size
    for batch_index, start in enumerate(
        range(0, len(sample), calibration_batch_size), 1
    ):
        batch = sample[start : start + calibration_batch_size]
        batch_started = time.perf_counter()
        print(
            f"[最终翻译 {batch_index}/{translation_batch_count}] "
            f"正在翻译 {len(batch)} 篇论文……",
            flush=True,
        )
        recovered_reviews, recovered_failures = _review_with_recovery(
            client,
            batch,
            settings.profile_file,
            translate=True,
            context=f"[最终翻译 {batch_index}/{translation_batch_count}]",
        )
        translated_reviews.extend(recovered_reviews)
        ai_failures.extend(recovered_failures)
        print(
            f"[最终翻译 {batch_index}/{translation_batch_count}] 已完成，"
            f"用时 {_format_elapsed(time.perf_counter() - batch_started)}。",
            flush=True,
        )

    translated_by_id = {
        review.article_id: review for review in translated_reviews
    }
    for article, review in sample_pairs:
        translated = translated_by_id.get(article.id)
        if (
            translated is None
            or not translated.calibration_eligible
            or not translated.title_zh
            or not translated.abstract_zh
        ):
            review.calibration_eligible = False
            continue
        review.title_zh = translated.title_zh
        review.abstract_zh = translated.abstract_zh
        if translated.source_abstract:
            article.abstract = translated.source_abstract
            review.source_abstract = translated.source_abstract
    sample_pairs = [
        (article, review)
        for article, review in sample_pairs
        if review.calibration_eligible
        and review.title_zh
        and review.abstract_zh
    ]
    translation_elapsed = time.perf_counter() - translation_started
    sample = [article for article, _ in sample_pairs]
    reviews_by_id = {review.article_id: review for _, review in sample_pairs}
    sample_arxiv = sum(article.source == "arxiv" for article in sample)
    print(f"最终翻译阶段用时：{_format_elapsed(translation_elapsed)}。")
    print(
        f"将从达到相关性标准且翻译成功的论文中随机展示 {len(sample)} 篇："
        f"期刊 {len(sample) - sample_arxiv} 篇，arXiv {sample_arxiv} 篇。"
        "AI 分数仍会隐藏。"
    )
    if len(sample) < settings.calibration_min_answers:
        raise RuntimeError(
            f"最终翻译后只有 {len(sample)} 篇可用，少于所需的 "
            f"{settings.calibration_min_answers} 篇。失败条目已经写入诊断记录；"
            "配置未修改。"
        )

    labeling_started = time.perf_counter()
    labeled = _label_articles(sample, reviews_by_id)
    labeling_elapsed = time.perf_counter() - labeling_started
    print(f"\n人工判断阶段用时：{_format_elapsed(labeling_elapsed)}。")
    positives = sum(label for _, label in labeled)
    negatives = len(labeled) - positives
    if len(labeled) < settings.calibration_min_answers:
        raise RuntimeError(
            f"有效回答只有 {len(labeled)} 篇；至少需要 "
            f"{settings.calibration_min_answers} 篇，配置未修改。"
        )
    if not positives or not negatives:
        raise RuntimeError("回答中需要同时包含“值得推送”和“不值得推送”，配置未修改。")

    articles = [article for article, _ in labeled]
    labels = [label for _, label in labeled]
    answered_reviews = [reviews_by_id[article.id] for article in articles]

    current = (
        settings.min_relevance,
        settings.min_simplicity,
        settings.min_interest,
    )
    threshold_started = time.perf_counter()
    thresholds, metrics = _best_thresholds(answered_reviews, labels, current)
    threshold_elapsed = time.perf_counter() - threshold_started
    correct = metrics["tp"] + metrics["tn"]
    print("\n校准结果")
    print(
        f"当前阈值：相关 {current[0]:g}｜简单 {current[1]:g}｜有趣 {current[2]:g}"
    )
    print(
        f"建议阈值：相关 {thresholds[0]:g}｜简单 {thresholds[1]:g}｜"
        f"有趣 {thresholds[2]:g}"
    )
    print(
        f"样本拟合：{correct}/{len(labels)}；误推 {metrics['fp']}，"
        f"漏推 {metrics['fn']}。"
    )
    print(f"阈值计算用时：{_format_elapsed(threshold_elapsed)}。")

    applied = _ask_yes_no("把建议阈值写入 config.toml？", True)
    backup_path: Path | None = None
    config_started = time.perf_counter()
    if applied:
        backup_path = _write_thresholds(config_path, thresholds)
        print(f"新阈值已保存；旧配置备份：{backup_path}")
    else:
        print("已保留原阈值。")
    config_elapsed = time.perf_counter() - config_started
    print(f"配置处理用时：{_format_elapsed(config_elapsed)}。")

    record_started = time.perf_counter()
    record_dir = settings.root / "data" / "calibration"
    record_dir.mkdir(parents=True, exist_ok=True)
    record_path = record_dir / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    record = {
        "date": run_date.isoformat(),
        "failures": failures,
        "ai_failures": ai_failures,
        "searched_days": searched_days,
        "search_start": (
            run_date - timedelta(days=max(0, searched_days - 1))
        ).isoformat(),
        "search_end": run_date.isoformat(),
        "search_rounds": round_records,
        "prescreened": len(scored),
        "prescreen_journals": prescreen_journals,
        "prescreen_arxiv": prescreen_arxiv,
        "displayed": len(sample),
        "displayed_arxiv": sample_arxiv,
        "min_prescreen_relevance": settings.calibration_min_prescreen_relevance,
        "max_arxiv_fraction": settings.calibration_max_arxiv_fraction,
        "include_arxiv": settings.calibration_include_arxiv,
        "calibration_batch_size": calibration_batch_size,
        "current_thresholds": current,
        "suggested_thresholds": thresholds,
        "metrics": metrics,
        "applied": applied,
        "timings": {
            "screening_seconds": round(screening_elapsed, 3),
            "translation_seconds": round(translation_elapsed, 3),
            "labeling_seconds": round(labeling_elapsed, 3),
            "threshold_seconds": round(threshold_elapsed, 3),
            "config_seconds": round(config_elapsed, 3),
        },
        "items": [
            {
                "article": article.to_dict(),
                "user_selected": label,
                "ai_review": asdict(review),
            }
            for (article, label), review in zip(labeled, answered_reviews)
        ],
    }
    record_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    record_elapsed = time.perf_counter() - record_started
    total_elapsed = time.perf_counter() - total_started
    print(f"校准记录保存用时：{_format_elapsed(record_elapsed)}。")
    print(f"本次评分校准总用时：{_format_elapsed(total_elapsed)}。")
    return {
        "answers": len(labeled),
        "positive": positives,
        "negative": negatives,
        "thresholds": thresholds,
        "applied": applied,
        "record": record_path,
        "backup": backup_path,
        "elapsed_seconds": round(total_elapsed, 3),
    }
