"""Narrow provider fallback.

Illustrates: ../../../docs/sovereign-ai-platform.md#7-the-llm-gateway

Fail over to the next provider ONLY when the provider itself failed. A refusal or a
policy block (kill switch, sovereignty block, credit refused) is returned at once:
retrying elsewhere would route around the control that stopped the call.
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


@dataclass(frozen=True)
class FallbackResult:
    outcome: Outcome
    tried: int


def call_with_fallback(providers: Sequence[Provider], request: str) -> FallbackResult:
    if not providers:
        raise ValueError("at least one provider is required")
    outcome: Outcome = ProviderError("no provider tried")
    for tried, provider in enumerate(providers, start=1):
        outcome = provider(request)
        if not isinstance(outcome, ProviderError):
            return FallbackResult(outcome, tried)
    return FallbackResult(outcome, len(providers))
