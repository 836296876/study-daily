from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from .config import Settings
from .models import Article, Journal

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _plain(value: str | None) -> str:
    if not value:
        return ""
    value = html.unescape(_TAG_RE.sub(" ", value))
    return _WS_RE.sub(" ", value).strip()


def _first(value: object, default: str = "") -> str:
    return str(value[0]) if isinstance(value, list) and value else default


def _authors(item: dict) -> list[str]:
    result: list[str] = []
    for author in item.get("author", [])[:20]:
        name = " ".join(
            part for part in (author.get("given", ""), author.get("family", "")) if part
        )
        if name:
            result.append(name)
    return result


def _published(item: dict) -> str:
    for key in ("published-online", "published", "issued", "created"):
        value = item.get(key)
        if not isinstance(value, dict):
            continue
        parts = value.get("date-parts")
        if isinstance(parts, list) and parts and isinstance(parts[0], list):
            bits = [int(x) for x in parts[0][:3]]
            while len(bits) < 3:
                bits.append(1)
            try:
                return date(bits[0], bits[1], bits[2]).isoformat()
            except ValueError:
                continue
        if key == "created" and value.get("date-time"):
            return str(value["date-time"])[:10]
    return ""


def _date_field(item: dict, key: str) -> str:
    value = item.get(key)
    if not isinstance(value, dict):
        return ""
    parts = value.get("date-parts")
    if not (isinstance(parts, list) and parts and isinstance(parts[0], list)):
        return ""
    bits = [int(x) for x in parts[0][:3]]
    while len(bits) < 3:
        bits.append(1)
    try:
        return date(bits[0], bits[1], bits[2]).isoformat()
    except ValueError:
        return ""


def _accepted(item: dict) -> str:
    return _date_field(item, "accepted")


def _has_explicit_publication(item: dict) -> bool:
    return any(
        _date_field(item, key)
        for key in ("published-online", "published-print", "published")
    )


class CrossrefClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.user_agent = (
            "daily-paper-scout/0.1 "
            f"(mailto:{settings.mailto or 'unknown@example.com'})"
        )

    def fetch_journal(self, journal: Journal, start: date, end: date) -> list[Article]:
        published_items = self._query_journal(
            journal, start, end, date_filter="pub"
        )
        # Some publishers register a DOI and acceptance date before the version
        # of record is available. Crossref exposes a dedicated accepted-date
        # filter; explicit publication dates always take precedence.
        try:
            accepted_items = self._query_journal(
                journal, start, end, date_filter="accepted"
            )
        except RuntimeError:
            # Accepted-only records are a useful supplement, but a failure in
            # this secondary query must not discard successfully fetched
            # published articles.
            accepted_items = []
        items_by_id: dict[str, dict] = {}
        published_keys: set[str] = set()
        for item in published_items:
            key = str(item.get("DOI") or item.get("URL") or "").lower().strip()
            if key:
                items_by_id[key] = item
                published_keys.add(key)
        for item in accepted_items:
            accepted_date = _accepted(item)
            if _has_explicit_publication(item) or not (
                accepted_date
                and start.isoformat() <= accepted_date <= end.isoformat()
            ):
                continue
            key = str(item.get("DOI") or item.get("URL") or "").lower().strip()
            if key:
                items_by_id.setdefault(key, item)

        articles: list[Article] = []
        for key, item in items_by_id.items():
            article = self._article(
                item, journal, force_published=key in published_keys
            )
            if article is not None:
                articles.append(article)
        return articles

    def _query_journal(
        self, journal: Journal, start: date, end: date, date_filter: str
    ) -> list[dict]:
        filter_name = "pub" if date_filter == "pub" else "accepted"
        params = {
            "filter": (
                f"from-{filter_name}-date:{start.isoformat()},"
                f"until-{filter_name}-date:{end.isoformat()},type:journal-article"
            ),
            "rows": str(self.settings.max_per_journal),
        }
        if self.settings.mailto:
            params["mailto"] = self.settings.mailto
        encoded_issn = urllib.parse.quote(journal.issn, safe="")
        url = (
            f"https://api.crossref.org/journals/{encoded_issn}/works?"
            + urllib.parse.urlencode(params)
        )
        data = self._get_json(url)
        items = data.get("message", {}).get("items", [])
        return items if isinstance(items, list) else []

    def _article(
        self, item: dict, journal: Journal, force_published: bool = False
    ) -> Article | None:
        doi = str(item.get("DOI", "")).lower().strip()
        url_value = str(item.get("URL", "")).strip()
        title = _plain(_first(item.get("title")))
        if not title or not (doi or url_value):
            return None
        accepted_date = _accepted(item)
        is_published = force_published or _has_explicit_publication(item)
        status = "published" if is_published else "accepted"
        display_date = _published(item) if is_published else accepted_date
        return Article(
            id=doi or url_value,
            doi=doi,
            title=title,
            journal=_plain(_first(item.get("container-title"), journal.name)),
            published=display_date,
            url=url_value or f"https://doi.org/{doi}",
            abstract=_plain(item.get("abstract")),
            authors=_authors(item),
            article_type=str(item.get("subtype") or item.get("type") or ""),
            publisher=str(item.get("publisher", "")),
            publication_status=status,
            accepted_date=accepted_date,
            source="crossref",
        )

    def _get_json(self, url: str, attempts: int = 3) -> dict:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
        )
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                with urllib.request.urlopen(
                    request, timeout=self.settings.crossref_timeout
                ) as response:
                    return json.loads(response.read().decode("utf-8"))
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
                last_error = error
                if attempt + 1 < attempts:
                    time.sleep(2**attempt)
        raise RuntimeError(f"Crossref 请求失败：{last_error}") from last_error
