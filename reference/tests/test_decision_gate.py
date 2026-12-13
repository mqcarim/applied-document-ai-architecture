"""Tests for the deterministic decision gate (all data synthetic; Luhn is a stand-in)."""

from hypothesis import given
from hypothesis import strategies as st

from docai_patterns.decision_gate import (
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
    if conf >= 0.8 and leg >= 0.7:
        return  # only the below-floor region is under test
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
    claims=st.lists(claim_st, max_size=6, unique_by=lambda c: c.id),
    integrity=st.booleans(),
    absent=st.booleans(),
    finding=st.booleans(),
    ratio=st.floats(0.01, 1),
)
def test_gate_is_deterministic_and_order_independent(claims, integrity, absent, finding, ratio):
    kwargs = dict(
        integrity_finding=integrity,
        required_item_declared_absent=absent,
        other_finding=finding,
        review_ratio=ratio,
    )
    first = decide(claims, **kwargs)
    assert decide(claims, **kwargs) == first
    assert decide(list(reversed(claims)), **kwargs).outcome == first.outcome
