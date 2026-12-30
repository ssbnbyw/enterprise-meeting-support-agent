"""LLM-Wiki style Markdown knowledge base loader, linter and indexer.

The wiki lives in ``backend/wiki`` (see ``wiki/AGENTS.md``). Pages are compiled
Markdown files with YAML frontmatter, version/effective dates and ``[[id]]``
cross-links. This module is the single place that parses them for ingestion,
linting and the auto-generated index.
"""
from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

WIKI_ROOT = Path(__file__).resolve().parents[2] / "wiki"
_WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|([^\]]+))?\]\]")
_HEADING = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class WikiSection:
    heading: str
    text: str


@dataclass(frozen=True)
class WikiPage:
    id: str
    title: str
    doc_type: str
    status: str
    version: str
    effective_from: date | None
    effective_to: date | None
    supersedes: tuple[str, ...]
    superseded_by: str | None
    tags: tuple[str, ...]
    aliases: tuple[str, ...]
    related: tuple[str, ...]
    source_url: str
    sources: tuple[dict[str, str], ...]
    body: str
    raw_body: str
    links: tuple[str, ...]
    sections: tuple[WikiSection, ...]
    path: Path

    def is_effective(self, as_of: date) -> bool:
        if self.status != "active":
            return False
        if self.effective_from and as_of < self.effective_from:
            return False
        if self.effective_to and as_of > self.effective_to:
            return False
        return True


def _parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _to_tuple(value: Any) -> tuple[str, ...]:
    if not value:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(item) for item in value)


