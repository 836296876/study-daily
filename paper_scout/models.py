from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class Journal:
    name: str
    issn: str
    enabled: bool = True


@dataclass(slots=True)
class Article:
    id: str
    title: str
    journal: str
    published: str
    url: str
    doi: str = ""
    abstract: str = ""
    authors: list[str] = field(default_factory=list)
    article_type: str = ""
    publisher: str = ""
    publication_status: str = "published"
    accepted_date: str = ""
    source: str = "crossref"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Review:
    article_id: str
    selected: bool
    relevance: float
    simplicity: float
    interest: float
    one_liner: str = ""
    detail: str = ""
    why_for_me: str = ""
    evidence_level: str = "metadata"
    caveat: str = ""
    title_zh: str = ""
    abstract_zh: str = ""
    source_abstract: str = ""
    calibration_eligible: bool = False

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Review":
        def score(name: str) -> float:
            raw = value.get(name, 0)
            try:
                return max(0.0, min(10.0, float(raw)))
            except (TypeError, ValueError):
                return 0.0

        def flag(name: str, default: bool = False) -> bool:
            raw = value.get(name, default)
            if isinstance(raw, bool):
                return raw
            if isinstance(raw, str):
                return raw.strip().lower() in {"1", "true", "yes", "y"}
            return bool(raw)

        return cls(
            article_id=str(value.get("article_id", "")),
            selected=flag("selected"),
            relevance=score("relevance"),
            simplicity=score("simplicity"),
            interest=score("interest"),
            one_liner=str(value.get("one_liner", "")).strip(),
            detail=str(value.get("detail", "")).strip(),
            why_for_me=str(value.get("why_for_me", "")).strip(),
            evidence_level=str(value.get("evidence_level", "metadata")).strip(),
            caveat=str(value.get("caveat", "")).strip(),
            title_zh=str(value.get("title_zh", "")).strip(),
            abstract_zh=str(value.get("abstract_zh", "")).strip(),
            source_abstract=str(value.get("source_abstract", "")).strip(),
            calibration_eligible=flag("calibration_eligible"),
        )


@dataclass(slots=True)
class SelectedPaper:
    article: Article
    review: Review
