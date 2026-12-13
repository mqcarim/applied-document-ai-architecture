"""Prove the tests are not vacuous: break the code in each way listed in MUTATIONS (below),
expect the suite to fail every time.

Each mutation is applied to a temporary copy of the package, never in place, so there is
nothing to restore. Exits non-zero unless the unmutated control passes and every mutation
makes pytest fail with ordinary test failures (exit code 1).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = "src/docai_patterns"

MUTATIONS = [
    (
        "empty-set worst returns GREEN",
        f"{PKG}/banding.py",
        "return max(bands, default=Band.RED)",
        "return max(bands, default=Band.GREEN)",
    ),
    (
        "fallback continues after a policy block",
        f"{PKG}/fallback.py",
        "if not isinstance(outcome, ProviderError) or tried == len(providers):",
        "if isinstance(outcome, Ok) or tried == len(providers):",
    ),
    (
        "ACL filter skipped",
        f"{PKG}/retrieval.py",
        "permitted = [d for d in corpus if d.groups & caller_groups]",
        "permitted = list(corpus)",
    ),
    (
        "timestamp dropped from the row hash",
        f"{PKG}/ledger.py",
        "_canonical([seq, ts, kind, payload_sha256, prev_hash])",
        "_canonical([seq, kind, payload_sha256, prev_hash])",
    ),
    (
        "prev_hash dropped from the row hash",
        f"{PKG}/ledger.py",
        "_canonical([seq, ts, kind, payload_sha256, prev_hash])",
        "_canonical([seq, ts, kind, payload_sha256])",
    ),
    (
        "legibility floor dropped",
        f"{PKG}/decision_gate.py",
        "if e.confidence >= CONFIDENCE_FLOOR and e.legibility >= LEGIBILITY_FLOOR",
        "if e.confidence >= CONFIDENCE_FLOOR",
    ),
    (
        "hybrid retrieval loses the vector branch",
        f"{PKG}/retrieval.py",
        "rrf([bm25_rank(query, permitted), vector_rank(query, permitted)])",
        "rrf([bm25_rank(query, permitted)])",
    ),
    (
        "hybrid retrieval loses the BM25 branch",
        f"{PKG}/retrieval.py",
        "rrf([bm25_rank(query, permitted), vector_rank(query, permitted)])",
        "rrf([vector_rank(query, permitted)])",
    ),
    (
        "RRF_K set to 1",
        f"{PKG}/retrieval.py",
        "RRF_K = 60  # Cormack",
        "RRF_K = 1  # Cormack",
    ),
    (
        "NEEDS_REVIEW and NOT_RECOMMENDED swapped in precedence",
        f"{PKG}/decision_gate.py",
        """    elif material and unverifiable_material / len(material) >= review_ratio:
        outcome = Outcome.NEEDS_REVIEW
    elif required_item_declared_absent:
        outcome = Outcome.NOT_RECOMMENDED
""",
        """    elif required_item_declared_absent:
        outcome = Outcome.NOT_RECOMMENDED
    elif material and unverifiable_material / len(material) >= review_ratio:
        outcome = Outcome.NEEDS_REVIEW
""",
    ),
    (
        "NEEDS_REVIEW evaluated before INVESTIGATE",
        f"{PKG}/decision_gate.py",
        """    if integrity_finding or identity_contradicted:
        outcome = Outcome.INVESTIGATE
    elif material and unverifiable_material / len(material) >= review_ratio:
        outcome = Outcome.NEEDS_REVIEW
""",
        """    if material and unverifiable_material / len(material) >= review_ratio:
        outcome = Outcome.NEEDS_REVIEW
    elif integrity_finding or identity_contradicted:
        outcome = Outcome.INVESTIGATE
