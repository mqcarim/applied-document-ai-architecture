"""Tests for fail-closed banding (all data synthetic)."""

from hypothesis import given
from hypothesis import strategies as st

from docai_patterns.banding import (
    Band,
    band_extraction,
    band_for,
    document_band,
    extract_or_fail,
    worst,
)

bands = st.sampled_from(list(Band))


def test_band_thresholds():
    assert band_for(1.0) is Band.GREEN
    assert band_for(8 / 9) is Band.GREEN
    assert band_for(0.8) is Band.AMBER
    assert band_for(13 / 18) is Band.AMBER
    assert band_for(0.5) is Band.RED


def test_empty_extraction_must_not_be_green_postmortem_regression():
    """An empty extraction once produced GREEN and was auto-approved."""
    assert worst([]) is Band.RED
    assert document_band([]) is Band.RED


def test_exception_becomes_failure_flag_not_empty_list():
    def boom():
        raise TimeoutError("provider withdrew the model")

    result = extract_or_fail(boom)
    assert result.extraction_failed
    assert band_extraction(result) is Band.RED


def test_failed_extraction_is_red_even_with_reliable_fields():
    assert document_band([Band.GREEN, Band.GREEN], extraction_failed=True) is Band.RED


def test_floors_escalate_green_to_amber():
    assert document_band([Band.GREEN], incomplete=True) is Band.AMBER
    assert document_band([Band.GREEN], truncated_list=True) is Band.AMBER
    assert document_band([Band.RED], incomplete=True) is Band.RED


def test_healthy_extraction_is_green():
    ok = extract_or_fail(lambda: {"total": 1.0, "date": 0.95})
    assert band_extraction(ok) is Band.GREEN


@given(base=st.lists(bands, min_size=1), extra=bands)
def test_adding_a_field_never_lowers_a_nonempty_band(base, extra):
    assert document_band(base + [extra]) >= document_band(base)


@given(
    base=st.lists(bands),
    failed=st.booleans(),
    incomplete=st.booleans(),
    truncated=st.booleans(),
)
def test_setting_a_floor_flag_never_lowers_the_band(base, failed, incomplete, truncated):
    plain = document_band(base)
    flagged = document_band(
        base, extraction_failed=failed, incomplete=incomplete, truncated_list=truncated
    )
    assert flagged >= plain
