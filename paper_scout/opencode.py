from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .config import Settings
from .models import Article, Review

_RESULT_RE = re.compile(
    r"<DAILY_PAPER_JSON>\s*(\{.*?\})\s*</DAILY_PAPER_JSON>", re.DOTALL
)
_PROFILE_RE = re.compile(
    r"<RESEARCH_PROFILE>\s*(.*?)\s*</RESEARCH_PROFILE>", re.DOTALL
)
_PROFILE_ERROR_RE = re.compile(
    r"<PROFILE_ERROR>\s*(.*?)\s*</PROFILE_ERROR>", re.DOTALL
)
_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_JSON_FENCE_RE = re.compile(
    r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE
)


class OpenCodeError(RuntimeError):
    pass


def _review_payloads(text: str) -> list[dict]:
    """Recover valid review objects from envelopes, fences, or mixed output."""
    cleaned = _ANSI_RE.sub("", text)
    fragments = _RESULT_RE.findall(cleaned)
    fragments.extend(_JSON_FENCE_RE.findall(cleaned))
    fragments.append(cleaned.strip())

    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", cleaned):
        try:
            value, _ = decoder.raw_decode(cleaned, match.start())
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            fragments.append(json.dumps(value, ensure_ascii=False))

    payloads: list[dict] = []
    for fragment in fragments:
        try:
            value = json.loads(fragment)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(value, dict) and isinstance(value.get("reviews"), list):
            payloads.append(value)
    return payloads


def _matching_review_payload(texts: list[str], candidate_ids: set[str]) -> dict | None:
    """Choose only a payload belonging to the current batch."""
    best: tuple[int, dict] | None = None
    for text in texts:
        for payload in _review_payloads(text):
            returned_ids = {
                str(item.get("article_id", ""))
                for item in payload["reviews"]
                if isinstance(item, dict)
            }
            if not returned_ids or not returned_ids.issubset(candidate_ids):
                continue
            score = len(returned_ids & candidate_ids)
            if best is None or score > best[0]:
                best = (score, payload)
            if returned_ids == candidate_ids:
                return payload
    return best[1] if best else None


class OpenCodeClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    def _executable(self) -> str:
        configured = Path(self.settings.opencode_command)
        if configured.suffix.lower() in {".cmd", ".ps1"}:
            native = (
                configured.parent
                / "node_modules"
                / "opencode-ai"
                / "bin"
                / "opencode.exe"
            )
            if native.exists():
                return str(native)
        return self.settings.opencode_command

    def _base_command(self) -> list[str]:
        command = [
            self._executable(),
            "run",
            "--auto",
            "--dir",
            str(self.settings.root),
        ]
        if self.settings.opencode_agent:
            command.extend(["--agent", self.settings.opencode_agent])
        if self.settings.opencode_model:
            command.extend(["--model", self.settings.opencode_model])
        return command

    def _run(self, prompt: str, files: list[Path] | None = None) -> str:
        command = self._base_command()
        for path in files or []:
            command.extend(["--file", str(path)])
        # npm installs OpenCode as a .cmd launcher on Windows. Passing literal
        # newlines through a batch file truncates the argument at the first line.
        # A single-line prompt preserves the complete instruction and is also
        # safe for native OpenCode executables.
        prompt_argument = " ".join(
            line.strip() for line in prompt.splitlines() if line.strip()
        )
        # --file is an array option in OpenCode 1.18 and otherwise consumes the
        # following positional prompt as another filename.
        command.extend(["--", prompt_argument])
        env = os.environ.copy()
        env["NO_COLOR"] = "1"
        try:
            result = subprocess.run(
                command,
                cwd=self.settings.root,
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=self.settings.opencode_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise OpenCodeError("OpenCode 分析超时。") from error
        except OSError as error:
            raise OpenCodeError(f"无法启动 OpenCode：{error}") from error
        if result.returncode != 0:
            detail = (result.stderr or result.stdout)[-2000:]
            raise OpenCodeError(f"OpenCode 返回错误（{result.returncode}）：\n{detail}")
        return result.stdout

    def build_profile(self) -> str:
        prompt = """
加载 daily-paper-review skill，并进入 Research profile mode。
通过只读 zotero MCP 工具研究我的文献库，生成可供每日论文筛选使用的研究画像。
不要修改 Zotero。不要输出解释、前言或代码围栏。最终严格使用：
<RESEARCH_PROFILE>
# 我的研究画像
...
</RESEARCH_PROFILE>
只有成功读取 Zotero 后才可输出上述包裹。如果 Zotero MCP 不可用，严格输出：
<PROFILE_ERROR>具体连接诊断</PROFILE_ERROR>
不能假装读过文献库。
""".strip()
        output = self._run(prompt)
        match = _PROFILE_RE.search(output)
        if not match:
            error_match = _PROFILE_ERROR_RE.search(output)
            if error_match:
                raise OpenCodeError(f"Zotero 研究画像生成失败：{error_match.group(1).strip()}")
            # Some OpenCode plugins add their own final-answer formatting even
            # when the prompt asks for an XML envelope. Recover a substantial
            # Markdown profile instead of discarding a successful Zotero read.
            cleaned = _ANSI_RE.sub("", output).strip()
            heading = re.search(r"(?m)^#{1,3}\s+[^\n]*研究画像[^\n]*$", cleaned)
            if heading and len(cleaned[heading.start() :]) >= 500:
                profile = cleaned[heading.start() :].strip()
            else:
                raise OpenCodeError(
                    "OpenCode 没有返回可识别的研究画像。请确认 Zotero 已运行且 MCP 已启用。"
                )
        else:
            profile = match.group(1).strip()
        if len(profile) < 100:
            raise OpenCodeError("研究画像过短，可能未成功读取 Zotero。")
        return profile + "\n"

    def _write_review_diagnostic(
        self, sources: list[str], candidate_ids: set[str]
    ) -> Path:
        diagnostic_dir = self.settings.root / "data" / "opencode-errors"
        diagnostic_dir.mkdir(parents=True, exist_ok=True)
        path = diagnostic_dir / (
            f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.json"
        )
        path.write_text(
            json.dumps(
                {
                    "candidate_ids": sorted(candidate_ids),
                    "outputs": sources,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return path

    def review(
        self,
        articles: list[Article],
        profile_path: Path,
        calibration: bool = False,
        calibration_translate: bool = True,
    ) -> list[Review]:
        payload = {
            "thresholds": {
                "relevance": self.settings.min_relevance,
                "simplicity": self.settings.min_simplicity,
                "interest": self.settings.min_interest,
            },
            "candidates": [article.to_dict() for article in articles],
        }
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            prefix="paper-candidates-",
            encoding="utf-8",
            delete=False,
            dir=self.settings.root,
        ) as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            batch_path = Path(handle.name)
        prompt = """
加载 daily-paper-review skill，并进入 Daily assessment mode。
附件之一是 Zotero 研究画像，另一份 JSON 是候选论文与阈值。
评估 JSON 中的每一篇候选论文；必要时查看论文官方页面，但不要绕过付费墙。
selected 必须严格按给定的三个阈值同时满足来决定。
只输出以下包裹，不要输出代码围栏或其他文字：
<DAILY_PAPER_JSON>
{"reviews":[{"article_id":"必须与候选 id 完全一致","selected":true,
"relevance":0,"simplicity":0,"interest":0,"one_liner":"中文一句话",
"detail":"中文详细介绍","why_for_me":"与研究画像的具体联系",
"evidence_level":"full_text|abstract|metadata","caveat":"最大局限"}]}
</DAILY_PAPER_JSON>
必须为每个候选 id 返回且只返回一项。未入选项的文字字段可以为空。
""".strip()
        if calibration and not calibration_translate:
            prompt += """
 这是评分校准的快速预筛批次。先根据研究画像正常评分，再核实每一项是否有真实论文
页面和可用于判断的完整摘要。此阶段不要翻译标题或摘要，并把 one_liner、detail、
why_for_me、title_zh、abstract_zh 保持为空，以缩短输出。
若候选 JSON 已有完整摘要，不要在 source_abstract 中重复它，留空即可；若摘要为空，
必须通过 DOI 或出版社官方页面找到并返回原文摘要。不要把搜索结果片段、新闻简介或
模型生成的总结当成原文摘要。
只有确认论文身份并取得完整原文摘要时，calibration_eligible 才能为 true；否则设为
false，并在 caveat 简述原因。每项都必须返回 calibration_eligible；只有输入摘要为空
且成功找到摘要时才额外返回 source_abstract。即使 selected=false 也必须完成评分。
""".strip()
        elif calibration:
            prompt += """
 这是评分校准的最终翻译批次。候选已经通过预筛；不要重新撰写摘要，只需再次确认
calibration_eligible，并为每一项返回 title_zh 和 abstract_zh。
title_zh 必须完整准确翻译原标题；abstract_zh 必须完整准确翻译候选 JSON 中已有的
原文摘要，不得缩写、总结或添加信息。不要在 source_abstract 中重复原摘要。
即使 selected=false，title_zh 和 abstract_zh 也不得为空。
""".strip()
        candidate_ids = {article.id for article in articles}
        candidate_has_abstract = {
            article.id: bool(article.abstract.strip()) for article in articles
        }
        artifact_path = self.settings.root / "data" / "daily-assessment-output.json"
        sources: list[str] = []
        if artifact_path.exists() and not calibration:
            try:
                sources.append(artifact_path.read_text(encoding="utf-8"))
            except OSError:
                pass
        raw = _matching_review_payload(sources, candidate_ids)
        try:
            if raw is None:
                # A formatting failure should cost only the current batch.
                # OpenCode sometimes also leaves a valid local artifact while
                # its final response contains malformed JSON.
                for attempt in range(2):
                    output = self._run(prompt, [profile_path, batch_path])
                    sources = [output]
                    if artifact_path.exists():
                        try:
                            sources.append(artifact_path.read_text(encoding="utf-8"))
                        except OSError:
                            pass
                    raw = _matching_review_payload(sources, candidate_ids)
                    if raw is not None and calibration:
                        returned_items = {
                            str(item.get("article_id", "")): item
                            for item in raw.get("reviews", [])
                            if isinstance(item, dict)
                        }
                        complete = set(returned_items) == candidate_ids
                        for item in returned_items.values():
                            if "calibration_eligible" not in item:
                                complete = False
                                break
                            eligible = item.get("calibration_eligible", False)
                            if isinstance(eligible, str):
                                eligible = eligible.strip().lower() in {
                                    "1",
                                    "true",
                                    "yes",
                                    "y",
                                }
                            if eligible:
                                article_id = str(item.get("article_id", ""))
                                if calibration_translate and not (
                                    str(item.get("title_zh", "")).strip()
                                    and str(item.get("abstract_zh", "")).strip()
                                ):
                                    complete = False
                                    break
                                if (
                                    not calibration_translate
                                    and not candidate_has_abstract.get(
                                        article_id, False
                                    )
                                    and not str(
                                        item.get("source_abstract", "")
                                    ).strip()
                                ):
                                    complete = False
                                    break
                        if not complete:
                            raw = None
                    if raw is not None:
                        break
                    if attempt == 0:
                        prompt += (
                            " 上一次返回不是合法 JSON。请重新输出完整结果；"
                            "尤其检查字符串中的引号转义、对象字段之间的逗号，"
                            "以及校准批次要求的全部 article_id 和字段。"
                        )
        finally:
            batch_path.unlink(missing_ok=True)
        if raw is None:
            diagnostic_path = self._write_review_diagnostic(
                sources, candidate_ids
            )
            raise OpenCodeError(
                "OpenCode 连续两次没有返回可识别的 JSON 结果。"
                f"诊断记录：{diagnostic_path}"
            )

        reviews = [
            Review.from_dict(item)
            for item in raw.get("reviews", [])
            if isinstance(item, dict) and str(item.get("article_id", "")) in candidate_ids
        ]
        by_id = {review.article_id: review for review in reviews}
        for article in articles:
            by_id.setdefault(
                article.id,
                Review(
                    article_id=article.id,
                    selected=False,
                    relevance=0,
                    simplicity=0,
                    interest=0,
                    caveat="OpenCode 未返回该条目的评估。",
                ),
            )
        return [by_id[article.id] for article in articles]
