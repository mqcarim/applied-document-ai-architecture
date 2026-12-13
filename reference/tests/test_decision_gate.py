"""Tests for the deterministic decision gate (all data synthetic; Luhn is a stand-in)."""

from hypothesis import assume, given
from hypothesis import strategies as st

from docai_patterns.decision_gate import (
    CONFIDENCE_FLOOR,
    LEGIBILITY_FLOOR,
    Claim,
    Evidence,
    Outcome,
    Status,
    claim_status,
    decide,
    luhn_valid,
)


def with_check_digit(body: str) -> str:
    for d in "0123456789":
        if luhn_valid(body + d):
            return body + d
    raise AssertionError


GOOD = Evidence("v", 0.95, 0.95)
ID_A, ID_B = with_check_digit("123456789"), with_check_digit("987654321")


def ev(value, conf=0.95, leg=0.95):
    return Evidence(value, conf, leg)


def supported(i="s"):
    return Claim(i, "v", (GOOD,))


def unverifiable(i="u"):
    return Claim(i, "v", ())


def contradicted(i="c"):
    return Claim(i, "v", (ev("other"),))


def test_luhn():
    assert luhn_valid("79927398713") and not luhn_valid("79927398710")


def test_integrity_finding_investigates():
    assert decide([supported()], integrity_finding=True).outcome is Outcome.INVESTIGATE


def test_identity_contradiction_needs_three_concordant_valid_reads():
    reads = tuple(ev(ID_B) for _ in range(3))
    claim = Claim("id", ID_A, reads, is_identity=True)
    assert claim_status(claim) is Status.CONTRADICTED
    assert decide([claim, supported()]).outcome is Outcome.INVESTIGATE
    two = Claim("id", ID_A, reads[:2], is_identity=True)
    assert claim_status(two) is Status.UNVERIFIABLE
    mixed = Claim("id", ID_A, (ev(ID_B), ev(ID_B), ev(with_check_digit("555555555"))), True)
    assert claim_status(mixed) is Status.UNVERIFIABLE
    bad = "123456780" if not luhn_valid("123456780") else "123456781"
    invalid = Claim("id", ID_A, tuple(ev(bad) for _ in range(3)), is_identity=True)
    assert claim_status(invalid) is Status.UNVERIFIABLE


def test_unverifiable_share_triggers_needs_review():
    claims = [supported("a"), unverifiable("b")]
    assert decide(claims, review_ratio=0.5).outcome is Outcome.NEEDS_REVIEW


def test_required_item_absent_not_recommended():
    claims = [supported("a"), supported("b"), supported("c"), unverifiable("d")]
    result = decide(claims, required_item_declared_absent=True)
    assert result.outcome is Outcome.NOT_RECOMMENDED


def test_any_contradiction_or_finding_or_no_support_is_consider():
    many = [supported(str(i)) for i in range(5)]
    assert decide(many + [contradicted()]).outcome is Outcome.CONSIDER
    assert decide(many, other_finding=True).outcome is Outcome.CONSIDER
    assert decide(many + [unverifiable()]).outcome is Outcome.CONSIDER
    assert decide([]).outcome is Outcome.CONSIDER


def test_clean_case_proceeds():
    assert decide([supported("a"), supported("b")]).outcome is Outcome.PROCEED


def test_conflicting_legible_evidence_is_unverifiable():
    claim = Claim("c", "v", (ev("v"), ev("other")))
    assert claim_status(claim) is Status.UNVERIFIABLE


@given(
    conf=st.floats(0, 1),
    leg=st.floats(0, 1),
    values=st.lists(st.sampled_from(["x", "y", ID_B]), min_size=1, max_size=5),
    identity=st.booleans(),
)
def test_illegible_or_low_confidence_evidence_never_contradicts(conf, leg, values, identity):
    assume(conf < CONFIDENCE_FLOOR or leg < LEGIBILITY_FLOOR)  # below-floor region only
    claim = Claim("c", ID_A if identity else "v", tuple(ev(v, conf, leg) for v in values), identity)
    assert claim_status(claim) is Status.UNVERIFIABLE


claim_st = st.builds(
    Claim,
    id=st.text("abc", min_size=1, max_size=2),
    declared=st.sampled_from(["v", "w"]),
    evidence=st.lists(
        st.builds(Evidence, st.sampled_from(["v", "w", "x"]), st.floats(0, 1), st.floats(0, 1)),
        max_size=4,
    ).map(tuple),
    is_identity=st.booleans(),
    material=st.booleans(),
)


@given(
    claims=st.lists(claim_st, max_size=6, unique_by=lambda c: c.id).flatmap(
        lambda cs: st.tuples(st.just(cs), st.permutations(cs))
    ),
    integrity=st.booleans(),
    absent=st.booleans(),
    finding=st.booleans(),
    ratio=st.floats(0.01, 1),
)
def test_gate_decision_does_not_depend_on_claim_order(claims, integrity, absent, finding, ratio):
    original, shuffled = claims
    kwargs = dict(
        integrity_finding=integrity,
        required_item_declared_absent=absent,
        other_finding=finding,
        review_ratio=ratio,
    )
    assert decide(original, **kwargs) == decide(shuffled, **kwargs)


# --- precedence: INVESTIGATE > NEEDS_REVIEW > NOT_RECOMMENDED > CONSIDER > PROCEED ---------


def identity_contradiction():
    reads = tuple(ev(ID_B) for _ in range(3))
    return Claim("id", ID_A, reads, is_identity=True)