""",
    ),
    (
        "decision gate ignores material",
        f"{PKG}/decision_gate.py",
        "material = [c for c in claims if c.material]",
        "material = list(claims)",
    ),
    (
        "ledger sequence check removed",
        f"{PKG}/ledger.py",
        "if seq != expected_seq:",
        "if False:",
    ),
    (
        "seq dropped from the row hash",
        f"{PKG}/ledger.py",
        "_canonical([seq, ts, kind, payload_sha256, prev_hash])",
        "_canonical([ts, kind, payload_sha256, prev_hash])",
    ),
    (
        "derived incomplete ignored for empty required fields",
        f"{PKG}/banding.py",
        "incomplete=incomplete or bool(empty),",
        "incomplete=incomplete,",
    ),
    (
        "raised timeout not treated as a provider error",
        f"{PKG}/fallback.py",
        "PROVIDER_FAULTS = (TimeoutError, ConnectionError)",
        "PROVIDER_FAULTS = ()",
    ),
    (
        "empty ledger reported OK",
        f"{PKG}/ledger.py",
        'return VerifyResult(allow_empty, 0, reason="EMPTY: 0 rows", empty=True)',
        'return VerifyResult(True, 0, reason="EMPTY: 0 rows", empty=True)',
    ),
    (
        "raised ConnectionError not treated as a provider error",
        f"{PKG}/fallback.py",
        "PROVIDER_FAULTS = (TimeoutError, ConnectionError)",
        "PROVIDER_FAULTS = (TimeoutError,)",
    ),
    (
        "ledger verify ignores the prev_hash link",
        f"{PKG}/ledger.py",
        "elif prev_hash != prev:",
        "elif False:",
    ),
    (
        "ledger append uses a deferred BEGIN",
        f"{PKG}/ledger.py",
        'self._db.execute("BEGIN IMMEDIATE")',
        'self._db.execute("BEGIN")',
    ),
    (
        "ACL requires ALL document groups instead of ANY",
        f"{PKG}/retrieval.py",
        "permitted = [d for d in corpus if d.groups & caller_groups]",
        "permitted = [d for d in corpus if d.groups <= caller_groups]",
    ),
    (
        "BM25 IDF dropped",
        f"{PKG}/retrieval.py",
        "idf = math.log(1 + (len(docs) - df[term] + 0.5) / (df[term] + 0.5))",
        "idf = 1.0",
    ),
]


def run_pytest(workdir: Path) -> tuple[int, list[str]]:
    # Tests import the installed package; put the copy's src first so the mutation is the
    # code under test, not the unmutated install.
    env = {**os.environ, "PYTHONPATH": str(workdir / "src")}
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-x", "-rf", "-p", "no:cacheprovider"],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    failed = [line for line in proc.stdout.splitlines() if line.startswith("FAILED")]
    return proc.returncode, failed


def fresh_copy(tmp: Path) -> Path:
    dest = tmp / "copy"
    ignore = shutil.ignore_patterns(
        ".venv", "__pycache__", ".pytest_cache", ".hypothesis", ".ruff_cache", "*.db", "*.egg-info"
    )
    shutil.copytree(ROOT, dest, ignore=ignore)
    return dest


def main() -> int:
    ok = True
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        code, _ = run_pytest(fresh_copy(tmp))
        print(f"control (unmutated): {'PASS' if code == 0 else 'FAIL'}")
        ok &= code == 0
        for name, rel, old, new in MUTATIONS:
            shutil.rmtree(tmp / "copy")
            work = fresh_copy(tmp)
            target = work / rel
            text = target.read_text(encoding="utf-8")
            if text.count(old) != 1:
                print(f"mutation '{name}': pattern not found exactly once in {rel}")
                ok = False
                continue
            target.write_text(text.replace(old, new), encoding="utf-8")
            code, failed = run_pytest(work)
            caught = code == 1 and bool(failed)
            print(f"mutation '{name}': {'CAUGHT' if caught else 'NOT CAUGHT'}")
            for line in failed[:3]:
                print(f"    {line}")
            ok &= caught
    print(
        f"all {len(MUTATIONS)} mutations caught"
        if ok
        else f"MUTATION CHECK FAILED ({len(MUTATIONS)} mutations)"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
