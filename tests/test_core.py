from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from paper_scout.arxiv import ArxivClient
from paper_scout.calibration import (
    _best_thresholds,
    _eligible_for_calibration,
    _prescreen_pool,
    _related_sample,
    _review_with_recovery,
    _write_thresholds,
    run_calibration,
)
from paper_scout.cli import main
from paper_scout.crossref import CrossrefClient, _plain, _published
from paper_scout.models import Article, Journal, Review, SelectedPaper
from paper_scout.notifier import NtfyNotifier
from paper_scout.opencode import (
    OpenCodeClient,
    OpenCodeError,
    _matching_review_payload,
)
from paper_scout.pipeline import (
    _fair_limit,
    _status_order,
    collect_candidates,
    run_daily,
)
from paper_scout.report import write_report
from paper_scout.state import State
from paper_scout.config import Settings


class CrossrefParsingTests(unittest.TestCase):
    def test_plain_removes_jats(self):
        self.assertEqual(_plain("<jats:p>A &amp; <b>B</b></jats:p>"), "A & B")

    def test_published_prefers_online(self):
        item = {
            "published-online": {"date-parts": [[2026, 7, 28]]},
            "issued": {"date-parts": [[2026, 8]]},
        }
        self.assertEqual(_published(item), "2026-07-28")

    def test_accepted_without_publication_is_labeled(self):
        settings = SimpleNamespace(
            mailto="",
            max_per_journal=10,
            crossref_timeout=5,
        )
        item = {
            "DOI": "10.1/accepted",
            "URL": "https://doi.org/10.1/accepted",
            "title": ["Accepted paper"],
            "container-title": ["Journal"],
            "accepted": {"date-parts": [[2026, 7, 28]]},
            "issued": {"date-parts": [[2026, 7, 28]]},
        }
        client = CrossrefClient(settings)
        journal = SimpleNamespace(name="Journal", issn="0000-0000")
        with patch.object(client, "_query_journal", side_effect=[[], [item]]):
            articles = client.fetch_journal(
                journal, date(2026, 7, 28), date(2026, 7, 28)
            )
        self.assertEqual(articles[0].publication_status, "accepted")
        self.assertEqual(articles[0].accepted_date, "2026-07-28")


class ArxivParsingTests(unittest.TestCase):
    def test_atom_entry_becomes_preprint(self):
        xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"
      xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>https://arxiv.org/abs/2607.12345v1</id>
    <published>2026-07-28T10:00:00Z</published>
    <title>A quantum paper</title>
    <summary>An abstract.</summary>
    <author><name>A. Author</name></author>
    <arxiv:primary_category term="cond-mat.mes-hall"/>
    <category term="cond-mat.mes-hall"/>
  </entry>
