"""Knowledge corpus built from the LLM-Wiki Markdown pages.

The wiki pages under ``backend/wiki/pages`` are the source of truth. They are
adapted at import time into ``RuleDocument`` objects for indexing.
"""
from dataclasses import dataclass

from app.retrieval.wiki import WikiPage, load_wiki, write_index

SOURCE_VERSION = "wiki-2026.12"


@dataclass(frozen=True)
class RuleDocument:
    id: str
    title: str
    source_url: str
    body: str
    source_version: str | None = None
    doc_type: str = "rule"
    status: str = "active"
    effective_from: str | None = None
    effective_to: str | None = None
    tags: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    related: tuple[str, ...] = ()


def _page_to_document(page: WikiPage) -> RuleDocument:
    body = "\n\n".join(f"## {section.heading}\n{section.text}" for section in page.sections)
    return RuleDocument(
        id=page.id,
        title=page.title,
        source_url=page.source_url,
        body=body,
        source_version=page.version or SOURCE_VERSION,
        doc_type=page.doc_type,
        status=page.status,
        effective_from=page.effective_from.isoformat() if page.effective_from else None,
        effective_to=page.effective_to.isoformat() if page.effective_to else None,
        tags=page.tags,
        aliases=page.aliases,
        related=tuple(dict.fromkeys((*page.related, *page.links))),
    )


def load_wiki_documents() -> tuple[RuleDocument, ...]:
    return tuple(_page_to_document(page) for page in load_wiki())


PUBLIC_RULE_SUMMARIES: tuple[RuleDocument, ...] = load_wiki_documents()