def _clean_links(text: str, titles: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        target = match.group(1).strip()
        label = match.group(2)
        if label:
            return label.strip()
        return titles.get(target, target)

    return _WIKILINK.sub(replace, text)


def _parse_sections(body: str, titles: dict[str, str]) -> tuple[WikiSection, ...]:
    matches = list(_HEADING.finditer(body))
    sections: list[WikiSection] = []
    if not matches:
        cleaned = _clean_links(body, titles).strip()
        return (WikiSection("概述", cleaned),) if cleaned else ()
    preamble = body[: matches[0].start()].strip()
    if preamble:
        cleaned = _clean_links(preamble, titles).strip()
        if cleaned:
            sections.append(WikiSection("概述", cleaned))
    for index, match in enumerate(matches):
        heading = match.group(1).strip()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        content = _clean_links(body[start:end], titles).strip()
        content = re.sub(r"\n{3,}", "\n\n", content)
        if content:
            sections.append(WikiSection(heading, content))
    return tuple(sections)


def _parse_page(path: Path, titles: dict[str, str]) -> WikiPage:
    raw = path.read_text(encoding="utf-8")
    if not raw.startswith("---"):
        raise ValueError(f"wiki page {path.name} is missing YAML frontmatter")
    parts = raw.split("---", 2)
    if len(parts) < 3:
        raise ValueError(f"wiki page {path.name} has an unterminated frontmatter block")
    meta = yaml.safe_load(parts[1]) or {}
    raw_body = parts[2].strip() + "\n"
    page_id = str(meta.get("id") or path.stem)
    body = _clean_links(raw_body, titles).strip()
    links = tuple(dict.fromkeys(item.strip() for item in _WIKILINK.findall(raw_body) for item in [item[0]]))
    sources = tuple(
        {"title": str(item.get("title", "")), "url": str(item.get("url", ""))}
        for item in (meta.get("sources") or [])
        if isinstance(item, dict)
    )
    return WikiPage(
        id=page_id,
        title=str(meta.get("title", page_id)),
        doc_type=str(meta.get("type", "policy")),
        status=str(meta.get("status", "active")),
        version=str(meta.get("version", "")),
        effective_from=_parse_date(meta.get("effective_from")),
        effective_to=_parse_date(meta.get("effective_to")),
        supersedes=_to_tuple(meta.get("supersedes")),
        superseded_by=str(meta["superseded_by"]) if meta.get("superseded_by") else None,
        tags=_to_tuple(meta.get("tags")),
        aliases=_to_tuple(meta.get("aliases")),
        related=_to_tuple(meta.get("related")),
        source_url=str(meta.get("source_url", "")),
        sources=sources,
        body=body,
        raw_body=raw_body,
        links=links,
        sections=_parse_sections(raw_body, titles),
        path=path,
    )


def load_wiki(root: Path | None = None) -> list[WikiPage]:
    base = root or WIKI_ROOT
    pages_dir = base / "pages"
    if not pages_dir.exists():
        return []
    # First pass to collect titles so unlabeled [[id]] links render as titles.
    titles: dict[str, str] = {}
    for path in sorted(pages_dir.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        if raw.startswith("---"):
            meta = yaml.safe_load(raw.split("---", 2)[1]) or {}
            titles[str(meta.get("id") or path.stem)] = str(meta.get("title") or path.stem)
    pages = [_parse_page(path, titles) for path in sorted(pages_dir.glob("*.md"))]
    return pages


def raw_sources(root: Path | None = None) -> list[str]:
    base = root or WIKI_ROOT
    raw_dir = base / "raw"
    if not raw_dir.exists():
        return []
    return sorted(path.name for path in raw_dir.glob("*.md"))


def lint_wiki(pages: list[WikiPage]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    ids = {page.id for page in pages}
    by_id = {page.id: page for page in pages}

    def add(level: str, page: str, rule: str, message: str) -> None:
        issues.append({"level": level, "page": page, "rule": rule, "message": message})

    seen: set[str] = set()
    incoming: dict[str, int] = {page_id: 0 for page_id in ids}
    for page in pages:
        if page.id in seen:
            add("error", page.id, "duplicate-id", "页面 id 重复")
        seen.add(page.id)
        if page.path.stem != page.id:
            add("error", page.id, "filename-mismatch", f"文件名 {page.path.name} 与 id 不一致")
        targets = set(page.links) | set(page.related) | set(page.supersedes)
        if page.superseded_by:
            targets.add(page.superseded_by)
        for target in sorted(targets):
            if target not in ids:
                add("error", page.id, "broken-link", f"链接目标不存在：{target}")
            elif target != page.id:
                incoming[target] = incoming.get(target, 0) + 1
        if not page.source_url.startswith(("https://", "http://")):
            add("error", page.id, "missing-source", "缺少有效的 source_url")
        if not page.sources:
            add("warning", page.id, "missing-sources", "frontmatter 未列出 sources")
        if page.status == "active" and page.effective_from is None:
            add("warning", page.id, "missing-effective-from", "active 页面缺少 effective_from")
        if page.status == "superseded":
            if not page.superseded_by:
                add("error", page.id, "superseded-without-successor", "superseded 页面缺少 superseded_by")
            elif page.superseded_by in by_id and page.id not in by_id[page.superseded_by].supersedes:
                add("warning", page.id, "successor-missing-backlink",
                    f"{page.superseded_by} 的 supersedes 未列出本页")
        if page.status == "expired" and page.effective_to is None:
            add("error", page.id, "expired-without-end", "expired 页面缺少 effective_to")
        if page.status == "active" and page.effective_to:
            add("info", page.id, "future-expiry", f"页面设置了到期日 {page.effective_to}")
        if not page.sections:
            add("warning", page.id, "empty-body", "页面正文为空")
        outgoing = set(page.links) | set(page.related)
        if not outgoing and incoming.get(page.id, 0) == 0:
            add("warning", page.id, "orphan", "孤立页面：没有出链也没有入链")
    return issues


def build_index_markdown(pages: list[WikiPage]) -> str:
    groups: dict[str, list[WikiPage]] = {}
    for page in pages:
        groups.setdefault(page.doc_type, []).append(page)
    type_order = ["policy", "concept", "process", "faq"]
    type_labels = {"policy": "政策与规则（policy）", "concept": "概念与机制（concept）",
                   "process": "支持流程（process）", "faq": "常见问答（faq）"}
    lines = [
        "# 知识库索引（自动生成）",
        "",
        "> 由 `python -m app.retrieval.wiki index` 生成，请勿手工编辑；修改 `pages/` 后重新运行。",
        "",
        f"页面总数：{len(pages)} · 生效中：{sum(p.status == 'active' for p in pages)} · "
        f"已取代：{sum(p.status == 'superseded' for p in pages)} · 已失效：{sum(p.status == 'expired' for p in pages)}",
    ]
    for doc_type in type_order + sorted(set(groups) - set(type_order)):
        if doc_type not in groups:
            continue
        lines += ["", f"## {type_labels.get(doc_type, doc_type)}", ""]
        for page in sorted(groups[doc_type], key=lambda item: item.id):
            status = f"{page.status} · v{page.version}"
            if page.effective_from or page.effective_to:
                status += f" · {page.effective_from or '—'} ~ {page.effective_to or '长期'}"
            lines.append(f"- [[{page.id}]] — {page.title}（{status}）")
    return "\n".join(lines) + "\n"


def write_index(root: Path | None = None) -> Path:
    base = root or WIKI_ROOT
    pages = load_wiki(base)
    target = base / "index.md"
    target.write_text(build_index_markdown(pages), encoding="utf-8")
    return target


def wiki_status(root: Path | None = None) -> dict[str, Any]:
    base = root or WIKI_ROOT
    pages = load_wiki(base)
    issues = lint_wiki(pages)
    return {
        "wiki_root": str(base),
        "pages": len(pages),
        "active": sum(page.status == "active" for page in pages),
        "superseded": sum(page.status == "superseded" for page in pages),
        "expired": sum(page.status == "expired" for page in pages),
        "raw_sources": len(raw_sources(base)),
        "links": sum(len(page.links) for page in pages),
        "issues": issues,
        "error_count": sum(issue["level"] == "error" for issue in issues),
        "warning_count": sum(issue["level"] == "warning" for issue in issues),
        "types": sorted({page.doc_type for page in pages}),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="LLM-Wiki style knowledge base tool")
    parser.add_argument("command", choices=["status", "lint", "index"])
    args = parser.parse_args()
    if args.command == "index":
        print(write_index())
        return
    status = wiki_status()
    if args.command == "lint":
        print(yaml.safe_dump(status["issues"], allow_unicode=True, sort_keys=False))
    else:
        print(yaml.safe_dump({key: value for key, value in status.items() if key != "issues"},
                             allow_unicode=True, sort_keys=False))


if __name__ == "__main__":
    main()