</feed>"""
        settings = SimpleNamespace(
            arxiv_categories=["cond-mat.mes-hall"],
            arxiv_max_results=10,
            arxiv_timeout=5,
        )
        client = ArxivClient(settings)
        with patch.object(
            client,
            "_get_xml",
            return_value=__import__("xml.etree.ElementTree", fromlist=[""]).fromstring(
                xml
            ),
        ):
            articles = client._fetch_api(
                date(2026, 7, 28), date(2026, 7, 28)
            )
        self.assertEqual(articles[0].publication_status, "preprint")
        self.assertTrue(articles[0].id.startswith("arxiv:"))

    def test_rss_entry_becomes_preprint(self):
        xml = b"""<rss xmlns:arxiv="http://arxiv.org/schemas/atom"
 xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><item>
 <title>RSS paper</title><link>https://arxiv.org/abs/2607.12345</link>
 <description>arXiv:2607.12345v1 Announce Type: new Abstract: The result.</description>
 <guid>oai:arXiv.org:2607.12345v1</guid>
 <category>cond-mat.mes-hall</category>
 <pubDate>Tue, 28 Jul 2026 00:00:00 -0400</pubDate>
 <arxiv:announce_type>new</arxiv:announce_type>
 <dc:creator>A. Author</dc:creator>
 </item></channel></rss>"""
        settings = SimpleNamespace(
            arxiv_categories=["cond-mat.mes-hall"],
            arxiv_max_results=10,
            arxiv_timeout=5,
            mailto="",
        )
        client = ArxivClient(settings)
        with patch.object(
            client,
            "_get_xml",
            return_value=__import__("xml.etree.ElementTree", fromlist=[""]).fromstring(
                xml
            ),
        ):
            articles = client._fetch_rss(
                date(2026, 7, 28), date(2026, 7, 28)
            )
        self.assertEqual(articles[0].title, "RSS paper")
        self.assertEqual(articles[0].abstract, "The result.")

    def test_empty_rss_uses_historical_atom_api(self):
        settings = SimpleNamespace(
            arxiv_categories=["cond-mat.mes-hall"],
            arxiv_max_results=10,
            arxiv_timeout=5,
        )
        client = ArxivClient(settings)
        expected = [
            Article(
                "arxiv:1",
                "Historical paper",
                "arXiv",
                "2026-06-01",
                "https://arxiv.org/abs/1",
                source="arxiv",
            )
        ]
        with (
            patch.object(client, "_fetch_rss", return_value=[]),
            patch.object(client, "_fetch_api", return_value=expected) as api,
        ):
            result = client.fetch(date(2026, 6, 1), date(2026, 6, 30))
        self.assertEqual(result, expected)
        api.assert_called_once()


class CliTimezoneTests(unittest.TestCase):
    def test_embedded_runtime_falls_back_to_utc8_for_shanghai(self):
        settings = SimpleNamespace(timezone="Asia/Shanghai")
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("paper_scout.cli.Settings.load", return_value=settings),
            patch(
                "paper_scout.cli.ZoneInfo",
                side_effect=__import__("zoneinfo").ZoneInfoNotFoundError("missing"),
            ),
            patch(
                "paper_scout.cli.run_daily",
                return_value={
                    "date": "2026-07-28",
                    "markdown_report": Path(directory) / "x.md",
                },
            ) as daily,
        ):
            self.assertEqual(main(["--config", "x.toml", "run"]), 0)
        self.assertIsNotNone(daily.call_args.args[1])


class ConfigurationTests(unittest.TestCase):
    def test_journals_can_be_loaded_from_separate_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "journals.toml").write_text(
                '[[journals]]\nname = "Test Journal"\n'
                'issn = "1234-5678"\nenabled = true\n',
                encoding="utf-8",
            )
            (root / "config.toml").write_text(
                '[general]\njournals_file = "journals.toml"\n'
                "[arxiv]\nenabled = false\n",
                encoding="utf-8",
            )
            settings = Settings.load(root / "config.toml")
        self.assertEqual(settings.journals[0].name, "Test Journal")


class PersistenceTests(unittest.TestCase):
    def test_state_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            state = State(path)
            state.mark_seen(["10.1/test"], "2026-07-28")
            state.save()
            self.assertTrue(State(path).is_seen("10.1/test"))

    def test_report_escapes_html(self):
        with tempfile.TemporaryDirectory() as directory:
            article = Article(
                id="x",
                title="<New>",
                journal="Nature",
                published="2026-07-28",
                url="https://example.test",
            )
            review = Review(
                article_id="x",
                selected=True,
                relevance=9,
                simplicity=7,
                interest=8,
                one_liner="一句话",
                detail="细节",
                why_for_me="相关",
            )
            _, html_path = write_report(
                Path(directory), date(2026, 7, 28), [SelectedPaper(article, review)], 1
            )
            text = html_path.read_text(encoding="utf-8")
            self.assertIn("&lt;New&gt;", text)
            self.assertNotIn("<New>", text)

    def test_report_includes_partial_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            md_path, _ = write_report(
                Path(directory),
                date(2026, 7, 28),
                [],
                0,
                ["Nature: timeout"],
            )
            self.assertIn("结果不完整", md_path.read_text(encoding="utf-8"))

    def test_report_marks_accepted_manuscript(self):
        with tempfile.TemporaryDirectory() as directory:
            article = Article(
                "accepted",
                "Accepted article",
                "Journal",
                "2026-07-28",
                "https://example.test",
                publication_status="accepted",
            )
            review = Review("accepted", True, 9, 8, 8)
            md_path, _ = write_report(
                Path(directory),
                date(2026, 7, 28),
                [SelectedPaper(article, review)],
                1,
            )
            self.assertIn(
                "已接受，尚未发表", md_path.read_text(encoding="utf-8")
            )


class NotificationTests(unittest.TestCase):
    def test_ntfy_payload_includes_requested_priority(self):
        settings = SimpleNamespace(
            notification_enabled=True,
            ntfy_topic="test-topic",
            ntfy_server="https://ntfy.example",
            ntfy_token="",
        )
        with patch("paper_scout.notifier.urllib.request.urlopen") as urlopen:
            NtfyNotifier(settings)._post(
                title="test",
                message="message",
                tags="books",
                priority=4,
            )
        request = urlopen.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["priority"], 4)

    def test_send_test_uses_high_priority(self):
        settings = SimpleNamespace(
            notification_enabled=True,
            ntfy_topic="test-topic",
            ntfy_server="https://ntfy.example",
            ntfy_token="",
        )
        notifier = NtfyNotifier(settings)
        with patch.object(notifier, "_post") as post:
            notifier.send_test()
        self.assertEqual(post.call_args.kwargs["priority"], 4)

    def test_send_test_explains_when_notifications_are_disabled(self):
        settings = SimpleNamespace(
            notification_enabled=False,
            ntfy_topic="",
            ntfy_server="https://ntfy.example",
            ntfy_token="",
        )
        with self.assertRaisesRegex(RuntimeError, "尚未启用"):
            NtfyNotifier(settings).send_test()


class CalibrationTests(unittest.TestCase):
    def test_failed_batch_is_split_and_retried(self):
        articles = [
            Article("a", "Paper A", "J", "2026-07-28", "https://a"),
            Article("b", "Paper B", "J", "2026-07-28", "https://b"),
        ]
        client = Mock()

        def fake_review(batch, *_args, **_kwargs):
            if len(batch) > 1:
                raise OpenCodeError("truncated JSON")
            return [
                Review(
                    batch[0].id,
                    False,
                    5,
                    5,
                    5,
                    calibration_eligible=True,
                )
            ]

        client.review.side_effect = fake_review
        reviews, failures = _review_with_recovery(
            client,
            articles,
            Path("profile.md"),
            translate=False,
            context="[test]",
        )
        self.assertEqual([review.article_id for review in reviews], ["a", "b"])
        self.assertEqual(failures, [])
        self.assertEqual(client.review.call_count, 3)

    def test_calibration_excludes_missing_or_placeholder_abstracts(self):
        good = Article(
            "10.1/good",
            "A valid research article",
            "Journal",
            "2026-07-28",
            "https://doi.org/10.1/good",
            doi="10.1/good",
            abstract="This complete abstract contains enough detail for a useful judgment.",
        )
        missing = Article(
            "10.1/missing",
            "A record without an abstract",
            "Journal",
            "2026-07-28",
            "https://doi.org/10.1/missing",
            doi="10.1/missing",
        )
        placeholder = Article(
            "10.1/placeholder",
            "A record with placeholder text",
            "Journal",
            "2026-07-28",
            "https://doi.org/10.1/placeholder",
            doi="10.1/placeholder",
            abstract="No abstract available for this article at this time.",
        )
        self.assertTrue(_eligible_for_calibration(good))
        self.assertFalse(_eligible_for_calibration(missing))
        self.assertFalse(_eligible_for_calibration(placeholder))

    def test_prescreen_and_final_sample_limit_arxiv(self):
        journals = [
            Article(
                f"10.1/j{index}",
                f"Journal paper {index}",
                f"Journal {index % 3}",
                "2026-07-28",
                f"https://doi.org/10.1/j{index}",
                doi=f"10.1/j{index}",
            )
            for index in range(12)
        ]
        preprints = [
            Article(
                f"arxiv:{index}",
                f"Preprint paper {index}",
                "arXiv",
                "2026-07-28",
                f"https://arxiv.org/abs/{index}",
                abstract="A complete original abstract for calibration and ranking.",
                source="arxiv",
            )
            for index in range(20)
        ]
        pool = _prescreen_pool(journals + preprints, 16, 0.25)
        self.assertLessEqual(sum(item.source == "arxiv" for item in pool), 4)

        scored: list[tuple[Article, Review]] = []
        for article in pool:
            article.abstract = "A complete original abstract for calibration and ranking."
            scored.append(
                (
                    article,
                    Review(
                        article.id,
                        False,
                        8 if article.source == "arxiv" else 7,
                        6,
                        6,
                        title_zh="中文标题",
                        abstract_zh="完整中文摘要",
                        source_abstract=article.abstract,
                        calibration_eligible=True,
                    ),
                )
            )
        sample = _related_sample(scored, 8, 3, 0.25)
        self.assertLessEqual(sum(item[0].source == "arxiv" for item in sample), 2)

    def test_threshold_search_separates_user_choices(self):
        reviews = [
            Review("yes", True, 9, 8, 8),
            Review("no", False, 3, 8, 8),
        ]
        thresholds, metrics = _best_thresholds(reviews, [True, False], (7, 5, 6))
        self.assertGreater(thresholds[0], 3)
        self.assertLessEqual(thresholds[0], 9)
        self.assertEqual(metrics["fp"] + metrics["fn"], 0)

    def test_threshold_write_creates_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.toml"
            config.write_text(
                "[general]\nmin_relevance = 7\nmin_simplicity = 5\n"
                "min_interest = 6\n",
                encoding="utf-8",
            )
            backup = _write_thresholds(config, (8, 6.5, 7))
            updated = config.read_text(encoding="utf-8")
            self.assertIn("min_relevance = 8", updated)
            self.assertIn("min_simplicity = 6.5", updated)
            self.assertTrue(backup.exists())

    def test_calibration_flow_saves_confirmed_thresholds(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            config = root / "config.toml"
            config.write_text(
                "[general]\nmin_relevance = 7\nmin_simplicity = 5\n"
                "min_interest = 6\n",
                encoding="utf-8",
            )
            articles = [
                Article(
                    str(index),
                    f"Paper {index}",
                    "J",
                    "2026-07-28",
                    f"https://example.test/{index}",
                    doi=f"10.1/{index}",
                    abstract="A complete abstract with enough information for calibration.",
                )
                for index in range(8)
            ]
            labels = [
                (article, index < 4) for index, article in enumerate(articles)
            ]
            reviews = [
                Review(
                    article.id,
                    index < 4,
                    9 if index < 4 else 4,
                    8,
                    8,
                    title_zh=f"论文 {index}",
                    abstract_zh="用于评分校准的完整中文摘要。",
                    source_abstract="A complete abstract with enough information.",
                    calibration_eligible=True,
                )
                for index, article in enumerate(articles)
            ]
            settings = SimpleNamespace(
                calibration_sample_size=8,
                calibration_min_answers=8,
                calibration_prescreen_pool_size=8,
                calibration_min_prescreen_relevance=3,
                calibration_max_arxiv_fraction=0.25,
                calibration_search_window_days=30,
                calibration_max_search_days=365,
                calibration_max_prescreen_candidates=240,
                calibration_include_arxiv=False,
                calibration_batch_size=8,
                batch_size=20,
                profile_file=root / "profile.md",
                min_relevance=7,
                min_simplicity=5,
                min_interest=6,
                root=root,
            )
            with (
                patch(
                    "paper_scout.calibration.collect_candidates",
                    return_value=(articles, []),
                ),
                patch(
                    "paper_scout.calibration._label_articles",
                    return_value=labels,
                ) as label_articles,
                patch(
                    "paper_scout.calibration.OpenCodeClient.review",
                    return_value=reviews,
                ),
                patch("paper_scout.calibration._ask_yes_no", return_value=True),
            ):
                result = run_calibration(
                    settings, config, date(2026, 7, 28), sample_size=8
                )
            self.assertTrue(result["applied"])
            self.assertTrue(result["record"].exists())
            self.assertTrue(result["backup"].exists())
            self.assertEqual(
                {article.id for article in label_articles.call_args.args[0]},
                {article.id for article in articles},
            )
            self.assertEqual(
                set(label_articles.call_args.args[1]),
                {article.id for article in articles},
            )

    def test_calibration_continues_into_older_window_until_target(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            config = root / "config.toml"
            config.write_text(
                "[general]\nmin_relevance = 7\nmin_simplicity = 5\n"
                "min_interest = 6\n",
                encoding="utf-8",
            )
            recent = [
                Article(
                    f"recent-{index}",
                    f"Recent paper {index}",
                    "Recent Journal",
                    "2026-07-01",
                    f"https://doi.org/10.1/recent-{index}",
                    doi=f"10.1/recent-{index}",
                    abstract="A complete abstract with enough information for calibration.",
                )
                for index in range(4)
            ]
            older = [
                Article(
                    f"older-{index}",
                    f"Older paper {index}",
                    "Older Journal",
                    "2026-06-01",
                    f"https://doi.org/10.1/older-{index}",
                    doi=f"10.1/older-{index}",
                    abstract="A complete abstract with enough information for calibration.",
                )
                for index in range(4)
            ]
            articles = recent + older
            reviews_by_id = {
                article.id: Review(
                    article.id,
                    False,
                    5,
                    6,
                    6,
                    title_zh="中文标题",
                    abstract_zh="完整中文摘要。",
                    source_abstract=article.abstract,
                    calibration_eligible=True,
                )
                for article in articles
            }
            labels = [
                (article, index < 4) for index, article in enumerate(articles)
            ]
            settings = SimpleNamespace(
                calibration_sample_size=8,
                calibration_min_answers=8,
                calibration_prescreen_pool_size=4,
                calibration_min_prescreen_relevance=3,
                calibration_max_arxiv_fraction=0.25,
                calibration_search_window_days=30,
                calibration_max_search_days=60,
                calibration_max_prescreen_candidates=8,
                calibration_include_arxiv=False,
                calibration_batch_size=4,
                batch_size=20,
                profile_file=root / "profile.md",
                min_relevance=7,
                min_simplicity=5,
                min_interest=6,
                root=root,
            )

            def fake_review(batch, *_args, **_kwargs):
                return [reviews_by_id[article.id] for article in batch]

            with (
                patch(
                    "paper_scout.calibration.collect_candidates",
                    side_effect=[(recent, []), (older, [])],
                ) as collect,
                patch(
                    "paper_scout.calibration.OpenCodeClient.review",
                    side_effect=fake_review,
                ),
                patch(
                    "paper_scout.calibration._label_articles",
                    return_value=labels,
                ),
                patch("paper_scout.calibration._ask_yes_no", return_value=False),
            ):
                result = run_calibration(
                    settings, config, date(2026, 7, 28), sample_size=8
                )
            self.assertEqual(result["answers"], 8)
            self.assertEqual(collect.call_count, 2)
            self.assertEqual(collect.call_args_list[0].kwargs["lookback_days"], 30)
            self.assertLess(
                collect.call_args_list[1].args[1],
                collect.call_args_list[0].args[1],
            )


class FairLimitTests(unittest.TestCase):
    def test_high_volume_journal_does_not_crowd_out_others(self):
        articles = [
            Article(str(i), f"A{i}", "A", "2026-07-28", f"https://a/{i}")
            for i in range(10)
        ]
        articles.append(Article("b", "B", "B", "2026-07-28", "https://b"))
        chosen = _fair_limit(articles, 2)
        self.assertEqual({item.journal for item in chosen}, {"A", "B"})

    def test_publication_status_order(self):
        statuses = ["preprint", "accepted", "published"]
        articles = [
            Article(
                status,
                status,
                "J",
                "2026-07-28",
                "https://example.test",
                publication_status=status,
            )
            for status in statuses
        ]
        ordered = sorted(articles, key=_status_order)
        self.assertEqual(
            [article.publication_status for article in ordered],
            ["published", "accepted", "preprint"],
        )


class OpenCodeParsingTests(unittest.TestCase):
    def _client(self, root: Path) -> OpenCodeClient:
        return OpenCodeClient(
            SimpleNamespace(
                root=root,
                opencode_command="opencode",
                opencode_agent="build",
                opencode_model="",
                opencode_timeout=60,
                min_relevance=7,
                min_simplicity=5,
                min_interest=6,
            )
        )

    def test_review_parses_envelope_and_fills_missing_item(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            profile = root / "profile.md"
            profile.write_text("# profile", encoding="utf-8")
            client = self._client(root)
            output = """<DAILY_PAPER_JSON>
{"reviews":[{"article_id":"a","selected":true,"relevance":9,
"simplicity":8,"interest":7,"one_liner":"一句话","detail":"细节"}]}
</DAILY_PAPER_JSON>"""
            articles = [
                Article("a", "A", "J", "2026-07-28", "https://a"),
                Article("b", "B", "J", "2026-07-28", "https://b"),
            ]
            with patch.object(client, "_run", return_value=output):
                reviews = client.review(articles, profile)
            self.assertTrue(reviews[0].selected)
            self.assertFalse(reviews[1].selected)
            self.assertIn("未返回", reviews[1].caveat)

    def test_review_parser_recovers_json_from_mixed_output(self):
        output = (
            "处理中……\n<DAILY_PAPER_JSON>\n"
            '{"reviews":[{"article_id":"a","selected":false}]}'
            "\n</DAILY_PAPER_JSON>\n完成"
        )
        payload = _matching_review_payload([output], {"a"})
        self.assertIsNotNone(payload)
        self.assertEqual(payload["reviews"][0]["article_id"], "a")

    def test_review_reuses_matching_artifact_after_failed_run(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            profile = root / "profile.md"
            profile.write_text("# profile", encoding="utf-8")
            artifact = root / "data" / "daily-assessment-output.json"
            artifact.parent.mkdir()
            artifact.write_text(
                '<DAILY_PAPER_JSON>{"reviews":[{"article_id":"a",'
                '"selected":false,"relevance":1,"simplicity":2,"interest":3}]}'
                "</DAILY_PAPER_JSON>",
                encoding="utf-8",
            )
            client = self._client(root)
            article = Article("a", "A", "J", "2026-07-28", "https://a")
            with patch.object(client, "_run") as run:
                reviews = client.review([article], profile)
            run.assert_not_called()
            self.assertEqual(reviews[0].article_id, "a")

    def test_calibration_ignores_old_artifact_and_requires_translations(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            profile = root / "profile.md"
            profile.write_text("# profile", encoding="utf-8")
            artifact = root / "data" / "daily-assessment-output.json"
            artifact.parent.mkdir()
            artifact.write_text(
                '{"reviews":[{"article_id":"a","selected":false,'
                '"relevance":1,"simplicity":2,"interest":3}]}',
                encoding="utf-8",
            )
            output = (
                '<DAILY_PAPER_JSON>{"reviews":[{"article_id":"a",'
                '"selected":false,"relevance":4,"simplicity":5,"interest":6,'
                '"title_zh":"中文标题","abstract_zh":"完整中文摘要",'
                '"source_abstract":"Complete original abstract.",'
                '"calibration_eligible":true}]}'
                "</DAILY_PAPER_JSON>"
            )
            client = self._client(root)
            article = Article("a", "A", "J", "2026-07-28", "https://a")
            with patch.object(client, "_run", return_value=output) as run:
                reviews = client.review([article], profile, calibration=True)
            run.assert_called_once()
            self.assertEqual(reviews[0].title_zh, "中文标题")
            self.assertEqual(reviews[0].abstract_zh, "完整中文摘要")

    def test_calibration_prescreen_does_not_require_translation(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            profile = root / "profile.md"
            profile.write_text("# profile", encoding="utf-8")
            output = (
                '<DAILY_PAPER_JSON>{"reviews":[{"article_id":"a",'
                '"selected":false,"relevance":4,"simplicity":5,"interest":6,'
                '"calibration_eligible":true}]}'
                "</DAILY_PAPER_JSON>"
            )
            client = self._client(root)
            article = Article(
                "a",
                "A",
                "J",
                "2026-07-28",
                "https://a",
                abstract="A complete supplied abstract.",
            )
            with patch.object(client, "_run", return_value=output):
                reviews = client.review(
                    [article],
                    profile,
                    calibration=True,
                    calibration_translate=False,
                )
            self.assertTrue(reviews[0].calibration_eligible)
            self.assertEqual(reviews[0].abstract_zh, "")

    def test_profile_error_is_not_saved_as_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self._client(Path(directory))
            with patch.object(
                client, "_run", return_value="<PROFILE_ERROR>连接失败</PROFILE_ERROR>"
            ):
                with self.assertRaises(OpenCodeError):
                    client.build_profile()

    def test_profile_accepts_plugin_formatted_markdown(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self._client(Path(directory))
            output = (
                "已完成分析\n\n## 研究画像：Zotero 库分析\n\n"
                + ("核心主题与实验方法。" * 80)
            )
            with patch.object(client, "_run", return_value=output):
                profile = client.build_profile()
            self.assertTrue(profile.startswith("## 研究画像"))

    def test_multiline_prompt_is_flattened_for_windows_cmd(self):
        with tempfile.TemporaryDirectory() as directory:
            client = self._client(Path(directory))
            completed = SimpleNamespace(returncode=0, stdout="ok", stderr="")
            with patch("paper_scout.opencode.subprocess.run", return_value=completed) as run:
                self.assertEqual(client._run("first line\nsecond line"), "ok")
            command = run.call_args.args[0]
            self.assertEqual(command[-1], "first line second line")
            self.assertEqual(command[-2], "--")

    def test_npm_cmd_resolves_to_native_opencode_exe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            native = root / "node_modules" / "opencode-ai" / "bin" / "opencode.exe"
            native.parent.mkdir(parents=True)
            native.touch()
            client = self._client(root)
            client.settings.opencode_command = str(root / "opencode.cmd")
            self.assertEqual(Path(client._base_command()[0]), native)


class PipelineTests(unittest.TestCase):
    def test_calibration_can_disable_arxiv_without_disabling_daily_setting(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = SimpleNamespace(
                lookback_days=3,
                state_file=Path(directory) / "state.json",
                journals=[],
                arxiv_enabled=True,
                max_candidates=10,
                mailto="",
            )
            with patch("paper_scout.pipeline.ArxivClient.fetch") as fetch:
                candidates, failures = collect_candidates(
                    settings,
                    date(2026, 7, 28),
                    include_seen=True,
                    include_arxiv=False,
                )
        fetch.assert_not_called()
        self.assertEqual(candidates, [])
        self.assertEqual(failures, [])

    def test_source_progress_includes_elapsed_time(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = SimpleNamespace(
                lookback_days=3,
                state_file=Path(directory) / "state.json",
                journals=[Journal("Test Journal", "1234-5678")],
                arxiv_enabled=False,
                max_candidates=10,
                mailto="",
            )
            messages: list[str] = []
            with patch(
                "paper_scout.pipeline.CrossrefClient.fetch_journal",
                return_value=[],
            ):
                collect_candidates(
                    settings,
                    date(2026, 7, 28),
                    include_seen=True,
                    progress=messages.append,
                )
        self.assertTrue(any("用时" in message for message in messages))
        self.assertTrue(any("本时间段候选" in message for message in messages))

    def test_end_to_end_with_fake_network_and_ai(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            config_path = root / "config.toml"
            config_path.write_text(
                """
