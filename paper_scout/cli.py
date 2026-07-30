from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone as datetime_timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .calibration import run_calibration
from .config import Settings
from .notifier import NtfyNotifier
from .opencode import OpenCodeClient, OpenCodeError
from .pipeline import run_daily


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="paper-scout", description="OpenCode + Zotero 每日论文雷达"
    )
    parser.add_argument(
        "--config", type=Path, default=Path("config.toml"), help="配置文件路径"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("doctor", help="检查本机配置")
    subparsers.add_parser("build-profile", help="从 Zotero 重建研究画像")
    test_notification = subparsers.add_parser(
        "test-notification", help="发送一条独立的 ntfy 测试通知"
    )
    test_notification.add_argument(
        "--priority",
        type=int,
        choices=(3, 4, 5),
        default=4,
        help="ntfy 优先级：3=普通，4=高，5=紧急（默认 4）",
    )
    calibrate = subparsers.add_parser(
        "calibrate", help="随机抽取今日论文，根据用户选择校准评分阈值"
    )
    calibrate.add_argument("--date", type=date.fromisoformat)
    calibrate.add_argument("--sample-size", type=int)
    run = subparsers.add_parser("run", help="执行一次抓取、筛选和通知")
    run.add_argument("--date", type=date.fromisoformat)
    run.add_argument("--include-seen", action="store_true", help="调试时重新分析已见论文")
    return parser


def _current_date(settings: Settings) -> date:
    try:
        configured_timezone = ZoneInfo(settings.timezone)
    except ZoneInfoNotFoundError:
        if settings.timezone == "Asia/Shanghai":
            configured_timezone = datetime_timezone(timedelta(hours=8))
        elif settings.timezone in {"UTC", "Etc/UTC"}:
            configured_timezone = datetime_timezone.utc
        else:
            configured_timezone = datetime.now().astimezone().tzinfo
    return datetime.now(configured_timezone).date()


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        settings = Settings.load(args.config)
        if args.command == "doctor":
            problems = settings.validate(require_profile=False)
            profile = "已存在" if settings.profile_file.exists() else "尚未创建"
            print(f"配置：{args.config.resolve()}")
            print(f"研究画像：{profile}（{settings.profile_file}）")
            print(f"启用期刊：{sum(j.enabled for j in settings.journals)}")
            print(
                f"arXiv：{'已开启（' + str(len(settings.arxiv_categories)) + ' 个分类）' if settings.arxiv_enabled else '未开启'}"
            )
            print(f"通知：{'已开启' if settings.notification_enabled else '未开启'}")
            if problems:
                print("\n需要处理：")
                for problem in problems:
                    print(f"- {problem}")
                return 1
            print("\n基础检查通过。")
            return 0

        if args.command == "build-profile":
            problems = settings.validate(require_profile=False)
            if problems:
                raise RuntimeError("\n".join(f"- {item}" for item in problems))
            profile = OpenCodeClient(settings).build_profile()
            settings.profile_file.parent.mkdir(parents=True, exist_ok=True)
            settings.profile_file.write_text(profile, encoding="utf-8")
            print(f"研究画像已保存：{settings.profile_file}")
            return 0

        if args.command == "test-notification":
            NtfyNotifier(settings).send_test(priority=args.priority)
            print("通知测试已发送。")
            print(f"服务器：{settings.ntfy_server}")
            print(f"主题：{settings.ntfy_topic}")
            print(f"优先级：{args.priority}")
            return 0

        run_date = args.date or _current_date(settings)
        if args.command == "calibrate":
            problems = settings.validate(require_profile=True)
            if problems:
                raise RuntimeError("\n".join(f"- {item}" for item in problems))
            result = run_calibration(
                settings,
                args.config.resolve(),
                run_date,
                sample_size=args.sample_size,
            )
            print(
                json.dumps(
                    {key: str(value) for key, value in result.items()},
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        result = run_daily(settings, run_date, include_seen=args.include_seen)
        serializable = {
            key: str(value) if isinstance(value, Path) else value
            for key, value in result.items()
        }
        print(json.dumps(serializable, ensure_ascii=False, indent=2))
        return 0
    except (FileNotFoundError, ValueError, RuntimeError, OpenCodeError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
