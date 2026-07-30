from __future__ import annotations

import html
from datetime import date
from pathlib import Path

from .models import SelectedPaper


def _status_label(status: str) -> str:
    return {
        "published": "已发表",
        "accepted": "已接受，尚未发表",
        "preprint": "arXiv 预印本",
    }.get(status, status or "状态未知")


def _escape(value: str) -> str:
    return html.escape(value, quote=True)


def write_report(
    report_dir: Path,
    report_date: date,
    papers: list[SelectedPaper],
    candidate_count: int,
    failures: list[str] | None = None,
) -> tuple[Path, Path]:
    report_dir.mkdir(parents=True, exist_ok=True)
    md_path = report_dir / f"{report_date.isoformat()}.md"
    html_path = report_dir / f"{report_date.isoformat()}.html"

    lines = [
        f"# {report_date.isoformat()} 每日论文",
        "",
        f"共检查 {candidate_count} 篇候选，选出 {len(papers)} 篇。",
        "",
    ]
    failures = failures or []
    if failures:
        lines.extend(
            [
                "> ⚠️ 部分期刊抓取失败，本期结果不完整："
                + "；".join(failures),
                "",
            ]
        )
    cards: list[str] = []
    for index, paper in enumerate(papers, 1):
        article, review = paper.article, paper.review
        authors = ", ".join(article.authors[:8])
        score = (
            f"相关 {review.relevance:g}/10 · 简单 {review.simplicity:g}/10 · "
            f"有趣 {review.interest:g}/10"
        )
        status = _status_label(article.publication_status)
        lines.extend(
            [
                f"## {index}. [{article.title}]({article.url})",
                "",
                f"**{article.journal}** · **{status}** · {article.published} · {score}",
                "",
                f"> {review.one_liner}",
                "",
                review.detail,
                "",
                f"**为什么适合我：** {review.why_for_me}",
                "",
                f"**证据级别：** {review.evidence_level}",
                "",
                f"**注意：** {review.caveat}",
                "",
                f"**作者：** {authors}",
                "",
                f"**DOI：** {article.doi or '无'}",
                "",
            ]
        )
        cards.append(
            f"""
<article class="paper">
  <div class="meta">{_escape(article.journal)} · <span class="status {_escape(article.publication_status)}">{_escape(status)}</span> · {_escape(article.published)}</div>
  <h2>{index}. <a href="{_escape(article.url)}">{_escape(article.title)}</a></h2>
  <div class="scores">{_escape(score)}</div>
  <p class="one">{_escape(review.one_liner)}</p>
  <p>{_escape(review.detail)}</p>
  <p><strong>为什么适合我：</strong>{_escape(review.why_for_me)}</p>
  <p class="small">证据：{_escape(review.evidence_level)} · 局限：{_escape(review.caveat)}</p>
</article>"""
        )
    if not papers:
        lines.append("今天没有论文同时满足三个阈值。")
        cards.append('<p class="empty">今天没有论文同时满足三个阈值。</p>')

    md_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    warning = (
        f'<p class="warning">⚠️ 部分期刊抓取失败：{_escape("；".join(failures))}</p>'
        if failures
        else ""
    )
    html_doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{report_date.isoformat()} 每日论文</title>
<style>
:root{{--bg:#f5f2ea;--card:#fffdf8;--ink:#18201d;--muted:#61706a;--accent:#176b56}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.72 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}
main{{max-width:860px;margin:auto;padding:48px 20px 80px}}header{{margin-bottom:30px}}
h1{{font-size:clamp(30px,6vw,50px);line-height:1.1;margin:0 0 12px}}
.sub,.meta,.small{{color:var(--muted)}}.paper{{background:var(--card);border:1px solid #ded9cc;
border-radius:18px;padding:26px;margin:18px 0;box-shadow:0 7px 24px #1d2b2410}}
h2{{line-height:1.35;margin:.3em 0}}a{{color:var(--accent)}}.scores{{font-weight:700;
color:var(--accent)}}.one{{font-size:1.12em;border-left:4px solid var(--accent);
padding-left:14px}}.empty{{padding:30px;background:var(--card);border-radius:18px}}
.status{{font-weight:700}}.status.accepted{{color:#a35a00}}.status.preprint{{color:#6550a5}}
.warning{{padding:14px 18px;background:#fff2d8;border:1px solid #e2b95f;border-radius:12px}}
</style></head><body><main><header><h1>每日论文</h1>
<div class="sub">{report_date.isoformat()} · 检查 {candidate_count} 篇，选出 {len(papers)} 篇</div>
</header>{warning}{''.join(cards)}</main></body></html>"""
    html_path.write_text(html_doc, encoding="utf-8")
    return md_path, html_path
