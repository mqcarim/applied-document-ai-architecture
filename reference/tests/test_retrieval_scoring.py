"""Scoring-level tests for retrieval: BM25 order on hand-worked corpora, the toy embedding,
and the vector branch's cut-off and ordering (all data synthetic).

``bm25_rank`` returns ids, not scores, so each BM25 case below is chosen so that the
order depends on every part of the formula, and the scores that produce it are worked out
in the comment above it (k1 = 1.5, b = 0.75, the defaults).
"""

import math

import pytest

from docai_patterns.retrieval import Document, bm25_rank, embed, search, vector_rank

GROUP = frozenset({"g"})


def corpus(*texts: str) -> list[Document]:
    return [Document(f"d{i}", text, GROUP) for i, text in enumerate(texts)]


def test_bm25_sums_term_scores_and_favours_the_shorter_document():
    # N = 3, lengths 2, 2, 1 so avgdl = 5/3; query "a b"; every tf = 1.
    # df(a) = df(b) = 2 -> idf = ln(1 + (3 - 2 + 0.5) / (2 + 0.5)) = ln 1.6 = 0.4700.
    # One matching term in a length-2 doc: 0.4700 * 2.5 / (1 + 1.5 * (0.25 + 0.75 * 2 / (5/3)))
    #   = 0.4700 * 2.5 / 2.725 = 0.4312;   in the length-1 doc the divisor is 2.05 -> 0.5732.
    # d0 matches both terms: 2 * 0.4312 = 0.8624;  d1 only "a": 0.4312;  d2 only "b": 0.5732.
    docs = corpus("a b", "a c", "b")
    assert bm25_rank("a b", docs) == ["d0", "d2", "d1"]


def test_bm25_weighs_rarity_saturation_and_length_together():
    # N = 4, lengths 1, 2, 1, 5 (avgdl 2.25); query "a b".
    # df(a) = 1 -> idf = ln(1 + 3.5 / 1.5) = 1.2040;  df(b) = 2 -> idf = ln 2 = 0.6931.
    # d1 "b c": 0.6931 * 2.5 / (1 + 1.5 * (0.25 + 0.75 * 2 / 2.25)) = 0.7296
    # d2 "b":   0.6931 * 2.5 / (1 + 1.5 * (0.25 + 0.75 * 1 / 2.25)) = 0.9242
    # d3 "c c c c a": 1.2040 * 2.5 / (1 + 1.5 * (0.25 + 0.75 * 5 / 2.25)) = 0.7768
    # d0 "c" matches nothing and is dropped.
    docs = corpus("c", "b c", "b", "c c c c a")
    assert bm25_rank("a b", docs) == ["d2", "d3", "d1"]


def test_bm25_term_frequency_saturates_while_length_normalisation_bites():
    # N = 2, lengths 1 and 4 (avgdl 2.5); query "a"; df = 2 -> idf = ln(1 + 0.5 / 2.5) = 0.1823.
    # d0 "a": tf 1, 0.1823 * 2.5 / (1 + 1.5 * (0.25 + 0.75 * 1 / 2.5)) = 0.2498
    # d1 "a a a b": tf 3, 0.1823 * 3 * 2.5 / (3 + 1.5 * (0.25 + 0.75 * 4 / 2.5)) = 0.2642
    # Three occurrences beat one even in a longer document, but not by much.
    docs = corpus("a", "a a a b")
    assert bm25_rank("a", docs) == ["d1", "d0"]


def test_bm25_is_unaffected_by_query_term_order_and_repeats():
    docs = corpus("a b", "a c", "b")
    assert bm25_rank("b a a", docs) == bm25_rank("a b", docs)


def test_bm25_b_parameter_controls_length_normalisation():
    long_doc = Document("a-long", "x " * 9 + "needle", GROUP)
    short_doc = Document("z-short", "needle", GROUP)
    docs = [long_doc, short_doc]
    assert bm25_rank("needle", docs, b=0.75) == ["z-short", "a-long"]
    # b = 0 switches length normalisation off: equal scores, so the tie falls back to id order
    assert bm25_rank("needle", docs, b=0.0) == ["a-long", "z-short"]


def test_bm25_accepts_a_k1_below_one():
    # The (k1 + 1) numerator must stay positive, or every score is dropped as non-positive.
    assert bm25_rank("a", corpus("a", "b"), k1=0.5) == ["d0"]


def test_bm25_with_no_documents_or_no_match_is_empty():
    assert bm25_rank("a", []) == []
    assert bm25_rank("zzz", corpus("a", "b")) == []
    assert bm25_rank("a", corpus("", "")) == []  # all-empty corpus: avgdl is 0, nothing divides


# --- toy embedding ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("token", "bucket"),
    [("invoice", 30), ("delivery", 21), ("claim", 49)],
)
def test_embedding_hashes_each_token_into_a_stable_bucket(token, bucket):
    """Pinned values: persisted vectors would silently stop matching if the hashing changed."""
    vec = embed(token)
    assert len(vec) == 64
    assert vec[bucket] == 1.0
    assert sum(abs(x) for i, x in enumerate(vec) if i != bucket) == 0.0


def test_embedding_counts_repeats_and_is_unit_length_and_non_negative():
    vec = embed("invoice invoice delivery")
    assert vec[30] == pytest.approx(2 / math.sqrt(5))
    assert vec[21] == pytest.approx(1 / math.sqrt(5))
    assert all(x >= 0.0 for x in vec)
    assert math.sqrt(sum(x * x for x in vec)) == pytest.approx(1.0)


def test_embedding_of_text_without_tokens_is_the_zero_vector():
    assert embed("") == [0.0] * 64
    assert embed("!!! ???") == [0.0] * 64


# --- vector branch ---------------------------------------------------------------------


def test_vector_rank_orders_by_similarity_not_by_id():
    docs = [
        Document("a", "invoice", GROUP),  # cosine 1/sqrt 2 with the query
        Document("b", "invoice delivery", GROUP),  # cosine 1.0
        Document("c", "claim", GROUP),  # no shared token
    ]
    assert vector_rank("invoice delivery", docs) == ["b", "a"]


def test_vector_rank_cut_off_is_inclusive_and_configurable():
    docs = [Document("exact", "invoice", GROUP), Document("none", "claim", GROUP)]
    assert vector_rank("invoice", docs) == ["exact"]  # similarity 0 is under the 0.1 default
    assert vector_rank("invoice", docs, min_sim=1.0) == ["exact"]  # similarity == cut-off passes
    assert vector_rank("invoice", docs, min_sim=0.0) == ["exact", "none"]  # 0.0 == cut-off passes


def test_search_returns_at_most_ten_results_by_default():
    docs = [Document(f"d{i:02d}", "invoice", GROUP) for i in range(15)]
    assert len(search(docs, GROUP, "invoice")) == 10
    assert len(search(docs, GROUP, "invoice", limit=12)) == 12