def test_each_outcome_is_reachable_on_its_own():
    assert decide([supported()], integrity_finding=True).outcome is Outcome.INVESTIGATE
    assert decide([identity_contradiction()]).outcome is Outcome.INVESTIGATE
    assert decide([unverifiable()]).outcome is Outcome.NEEDS_REVIEW
    assert (
        decide([supported()], required_item_declared_absent=True).outcome is Outcome.NOT_RECOMMENDED
    )
    assert decide([supported()], other_finding=True).outcome is Outcome.CONSIDER
    assert decide([supported()]).outcome is Outcome.PROCEED


def test_investigate_beats_needs_review():
    review_case = [supported("a"), unverifiable("b")]
    assert decide(review_case).outcome is Outcome.NEEDS_REVIEW
    assert decide(review_case, integrity_finding=True).outcome is Outcome.INVESTIGATE
    both = [identity_contradiction(), unverifiable("b"), unverifiable("c")]
    assert decide(both).outcome is Outcome.INVESTIGATE


def test_needs_review_beats_not_recommended():
    claims = [supported("a"), unverifiable("b")]
    result = decide(claims, required_item_declared_absent=True)
    assert result.outcome is Outcome.NEEDS_REVIEW


def test_not_recommended_beats_consider():
    claims = [supported("a"), supported("b"), contradicted("c")]
    assert decide(claims).outcome is Outcome.CONSIDER
    assert decide(claims, required_item_declared_absent=True).outcome is Outcome.NOT_RECOMMENDED
    one = [supported("a")]
    result = decide(one, required_item_declared_absent=True, other_finding=True)
    assert result.outcome is Outcome.NOT_RECOMMENDED


def test_consider_beats_proceed():
    assert decide([supported("a")], other_finding=True).outcome is Outcome.CONSIDER
    assert decide([supported("a")]).outcome is Outcome.PROCEED


# --- materiality ----------------------------------------------------------------------------


def immaterial(claim):
    return Claim(claim.id, claim.declared, claim.evidence, claim.is_identity, material=False)


def test_immaterial_unverifiable_claims_do_not_trigger_review():
    claims = [supported("a"), immaterial(unverifiable("b"))]
    assert decide(claims, review_ratio=0.5).outcome is Outcome.CONSIDER  # not NEEDS_REVIEW
    only_immaterial = [immaterial(unverifiable("a"))]
    assert decide(only_immaterial).outcome is Outcome.CONSIDER


def test_immaterial_claims_do_not_dilute_the_material_ratio():
    claims = [unverifiable("a"), *[immaterial(supported(f"s{i}")) for i in range(3)]]
    assert decide(claims, review_ratio=0.5).outcome is Outcome.NEEDS_REVIEW


# --- a documented property, independent of the implementation -------------------------------


@given(st.lists(st.sampled_from(["supported", "unverifiable", "contradicted"]), max_size=6))
def test_unverifiable_never_yields_proceed(kinds):
    make = {"supported": supported, "unverifiable": unverifiable, "contradicted": contradicted}
    claims = [make[k](str(i)) for i, k in enumerate(kinds)]
    if any(k != "supported" for k in kinds) or not kinds:
        assert decide(claims).outcome is not Outcome.PROCEED


def test_luhn_rejects_anything_that_is_not_a_plain_digit_string():
    for text in ("", "abc", "7992739871x", "7992 7398 713", "-79927398713"):
        assert luhn_valid(text) is False


def test_luhn_doubles_every_second_digit_from_the_right():
    # "42": doubling the 4 gives 8 (no correction needed, 8 <= 9), and 8 + 2 = 10.
    # Subtracting 9 from 8 would give 1 + 2 = 3 and wrongly reject it.
    assert luhn_valid("42")
    assert not luhn_valid("43")
    # 9 doubles to 18, corrected to 9 (18 - 9): "59" -> 9 + (5*2-9 = 1) = 10
    assert luhn_valid("59")
    # a longer reference number from the Luhn literature
    assert luhn_valid("4539578763621486") and not luhn_valid("4539578763621487")


def test_luhn_rejects_unicode_digits_that_are_not_ascii():
    # str.isdigit() accepts superscript and other Unicode digits that int() cannot parse;
    # found by a generated mutation run. Such input must be invalid, not a crash.
    for s in ["²", "12²", "١٢٣٤", "１２３"]:
        assert luhn_valid(s) is False


def test_evidence_exactly_at_both_floors_counts_as_legible():
    at_floors = Claim("c", "declared", (Evidence("other", CONFIDENCE_FLOOR, LEGIBILITY_FLOOR),))
    assert claim_status(at_floors) is Status.CONTRADICTED
    agreeing = Claim("c", "declared", (Evidence("declared", CONFIDENCE_FLOOR, LEGIBILITY_FLOOR),))
    assert claim_status(agreeing) is Status.SUPPORTED


def test_evidence_just_below_either_floor_is_ignored():
    below_confidence = Evidence("other", CONFIDENCE_FLOOR - 0.001, 1.0)
    below_legibility = Evidence("other", 1.0, LEGIBILITY_FLOOR - 0.001)
    assert claim_status(Claim("c", "declared", (below_confidence,))) is Status.UNVERIFIABLE
    assert claim_status(Claim("c", "declared", (below_legibility,))) is Status.UNVERIFIABLE


def test_the_result_carries_the_status_of_every_claim_by_id():
    result = decide([supported("s1"), unverifiable("u1"), contradicted("c1")])
    assert result.statuses == {
        "s1": Status.SUPPORTED,
        "u1": Status.UNVERIFIABLE,
        "c1": Status.CONTRADICTED,
    }
