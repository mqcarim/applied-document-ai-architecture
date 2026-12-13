"""Narrow provider fallback.

Illustrates: ../../../docs/sovereign-ai-platform.md#7-the-llm-gateway

Fail over to the next provider ONLY when the provider itself failed. A refusal or a
policy block (kill switch, sovereignty block, credit refused) is returned at once:
retrying elsewhere would route around the control that stopped the call. A raised
TimeoutError or ConnectionError counts as a provider failure; a low-quality answer does not.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Ok:
    value: str


@dataclass(frozen=True)
class ProviderError:
    reason: str  # e.g. timeout, 5xx, connection


@dataclass(frozen=True)
class Refusal:
    reason: str


@dataclass(frozen=True)
class PolicyBlock:
    control: str  # e.g. kill_switch, sovereignty, credit


Outcome = Ok | ProviderError | Refusal | PolicyBlock
Provider = Callable[[str], Outcome]
PROVIDER_FAULTS = (TimeoutError, ConnectionError)


@dataclass(frozen=True)
class FallbackResult:
    outcome: Outcome
    tried: int


def _attempt(provider: Provider, request: str) -> Outcome:
    try:
        return provider(request)
    except PROVIDER_FAULTS as exc:  # the provider failed; any other exception is a bug
        return ProviderError(type(exc).__name__)


def call_with_fallback(providers: Sequence[Provider], request: str) -> FallbackResult:
    """Try providers in order. Only a ProviderError (returned, or a raised timeout or
    connection fault) moves on to the next one; a poor answer is still an answer."""
    if not providers:
        raise ValueError("at least one provider is required")
    for tried, provider in enumerate(providers, start=1):
        outcome = _attempt(provider, request)
        if not isinstance(outcome, ProviderError) or tried == len(providers):
            return FallbackResult(outcome, tried)
    raise AssertionError("unreachable: providers is non-empty")
