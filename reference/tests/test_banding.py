"""Tests for fail-closed banding (all data synthetic)."""

from hypothesis import given
from hypothesis import strategies as st

from docai_patterns.banding import (
    Band,
    Extraction,
    assess_extraction,
    band_extraction,
    band_for,
    document_band,
    extract_or_fail,
    worst,
)

bands = st.sampled_from(list(Band))


def test_band_thresholds():
    assert band_for(1.0) is Band.GREEN
    assert band_for(0.9) is Band.GREEN
    assert band_for(0.8999) is Band.AMBER
    assert band_for(0.7) is Band.AMBER
    assert band_for(0.6999) is Band.RED
    assert band_for(0.0) is Band.RED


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


def test_the_failure_reason_is_recorded_not_swallowed():
    def boom():
        raise TimeoutError("provider withdrew the model")

    result = extract_or_fail(boom)
    assert result.failure_reason == "extractor raised TimeoutError"
    assessed = assess_extraction(result)
    assert assessed.band is Band.RED
    assert "extractor raised TimeoutError" in assessed.reasons


def test_empty_ai_field_beside_green_barcode_fields_needs_review():
    """The documented failure: barcode fields read fine, the AI-read field came back empty."""
    result = extract_or_fail(lambda: {"barcode_id": 1.0, "barcode_site": 1.0, "ai_name": None})
    required = frozenset({"barcode_id", "barcode_site", "ai_name"})
    assessed = assess_extraction(result, required_fields=required)
    assert assessed.band is Band.AMBER
    assert "required field empty: ai_name" in assessed.reasons
    # With no declared requirements the same read looks clean: the set is what makes it safe.
    assert assess_extraction(result).band is Band.GREEN


def test_absent_required_field_is_the_same_as_an_empty_one():
    result = extract_or_fail(lambda: {"barcode_id": 1.0})
    assessed = assess_extraction(result, required_fields=frozenset({"barcode_id", "ai_name"}))
    assert assessed.band is Band.AMBER
    assert assessed.reasons == ("required field empty: ai_name",)


def test_all_required_fields_present_stays_green_with_no_reasons():
    result = extract_or_fail(lambda: {"a": 1.0, "b": 0.95})
    assessed = assess_extraction(result, required_fields=frozenset({"a", "b"}))
    assert assessed.band is Band.GREEN and assessed.reasons == ()


def test_explicit_floors_are_recorded_as_reasons():
    result = extract_or_fail(lambda: {"a": 1.0})
    assessed = assess_extraction(result, incomplete=True, truncated_list=True)
    assert assessed.band is Band.AMBER
    assert set(assessed.reasons) == {"marked incomplete", "list truncated"}


def test_no_fields_at_all_is_red_with_a_reason():
    assessed = assess_extraction(extract_or_fail(dict))
    assert assessed.band is Band.RED and "no fields extracted" in assessed.reasons


def test_failed_extraction_is_red_even_with_reliable_fields():
    assert document_band([Band.GREEN, Band.GREEN], extraction_failed=True) is Band.RED


def test_floors_escalate_green_to_amber():
    assert document_band([Band.GREEN], incomplete=True) is Band.AMBER
    assert document_band([Band.GREEN], truncated_list=True) is Band.AMBER
    assert document_band([Band.RED], incomplete=True) is Band.RED


def test_healthy_extraction_is_green():
    ok = extract_or_fail(lambda: {"total": 1.0, "date": 0.95})
    assert band_extraction(ok) is Band.GREEN


@given(st.lists(st.floats(0, 1), min_size=1, max_size=8))
def test_document_band_is_the_band_of_the_lowest_field_score(scores):
    """Documented rule: the document is only as reliable as its least reliable field."""
    assert document_band(band_for(s) for s in scores) is band_for(min(scores))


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


def test_a_successful_extraction_is_recorded_as_not_failed():
    result = extract_or_fail(lambda: {"total": 0.97})
    assert result.extraction_failed is False
    assert result.failure_reason is None
    assert dict(result.field_scores) == {"total": 0.97}


def test_a_failure_without_a_recorded_reason_still_explains_itself():
    result = assess_extraction(Extraction({}, extraction_failed=True))
    assert result.band is Band.RED
    assert result.reasons == ("extraction failed",)


def test_failure_is_red_whatever_the_field_scores_say():
    failed = Extraction({"total": 0.99}, extraction_failed=True, failure_reason="boom")
    result = assess_extraction(failed)
    assert result.band is Band.RED
    assert result.reasons == ("boom",)
    assert band_extraction(failed) is Band.RED


def test_a_truncated_list_alone_floors_an_otherwise_green_extraction_at_amber():
    clean = Extraction({"total": 0.99}, extraction_failed=False)
    assert assess_extraction(clean).band is Band.GREEN
    truncated = assess_extraction(clean, truncated_list=True)
    assert truncated.band is Band.AMBER
    assert truncated.reasons == ("list truncated",)


def test_band_extraction_honours_every_floor_it_is_given():
    clean = Extraction({"total": 0.99}, extraction_failed=False)
    assert band_extraction(clean) is Band.GREEN
    assert band_extraction(clean, incomplete=True) is Band.AMBER
    assert band_extraction(clean, truncated_list=True) is Band.AMBER
    assert band_extraction(clean, required_fields={"total", "date"}) is Band.AMBER
    assert band_extraction(clean, required_fields={"total"}) is Band.GREEN
