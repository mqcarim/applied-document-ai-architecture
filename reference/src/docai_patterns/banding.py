"""Fail-closed worst-field confidence banding.

Illustrates: ../../../docs/sovereign-ai-platform.md (section 4, OCR-grounded confidence and
fail-closed routing) and the fail-open case study in
../../../benchmarks/extraction-benchmark.md (case-study-the-fail-open-defect).

The document band is the worst field band, and the worst of NO fields is RED. Floors
(failed extraction, incomplete, truncated list) can only escalate a band, never relax it.
An exception must become ``extraction_failed=True``, never an empty field list that
looks like a valid answer.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import IntEnum


class Band(IntEnum):
    """Ordered by severity: a higher value is worse."""

    GREEN = 0
    AMBER = 1
    RED = 2


def band_for(score: float, green_at: float = 8 / 9, amber_at: float = 13 / 18) -> Band:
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
    field_scores: Mapping[str, float]
    extraction_failed: bool


def extract_or_fail(extractor: Callable[[], Mapping[str, float]]) -> Extraction:
    """Run an extractor; turn any exception into a failure flag, not an empty result."""
    try:
        return Extraction(dict(extractor()), extraction_failed=False)
    except Exception:
        return Extraction({}, extraction_failed=True)


def band_extraction(
    result: Extraction, *, incomplete: bool = False, truncated_list: bool = False
) -> Band:
    return document_band(
        (band_for(s) for s in result.field_scores.values()),
        extraction_failed=result.extraction_failed,
        incomplete=incomplete,
        truncated_list=truncated_list,
    )