[general]
state_file = "data/state.json"
profile_file = "data/profile.md"
report_dir = "reports"
max_candidates = 10
batch_size = 5
min_relevance = 7
min_simplicity = 5
min_interest = 6
[crossref]
mailto = "test@example.com"
[arxiv]
enabled = false
[opencode]
command = "opencode"
[notification]
enabled = false
[[journals]]
name = "Nature"
issn = "0028-0836"
""".strip(),
                encoding="utf-8",
            )
            settings = Settings.load(config_path)
            settings.profile_file.parent.mkdir(parents=True)
            settings.profile_file.write_text("# profile", encoding="utf-8")
            article = Article(
                "10.1/test", "A paper", "Nature", "2026-07-28", "https://example.test"
            )
            review = Review(
                article_id=article.id,
                selected=True,
                relevance=9,
                simplicity=7,
                interest=8,
                one_liner="一句话",
                detail="详细介绍",
                why_for_me="直接相关",
            )
            with (
                patch.object(Settings, "validate", return_value=[]),
                patch(
                    "paper_scout.pipeline.CrossrefClient.fetch_journal",
                    return_value=[article],
                ),
                patch(
                    "paper_scout.pipeline.OpenCodeClient.review",
                    return_value=[review],
                ),
                patch("paper_scout.pipeline.NtfyNotifier.send"),
            ):
                result = run_daily(settings, date(2026, 7, 28))
            self.assertEqual(result["selected"], 1)
            self.assertTrue(result["html_report"].exists())
            self.assertTrue(State(settings.state_file).is_seen(article.id))


if __name__ == "__main__":
    unittest.main()
