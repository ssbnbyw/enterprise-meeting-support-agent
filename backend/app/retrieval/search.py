import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KnowledgeChunk, KnowledgeDocument
from app.observability.tracing import span
from app.retrieval.embeddings import EmbeddingProvider

LEXICAL_WEIGHT = 0.45
SEMANTIC_WEIGHT = 0.20
COVERAGE_WEIGHT = 0.15
META_WEIGHT = 0.20


@dataclass(frozen=True)
class Citation:
    document_id: str
    title: str
    source_url: str
    source_version: str
    chunk_index: int
    section: str = ""
    doc_type: str = ""


@dataclass(frozen=True)
class RetrievalResult:
    text: str
    citation: Citation
    lexical_score: float
    semantic_score: float
    coverage: float
    meta_coverage: float
    score: float


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for part in re.findall(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]+", text.lower()):
        if re.fullmatch(r"[\u4e00-\u9fff]+", part):
            if len(part) == 1:
                tokens.append(part)
            else:
                tokens.extend(part[index : index + 2] for index in range(len(part) - 1))
        else:
            tokens.append(part)
    return tokens


def _bm25_scores(query: str, enriched_texts: list[str]) -> list[float]:
    query_tokens = set(tokenize(query))
    tokenized = [tokenize(text) for text in enriched_texts]
    if not tokenized or not query_tokens:
        return [0.0] * len(tokenized)
    document_frequency: Counter[str] = Counter()
    for tokens in tokenized:
        document_frequency.update(set(tokens))
    average_length = sum(map(len, tokenized)) / len(tokenized) or 1.0
    raw_scores: list[float] = []
    for tokens in tokenized:
        counts = Counter(tokens)
        score = 0.0
        for token in query_tokens:
            frequency = counts[token]
            if frequency == 0:
                continue
            inverse_frequency = math.log(
                1 + (len(tokenized) - document_frequency[token] + 0.5) / (document_frequency[token] + 0.5)
            )
            score += inverse_frequency * frequency * 2.2 / (
                frequency + 1.2 * (0.25 + 0.75 * len(tokens) / average_length)
            )
        raw_scores.append(score)
    # Saturating normalization keeps scores comparable across queries (needed
    # for calibrated abstention thresholds).
    return [score / (score + 6.0) for score in raw_scores]


def _query_coverage(query: str, enriched_text: str) -> float:
    query_tokens = set(tokenize(query))
    if not query_tokens:
        return 0.0
    chunk_tokens = set(tokenize(enriched_text))
    return len(query_tokens & chunk_tokens) / len(query_tokens)


def _cosine_similarity(left: list[float] | None, right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    cosine = sum(a * b for a, b in zip(left, right, strict=True)) / (left_norm * right_norm)
    return max(0.0, min(1.0, cosine))


def _parse_date(value: object) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _is_searchable(metadata: dict, as_of: date) -> bool:
    status = metadata.get("status", "active")
    if status != "active":
        return False
    effective_from = _parse_date(metadata.get("effective_from"))
    effective_to = _parse_date(metadata.get("effective_to"))
    if effective_from and as_of < effective_from:
        return False
    if effective_to and as_of > effective_to:
        return False
    return True


def _enriched_text(chunk: KnowledgeChunk, document: KnowledgeDocument) -> str:
    metadata = chunk.chunk_metadata or {}
    return "\n".join(
        part
        for part in (
            document.title,
            document.title,
            str(metadata.get("section", "")),
            " ".join(metadata.get("aliases", []) or []),
            " ".join(metadata.get("tags", []) or []),
            chunk.text,
        )
        if part
    )


def _meta_text(chunk: KnowledgeChunk, document: KnowledgeDocument) -> str:
    metadata = chunk.chunk_metadata or {}
    return "\n".join(
        part
        for part in (
            document.title,
            document.title,
            str(metadata.get("section", "")),
            " ".join(metadata.get("aliases", []) or []),
            " ".join(metadata.get("tags", []) or []),
        )
        if part
    )


def _token_overlap(query: str, text: str) -> float:
    query_tokens = set(tokenize(query))
    if not query_tokens:
        return 0.0
    return len(query_tokens & set(tokenize(text))) / len(query_tokens)


def retrieve(
    session: Session,
    *,
    query: str,
    embedding_provider: EmbeddingProvider,
    limit: int = 4,
    as_of: date | None = None,
    include_inactive: bool = False,
    exclude_doc_types: set[str] | frozenset[str] | None = None,
) -> list[RetrievalResult]:
    effective_date = as_of or date.today()
    rows = session.execute(
        select(KnowledgeChunk, KnowledgeDocument)
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(KnowledgeDocument.is_active.is_(True))
    ).all()
    if not rows:
        return []
    if not include_inactive:
        rows = [row for row in rows if _is_searchable(row[0].chunk_metadata or {}, effective_date)]
    if exclude_doc_types:
        rows = [
            row for row in rows
            if str((row[0].chunk_metadata or {}).get("doc_type", "rule")) not in exclude_doc_types
        ]
    if not rows:
        return []

    with span("retrieval.embedding", query_len=len(query)):
        query_vectors = embedding_provider.embed([query])
    if len(query_vectors) != 1:
        raise ValueError("embedding provider returned an unexpected query vector count")
    query_vector = [float(value) for value in query_vectors[0]]
    with span("retrieval.scoring", chunks=len(rows)):
        enriched = [_enriched_text(chunk, document) for chunk, document in rows]
        lexical_scores = _bm25_scores(query, enriched)
    results: list[RetrievalResult] = []
    for (chunk, document), lexical_score, enriched_text in zip(rows, lexical_scores, enriched, strict=True):
        semantic_score = _cosine_similarity(chunk.embedding, query_vector)
        coverage = _query_coverage(query, enriched_text)
        meta_coverage = _token_overlap(query, _meta_text(chunk, document))
        combined_score = (
            SEMANTIC_WEIGHT * semantic_score
            + LEXICAL_WEIGHT * lexical_score
            + COVERAGE_WEIGHT * coverage
            + META_WEIGHT * meta_coverage
        )
        metadata = chunk.chunk_metadata or {}
        results.append(
            RetrievalResult(
                text=chunk.text,
                citation=Citation(
                    document_id=document.id,
                    title=document.title,
                    source_url=document.source_url,
                    source_version=document.source_version,
                    chunk_index=chunk.chunk_index,
                    section=str(metadata.get("section", "")),
                    doc_type=str(metadata.get("doc_type", "rule")),
                ),
                lexical_score=lexical_score,
                semantic_score=semantic_score,
                coverage=coverage,
                meta_coverage=meta_coverage,
                score=round(combined_score, 4),
            )
        )
    results.sort(key=lambda item: item.score, reverse=True)
    return results[: max(1, limit)]
