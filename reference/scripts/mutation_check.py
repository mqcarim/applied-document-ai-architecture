"""Prove the tests are not vacuous: break the code five ways, expect the suite to fail.

Each mutation is applied to a temporary copy of the package, never in place, so there is
nothing to restore. Exits non-zero unless the unmutated control passes and every mutation
makes pytest fail with ordinary test failures (exit code 1).
"""

from __future__ import annotations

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
        "if not isinstance(outcome, ProviderError):",
        "if isinstance(outcome, Ok):",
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
]


def run_pytest(workdir: Path) -> tuple[int, list[str]]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-x", "-rf", "-p", "no:cacheprovider"],
        cwd=workdir,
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
    print("all mutations caught" if ok else "MUTATION CHECK FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
