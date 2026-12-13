"""Tests for narrow provider fallback (all data synthetic)."""

from hypothesis import given
from hypothesis import strategies as st

from docai_patterns.fallback import (
    Ok,
    PolicyBlock,
    ProviderError,
    Refusal,
    call_with_fallback,
)

outcomes = st.sampled_from(
    [Ok("fine"), ProviderError("timeout"), Refusal("declined"), PolicyBlock("kill_switch")]
)


def scripted(sequence):
    calls: list[int] = []

    def make(i, outcome):
        def provider(_request):
            calls.append(i)
            return outcome

        return provider

    return [make(i, o) for i, o in enumerate(sequence)], calls


def test_fails_over_on_provider_error():
    providers, calls = scripted([ProviderError("5xx"), Ok("hello")])
    result = call_with_fallback(providers, "req")
    assert result.outcome == Ok("hello") and calls == [0, 1]


def test_policy_block_is_never_routed_around():
    providers, calls = scripted([PolicyBlock("sovereignty"), Ok("leak")])
    result = call_with_fallback(providers, "req")
    assert result.outcome == PolicyBlock("sovereignty") and calls == [0]


def test_refusal_is_never_routed_around():
    providers, calls = scripted([Refusal("no"), Ok("second opinion")])
    assert isinstance(call_with_fallback(providers, "req").outcome, Refusal)
    assert calls == [0]


def test_all_errors_returns_last_error():
    providers, _ = scripted([ProviderError("a"), ProviderError("b")])
    result = call_with_fallback(providers, "req")
    assert result.outcome == ProviderError("b") and result.tried == 2


@given(st.lists(outcomes, min_size=1, max_size=8))
def test_tried_is_one_plus_leading_provider_errors(sequence):
    providers, calls = scripted(sequence)
    result = call_with_fallback(providers, "req")
    leading = 0
    for o in sequence:
        if not isinstance(o, ProviderError):
            break
        leading += 1
    assert result.tried == min(1 + leading, len(sequence)) == len(calls)
    last = sequence[result.tried - 1]
    assert result.outcome == last
    if isinstance(last, Refusal | PolicyBlock):
        assert calls[-1] == result.tried - 1  # nothing was called after it
