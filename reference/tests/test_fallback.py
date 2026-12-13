"""Tests for narrow provider fallback (all data synthetic)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from docai_patterns.fallback import (
    FallbackResult,
    Ok,
    Outcome,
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


def raising(exc):
    def provider(_request):
        raise exc

    return provider


def test_raised_timeout_is_a_provider_error_and_falls_back():
    calls = []

    def second(_request):
        calls.append("second")
        return Ok("recovered")

    result = call_with_fallback([raising(TimeoutError("slow")), second], "req")
    assert result.outcome == Ok("recovered") and result.tried == 2 and calls == ["second"]


def test_timeout_on_every_provider_returns_a_provider_error_naming_the_type():
    result = call_with_fallback([raising(TimeoutError()), raising(TimeoutError())], "req")
    assert result.outcome == ProviderError("TimeoutError") and result.tried == 2


def test_a_bad_answer_does_not_trigger_fallback():
    providers, calls = scripted([Ok(""), Ok("better")])
    result = call_with_fallback(providers, "req")
    assert result.outcome == Ok("") and calls == [0]


def test_a_programming_error_is_not_swallowed():
    with pytest.raises(KeyError):
        call_with_fallback([raising(KeyError("bug")), lambda _r: Ok("x")], "req")


def test_raised_connection_error_is_a_provider_error_and_falls_back():
    result = call_with_fallback([raising(ConnectionError("reset")), lambda _r: Ok("ok")], "req")
    assert result.outcome == Ok("ok") and result.tried == 2
    only = call_with_fallback([raising(ConnectionError("reset"))], "req")
    assert only.outcome == ProviderError("ConnectionError")


def test_every_provider_receives_the_request_unchanged():
    seen: list[str] = []

    def failing(request: str) -> Outcome:
        seen.append(request)
        return ProviderError("5xx")

    def raising(request: str) -> Outcome:
        seen.append(request)
        raise TimeoutError

    def answering(request: str) -> Outcome:
        seen.append(request)
        return Ok(request.upper())

    result = call_with_fallback([failing, raising, answering], "req-7")
    assert seen == ["req-7", "req-7", "req-7"]
    assert result == FallbackResult(Ok("REQ-7"), tried=3)


def test_no_providers_is_a_caller_error_that_says_so():
    with pytest.raises(ValueError, match=r"^at least one provider is required$"):
        call_with_fallback([], "req")
