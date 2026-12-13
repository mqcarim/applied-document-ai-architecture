"""Tests for ACL-before-rank retrieval (all data synthetic)."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from docai_patterns.retrieval import (
    Document,
    bm25_rank,
    embed,
    rrf,
    rrf_scores,
    search,
    vector_rank,
)

GROUPS = ["a", "b", "c", "d"]
WORDS = ["invoice", "delivery", "claim", "note", "total", "signed", "late", "paid"]

docs_st = st.lists(
    st.builds(
        lambda text, groups: (text, frozenset(groups)),
        st.lists(st.sampled_from(WORDS), min_size=1, max_size=8).map(" ".join),
        st.lists(st.sampled_from(GROUPS), max_size=3),
    ),
    max_size=12,
).map(lambda rows: [Document(f"d{i:02d}", t, g) for i, (t, g) in enumerate(rows)])
callers = st.lists(st.sampled_from(GROUPS), max_size=3).map(frozenset)
queries = st.lists(st.sampled_from(WORDS + ["zzz"]), min_size=1, max_size=3).map(" ".join)


def test_rrf_hand_example():
    # d1: 1/61 + 1/62 ; d2: 1/62 + 1/61 (tie -> id order) ; d3: 1/63
    fused = rrf([["d1", "d2", "d3"], ["d2", "d1"]])
    assert fused == ["d1", "d2", "d3"]
    only = rrf([["x", "y"]])
    assert only == ["x", "y"]
    assert rrf([["a"], ["b"]]) == ["a", "b"]  # equal scores: tie-break by id


def test_rrf_scores_match_formula():
    # Literal 60 on purpose: the test must not follow the module constant.
    scores = rrf_scores([["a", "b", "c"], ["b", "a"], ["c"]])
    assert scores["a"] == pytest.approx(1 / 61 + 1 / 62)
    assert scores["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert scores["c"] == pytest.approx(1 / 63 + 1 / 61)
    assert set(scores) == {"a", "b", "c"}
    assert rrf([["a", "b"], ["b"]]) == ["b", "a"]


def test_rrf_k_changes_the_fused_order():
    # a is rank 1 in one list; b is rank 4 in two lists.
    lists = [["a", "p", "q", "b"], ["r", "s", "t", "b"]]
    default = rrf(lists)
    assert default.index("b") < default.index("a")  # 2/64 beats 1/61 at k=60
    small_k = rrf(lists, k=1)
    assert small_k.index("a") < small_k.index("b")  # 1/2 beats 2/5 at k=1


def test_empty_branch_still_yields_other_branch():
    assert rrf([[], ["d1", "d2"]]) == ["d1", "d2"]
    corpus = [Document("d1", "invoice total", frozenset({"a"}))]
    assert bm25_rank("zzz", corpus) == []
    assert search(corpus, frozenset({"a"}), "zzz invoice") == ["d1"]


def test_forbidden_document_is_not_returned():
    corpus = [
        Document("d1", "invoice total paid", frozenset({"a"})),
        Document("d2", "invoice total paid", frozenset({"b"})),
    ]
    assert search(corpus, frozenset({"a"}), "invoice") == ["d1"]
    assert search(corpus, frozenset(), "invoice") == []


def test_vector_branch_is_deterministic():
    corpus = [Document("d1", "late claim note", frozenset({"a"}))]
    assert vector_rank("claim", corpus) == vector_rank("claim", corpus)


@pytest.mark.parametrize("limit", [1, 3])
def test_limit_applies(limit):
    corpus = [Document(f"d{i}", "invoice", frozenset({"a"})) for i in range(5)]
    assert len(search(corpus, frozenset({"a"}), "invoice", limit=limit)) == limit


@settings(max_examples=150, deadline=None)
@given(corpus=docs_st, caller=callers, query=queries)
def test_no_forbidden_document_and_forbidden_docs_cannot_shift_ranks(corpus, caller, query):
    permitted = [d for d in corpus if d.groups & caller]
    permitted_ids = {d.id for d in permitted}
    result = search(corpus, caller, query, limit=100)
    assert set(result) <= permitted_ids
    # Ranking over the permitted subset alone is identical: forbidden docs have no influence.
    assert result == search(permitted, caller, query, limit=100)


def _collision_pair():
    """Two different words that hash to the same toy-embedding bucket."""
    seen: dict[tuple[float, ...], str] = {}
    for i in range(500):
        word = f"w{i}"
        key = tuple(embed(word))
        if key in seen:
            return seen[key], word
        seen[key] = word
    raise AssertionError("no collision found")


def test_document_reachable_only_by_the_vector_branch_is_returned():
    query_word, doc_word = _collision_pair()
    corpus = [Document("v1", doc_word, frozenset({"a"}))]
    assert bm25_rank(query_word, corpus) == []  # no lexical overlap
    assert vector_rank(query_word, corpus) == ["v1"]
    assert search(corpus, frozenset({"a"}), query_word) == ["v1"]


def test_document_reachable_only_by_the_bm25_branch_is_returned():
    term = "invoice"
    fillers = [f"f{i}" for i in range(400) if embed(f"f{i}") != embed(term)]
    query = " ".join([term, *fillers])
    corpus = [Document("l1", term, frozenset({"a"}))]
    assert bm25_rank(query, corpus) == ["l1"]
    assert vector_rank(query, corpus) == []  # similarity diluted below the cutoff
    assert search(corpus, frozenset({"a"}), query) == ["l1"]


def test_acl_needs_any_shared_group_not_all_of_the_document_groups():
    shared = Document("shared", "invoice total", frozenset({"a", "b"}))
    other = Document("other", "invoice total", frozenset({"c"}))
    assert search([shared, other], frozenset({"a"}), "invoice total") == ["shared"]
    assert search([shared, other], frozenset({"b", "c"}), "invoice total") == ["other", "shared"]


def test_bm25_weights_a_rare_term_above_a_common_one():
    corpus = [
        Document("d1", "common filler", frozenset()),
        Document("d2", "rare filler", frozenset()),
        Document("d3", "common other", frozenset()),
        Document("d4", "common third", frozenset()),
    ]
    # d1 and d2 match one query term each, with equal length and tf; only the document
    # frequency of the matched term separates them (d1 sorts first on a tie).
    assert bm25_rank("common rare", corpus)[0] == "d2"
