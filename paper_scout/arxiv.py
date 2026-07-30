from __future__ import annotations

import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from email.utils import parsedate_to_datetime

from .config import Settings
from .models import Article

_ATOM = "http://www.w3.org/2005/Atom"
_ARXIV = "http://arxiv.org/schemas/atom"
_DC = "http://purl.org/dc/elements/1.1/"
_WS_RE = re.compile(r"\s+")


def _text(element: ET.Element, path: str, default: str = "") -> str:
    found = element.find(path)
    if found is None or found.text is None:
        return default
    return _WS_RE.sub(" ", found.text).strip()


class ArxivClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    def fetch(self, start: date, end: date) -> list[Article]:
        try:
            articles = self._fetch_rss(start, end)
        except RuntimeError:
            return self._fetch_api(start, end)
        # RSS contains only the latest announcement feed. Historical calibration
        # windows therefore need the Atom API even when RSS itself is reachable.
        return articles or self._fetch_api(start, end)

    def _fetch_rss(self, start: date, end: date) -> list[Article]:
        unique: dict[str, Article] = {}
        failures: list[str] = []
        for index, category in enumerate(self.settings.arxiv_categories):
            if index:
                time.sleep(1)
            encoded = urllib.parse.quote(category, safe=".-")
            url = f"https://rss.arxiv.org/rss/{encoded}"
            try:
                root = self._get_xml(url, attempts=2)
            except RuntimeError as error:
                failures.append(f"{category}: {error}")
                continue
            for item in root.findall("./channel/item"):
                announce_type = _text(item, f"{{{_ARXIV}}}announce_type").lower()
                if announce_type and announce_type not in {"new", "cross"}:
                    continue
                raw_date = _text(item, "pubDate")
                try:
                    submitted = parsedate_to_datetime(raw_date).date().isoformat()
                except (TypeError, ValueError, OverflowError):
                    continue
                if not start.isoformat() <= submitted <= end.isoformat():
                    continue
                arxiv_url = _text(item, "link")
                guid = _text(item, "guid")
                arxiv_id = (
                    guid.rsplit(":", 1)[-1]
                    if guid
                    else arxiv_url.rstrip("/").rsplit("/", 1)[-1]
                )
                description = _text(item, "description")
                description = re.sub(
                    r"^arXiv:\S+\s+Announce Type:\s*\S+\s+Abstract:\s*",
                    "",
                    description,
                    flags=re.IGNORECASE,
                )
                categories = [
                    _text(node, ".")
                    for node in item.findall("category")
                    if _text(node, ".")
                ]
                primary_category = categories[0] if categories else category
                article = Article(
                    id=f"arxiv:{arxiv_id.lower()}",
                    title=_text(item, "title"),
                    journal=f"arXiv · {primary_category}",
                    published=submitted,
                    url=arxiv_url,
                    abstract=description,
                    authors=[_text(item, f"{{{_DC}}}creator")]
                    if _text(item, f"{{{_DC}}}creator")
                    else [],
                    article_type="preprint",
                    publisher="arXiv",
                    publication_status="preprint",
                    source="arxiv",
                )
                if article.title and arxiv_id:
                    unique.setdefault(article.id, article)
        if not unique and failures:
            raise RuntimeError("；".join(failures))
        articles = sorted(
            unique.values(), key=lambda article: article.published, reverse=True
        )
        return articles[: self.settings.arxiv_max_results]

    def _fetch_api(self, start: date, end: date) -> list[Article]:
        category_query = " OR ".join(
            f"cat:{category}" for category in self.settings.arxiv_categories
        )
        submitted_range = (
            f"submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
        )
        params = {
            "search_query": f"({category_query}) AND {submitted_range}",
            "start": "0",
            "max_results": str(self.settings.arxiv_max_results),
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
        url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(params)
        root = self._get_xml(url)
        articles: list[Article] = []
        for entry in root.findall(f"{{{_ATOM}}}entry"):
            submitted = _text(entry, f"{{{_ATOM}}}published")[:10]
            if not submitted or not start.isoformat() <= submitted <= end.isoformat():
                continue
            arxiv_url = _text(entry, f"{{{_ATOM}}}id")
            arxiv_id = arxiv_url.rstrip("/").rsplit("/", 1)[-1]
            doi = _text(entry, f"{{{_ARXIV}}}doi").lower()
            categories = [
                value
                for node in entry.findall(f"{{{_ATOM}}}category")
                if (value := node.attrib.get("term", "").strip())
            ]
            primary = entry.find(f"{{{_ARXIV}}}primary_category")
            primary_category = (
                primary.attrib.get("term", "").strip()
                if primary is not None
                else (categories[0] if categories else "")
            )
            authors = [
                _text(author, f"{{{_ATOM}}}name")
                for author in entry.findall(f"{{{_ATOM}}}author")
            ]
            articles.append(
                Article(
                    id=doi or f"arxiv:{arxiv_id.lower()}",
                    doi=doi,
                    title=_text(entry, f"{{{_ATOM}}}title"),
                    journal=f"arXiv · {primary_category or 'preprint'}",
                    published=submitted,
                    url=arxiv_url,
                    abstract=_text(entry, f"{{{_ATOM}}}summary"),
                    authors=[name for name in authors if name],
                    article_type="preprint",
                    publisher="arXiv",
                    publication_status="preprint",
                    source="arxiv",
                )
            )
        return articles

    def _get_xml(self, url: str, attempts: int = 3) -> ET.Element:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "daily-paper-scout/0.1 "
                    f"(mailto:{getattr(self.settings, 'mailto', '') or 'unknown@example.com'})"
                ),
                "Accept": "application/atom+xml",
            },
        )
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                with urllib.request.urlopen(
                    request, timeout=self.settings.arxiv_timeout
                ) as response:
                    return ET.fromstring(response.read())
            except (
                urllib.error.URLError,
                TimeoutError,
                ET.ParseError,
            ) as error:
                last_error = error
                if attempt + 1 < attempts:
                    retry_after = 0
                    if isinstance(error, urllib.error.HTTPError):
                        try:
                            retry_after = int(error.headers.get("Retry-After", "0"))
                        except (TypeError, ValueError):
                            retry_after = 0
                    # arXiv asks API clients to leave at least three seconds
                    # between requests. Rate limits deserve a longer pause.
                    delay = retry_after or (10 if getattr(error, "code", 0) == 429 else 3)
                    time.sleep(min(delay, 30))
        raise RuntimeError(f"arXiv 请求失败：{last_error}") from last_error
