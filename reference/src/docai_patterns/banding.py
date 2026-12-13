"""Fail-closed worst-field confidence banding.

Illustrates: ../../../docs/sovereign-ai-platform.md (section 4, OCR-grounded confidence and
fail-closed routing) and the fail-open case study in
../../../benchmarks/extraction-benchmark.md (case-study-the-fail-open-defect).

The document band is the worst field band, and the worst of NO fields is RED. Floors
(failed extraction, incomplete, truncated list) can only escalate a band, never relax it.
An exception must become ``extraction_failed=True`` with the reason recorded, never an
empty field list that looks like a valid answer. ``incomplete`` is also derived: a declared
required field that is absent or empty (score None) floors the document at AMBER, even when
every other field is green.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from enum import IntEnum


class Band(IntEnum):
    """Ordered by severity: a higher value is worse."""

    GREEN = 0
    AMBER = 1
    RED = 2


# Illustrative defaults. A real deployment sets these per document template from a labelled set.
GREEN_AT = 0.9
AMBER_AT = 0.7


def band_for(score: float, green_at: float = GREEN_AT, amber_at: float = AMBER_AT) -> Band:
    if score >= green_at:
        return Band.GREEN
    if score >= amber_at:
        return Band.AMBER
    return Band.RED


def worst(bands: Iterable[Band]) -> Band:
    """Worst band; the worst of an empty set is RED, never GREEN."""
    return max(bands, default=Band.RED)


def document_band(
    field_bands: Iterable[Band],
    *,
    extraction_failed: bool = False,
    incomplete: bool = False,
    truncated_list: bool = False,
) -> Band:
    band = worst(field_bands)
    if extraction_failed:
        return Band.RED
    if incomplete or truncated_list:
        band = max(band, Band.AMBER)
    return band


@dataclass(frozen=True)
class Extraction:
    """Field scores; a score of None means the field was read but came back empty."""

    field_scores: Mapping[str, float | None]
    extraction_failed: bool
    failure_reason: str | None = None


def extract_or_fail(extractor: Callable[[], Mapping[str, float | None]]) -> Extraction:
    """Run an extractor; turn any exception into a recorded failure, not an empty result."""
    try:
        return Extraction(dict(extractor()), extraction_failed=False)
    except Exception as exc:
        return Extraction({}, True, f"extractor raised {type(exc).__name__}")


@dataclass(frozen=True)
class BandResult:
    band: Band
    reasons: tuple[str, ...]


def assess_extraction(
    result: Extraction,
    *,
    required_fields: Collection[str] = frozenset(),
    incomplete: bool = False,
    truncated_list: bool = False,
) -> BandResult:
    """Band an extraction and say why. A required field that is absent or empty floors AMBER."""
    reasons: list[str] = []
    if result.extraction_failed:
        reasons.append(result.failure_reason or "extraction failed")
    if not result.field_scores and not result.extraction_failed:
        reasons.append("no fields extracted")
    empty = sorted(f for f in required_fields if result.field_scores.get(f) is None)
    reasons += [f"required field empty: {f}" for f in empty]
    if incomplete:
        reasons.append("marked incomplete")
    if truncated_list:
        reasons.append("list truncated")
    scored = (band_for(s) for s in result.field_scores.values() if s is not None)
    band = document_band(
        scored,
        extraction_failed=result.extraction_failed,
        incomplete=incomplete or bool(empty),
        truncated_list=truncated_list,
    )
    return BandResult(band, tuple(reasons))


def band_extraction(
    result: Extraction,
    *,
    required_fields: Collection[str] = frozenset(),
    incomplete: bool = False,
    truncated_list: bool = False,
) -> Band:
    """Just the band; see assess_extraction for the reasons."""
    return assess_extraction(
        result,
        required_fields=required_fields,
        incomplete=incomplete,
        truncated_list=truncated_list,
    ).band
