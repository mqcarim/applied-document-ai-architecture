"""ACL-before-rank hybrid retrieval with reciprocal rank fusion.

Illustrates: ../../../docs/sovereign-ai-platform.md#6-permission-aware-hybrid-rag

The permitted set is computed ONCE per query, before either branch runs. Both branches
(lexical BM25 and a toy vector branch) only ever see permitted documents, so a forbidden
document cannot appear in results, shift a rank, or even change a corpus statistic.
The vector branch is a deterministic stand-in (hashed bag of words), not a real model.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

RRF_K = 60  # Cormack, Clarke & Buettcher (2009)
DIM = 64


@dataclass(frozen=True)
class Document:
    id: str
    text: str
    groups: frozenset[str]


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def bm25_rank(query: str, docs: Sequence[Document], k1: float = 1.5, b: float = 0.75) -> list[str]:
    """Doc ids with a positive BM25 score, best first (ties by id)."""
    if not docs:
        return []
    toks = {d.id: tokens(d.text) for d in docs}
    avg_len = sum(len(t) for t in toks.values()) / len(docs) or 1.0
    df = Counter(term for t in toks.values() for term in set(t))
    scores: dict[str, float] = {}
    for doc in docs:
        tf = Counter(toks[doc.id])
        score = 0.0
        for term in set(tokens(query)):
            if term in tf:
                idf = math.log(1 + (len(docs) - df[term] + 0.5) / (df[term] + 0.5))
                norm = tf[term] + k1 * (1 - b + b * len(toks[doc.id]) / avg_len)
                score += idf * tf[term] * (k1 + 1) / norm
        if score > 0:
            scores[doc.id] = score
    return sorted(scores, key=lambda i: (-scores[i], i))


def embed(text: str) -> list[float]:
    """Toy deterministic embedding: hashed bag of words, L2-normalised."""
    vec = [0.0] * DIM
    for tok in tokens(text):
        vec[int.from_bytes(hashlib.sha256(tok.encode()).digest()[:4], "big") % DIM] += 1.0
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec] if norm else vec


def vector_rank(query: str, docs: Sequence[Document], min_sim: float = 0.1) -> list[str]:
    q = embed(query)
    sims = {d.id: sum(a * b for a, b in zip(q, embed(d.text), strict=True)) for d in docs}
    return sorted((i for i, s in sims.items() if s >= min_sim), key=lambda i: (-sims[i], i))


def rrf_scores(rankings: Iterable[Sequence[str]], k: int = RRF_K) -> dict[str, float]:
    """Sum of 1 / (k + rank) over every ranking a document appears in (rank starts at 1)."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return scores


def rrf(rankings: Iterable[Sequence[str]], k: int = RRF_K) -> list[str]:
    """Reciprocal rank fusion; ties broken by doc id for determinism."""
    scores = rrf_scores(rankings, k)
    return sorted(scores, key=lambda i: (-scores[i], i))


def search(
    corpus: Sequence[Document], caller_groups: frozenset[str], query: str, limit: int = 10
) -> list[str]:
    permitted = [d for d in corpus if d.groups & caller_groups]  # once, before ranking
    return rrf([bm25_rank(query, permitted), vector_rank(query, permitted)])[:limit]
