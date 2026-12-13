"""Deterministic decision gate over a claim matrix.

Illustrates: ../../../docs/agentic-screening-service.md#7-the-deterministic-decision-gate
(claim gating rules: ../../../docs/agentic-screening-service.md#5-the-claim-matrix)

A pure function of claims and findings: no model, no randomness. "Could not check" is
never evidence against anyone: a claim is contradicted only by evidence that clears BOTH
a confidence floor and a legibility floor; an identity-number contradiction additionally
needs three concordant, checksum-valid reads. The Luhn check below is a synthetic
stand-in for a real identity-number checksum.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

CONFIDENCE_FLOOR = 0.8
LEGIBILITY_FLOOR = 0.7
IDENTITY_READS_REQUIRED = 3


class Status(StrEnum):
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    UNVERIFIABLE = "unverifiable"


class Outcome(StrEnum):
    INVESTIGATE = "INVESTIGATE"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    NOT_RECOMMENDED = "NOT_RECOMMENDED"
    CONSIDER = "CONSIDER"
    PROCEED = "PROCEED"


@dataclass(frozen=True)
class Evidence:
    value: str
    confidence: float
    legibility: float


@dataclass(frozen=True)
class Claim:
    id: str
    declared: str
    evidence: tuple[Evidence, ...] = ()
    is_identity: bool = False
    material: bool = True


def luhn_valid(number: str) -> bool:
    """Synthetic checksum used as a stand-in for an identity-number check."""
    # isascii() first: str.isdigit() also accepts Unicode digits such as superscripts,
    # some of which int() cannot parse. Identity numbers are ASCII digits only.
    if not (number.isascii() and number.isdigit()):
        return False
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def claim_status(claim: Claim) -> Status:
    legible = [
        e
        for e in claim.evidence
        if e.confidence >= CONFIDENCE_FLOOR and e.legibility >= LEGIBILITY_FLOOR
    ]
    if not legible:
        return Status.UNVERIFIABLE
    differing = [e for e in legible if e.value != claim.declared]
    if not differing:
        return Status.SUPPORTED
    if len(differing) < len(legible):
        return Status.UNVERIFIABLE  # conflicting legible evidence proves nothing
    if claim.is_identity:
        concordant = len({e.value for e in differing}) == 1
        valid = all(luhn_valid(e.value) for e in differing)
        if len(differing) < IDENTITY_READS_REQUIRED or not concordant or not valid:
            return Status.UNVERIFIABLE
    return Status.CONTRADICTED


@dataclass(frozen=True)
class GateResult:
    outcome: Outcome
    statuses: dict[str, Status]


def decide(
    claims: Sequence[Claim],
    *,
    integrity_finding: bool = False,
    required_item_declared_absent: bool = False,
    other_finding: bool = False,
    review_ratio: float = 0.5,
) -> GateResult:
    statuses = {c.id: claim_status(c) for c in claims}
    material = [c for c in claims if c.material]
    unverifiable_material = sum(statuses[c.id] is Status.UNVERIFIABLE for c in material)
    identity_contradicted = any(
        c.is_identity and statuses[c.id] is Status.CONTRADICTED for c in claims
    )
    any_contradiction = Status.CONTRADICTED in statuses.values()
    any_unverifiable = Status.UNVERIFIABLE in statuses.values()
    any_supported = Status.SUPPORTED in statuses.values()

    if integrity_finding or identity_contradicted:
        outcome = Outcome.INVESTIGATE
    elif material and unverifiable_material / len(material) >= review_ratio:
        outcome = Outcome.NEEDS_REVIEW
    elif required_item_declared_absent:
        outcome = Outcome.NOT_RECOMMENDED
    elif other_finding or any_contradiction or any_unverifiable or not any_supported:
        outcome = Outcome.CONSIDER
    else:
        outcome = Outcome.PROCEED
    return GateResult(outcome, statuses)
