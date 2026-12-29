import math
import re
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KnowledgeChunk, KnowledgeDocument
from app.retrieval.embeddings import EmbeddingProvider


@dataclass(frozen=True)
class Citation:
    document_id: str
    title: str
    source_url: str
    source_version: str
    chunk_index: int


@dataclass(frozen=True)
class RetrievalResult:
    text: str
    citation: Citation
    lexical_score: float
    semantic_score: float
    score: float


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for part in re.findall(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]+", text.lower()):
        if re.fullmatch(r"[\u4e00-\u9fff]+", part):
            tokens.extend(part[index : index + 2] for index in range(max(1, len(part) - 1)))
        else:
            tokens.append(part)
    return tokens


def _bm25_scores(query: str, chunks: list[KnowledgeChunk]) -> list[float]:
    query_tokens = set(tokenize(query))
    tokenized = [tokenize(chunk.text) for chunk in chunks]
    if not chunks or not query_tokens:
        return [0.0] * len(chunks)
    document_frequency: Counter[str] = Counter()
    for tokens in tokenized:
        document_frequency.update(set(tokens))
    average_length = sum(map(len, tokenized)) / len(tokenized) or 1.0
    scores: list[float] = []
    for tokens in tokenized:
        counts = Counter(tokens)
        score = 0.0
        for token in query_tokens:
            frequency = counts[token]
            if frequency == 0:
                continue
            inverse_frequency = math.log(
                1 + (len(chunks) - document_frequency[token] + 0.5) / (document_frequency[token] + 0.5)
            )
            score += inverse_frequency * frequency * 2.2 / (
                frequency + 1.2 * (0.25 + 0.75 * len(tokens) / average_length)
            )
        scores.append(score)
    maximum = max(scores, default=0.0)
    return [score / (maximum + 1.0) if maximum else 0.0 for score in scores]


def _cosine_similarity(left: list[float] | None, right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    cosine = sum(a * b for a, b in zip(left, right, strict=True)) / (left_norm * right_norm)
    return (cosine + 1.0) / 2.0


def retrieve(
    session: Session,
    *,
    query: str,
    embedding_provider: EmbeddingProvider,
    limit: int = 4,
) -> list[RetrievalResult]:
    rows = session.execute(
        select(KnowledgeChunk, KnowledgeDocument)
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(KnowledgeDocument.is_active.is_(True))
    ).all()
    if not rows:
        return []

    query_vectors = embedding_provider.embed([query])
    if len(query_vectors) != 1:
        raise ValueError("embedding provider returned an unexpected query vector count")
    query_vector = [float(value) for value in query_vectors[0]]
    chunks = [row[0] for row in rows]
    lexical_scores = _bm25_scores(query, chunks)
    results: list[RetrievalResult] = []
    for (chunk, document), lexical_score in zip(rows, lexical_scores, strict=True):
        semantic_score = _cosine_similarity(chunk.embedding, query_vector)
        combined_score = 0.55 * semantic_score + 0.45 * lexical_score
        results.append(
            RetrievalResult(
                text=chunk.text,
                citation=Citation(
                    document_id=document.id,
                    title=document.title,
                    source_url=document.source_url,
                    source_version=document.source_version,
                    chunk_index=chunk.chunk_index,
                ),
                lexical_score=lexical_score,
                semantic_score=semantic_score,
                score=combined_score,
            )
        )
    results.sort(key=lambda item: item.score, reverse=True)
    return results[: max(1, limit)]

