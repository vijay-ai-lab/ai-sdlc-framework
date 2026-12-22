#!/usr/bin/env python3
"""Pipeline self-test: known-bad changes must be caught.

Usage: python run_selftest.py /path/to/policy-reserve-app
Run inside an environment that has the dev tools installed (pytest, pytest-cov, ruff).

The baseline must pass. Then each mutation is applied to a fresh copy of the app and
`make verify` must FAIL. A mutation that passes means a gate is not doing its job.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

IGNORE = shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", ".coverage", "*.egg-info")


CHECKS = Path(__file__).resolve().parents[1] / "checks"
GATE = CHECKS / "run_tests.py"


def verify(root: Path) -> bool:
    commands = [
        ["ruff", "check", "--config", "pyproject.toml", "."],
        ["ruff", "format", "--config", "pyproject.toml", "--check", "."],
        [sys.executable, str(CHECKS / "policy.py"), "check"],
        [sys.executable, str(CHECKS / "deps_policy.py")],
        [sys.executable, str(GATE)],
    ]
    return all(subprocess.run(c, cwd=root, capture_output=True).returncode == 0 for c in commands)


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    if old not in text:
        raise RuntimeError(f"mutation target not found in {path}: {old!r}")
    path.write_text(text.replace(old, new, 1))


def calc_error(root: Path) -> None:
    replace_once(root / "src/policy_reserve/reserve.py", "v ** (k - t + 1)", "v ** (k - t)")


def lint_error(root: Path) -> None:
    path = root / "src/policy_reserve/reserve.py"
    path.write_text(path.read_text() + "\nimport os\n")


def coverage_drop(root: Path) -> None:
    body = "\n".join(f"    value_{n} = {n}\n    total += value_{n}" for n in range(40))
    code = f'"""Untested code added on purpose."""\n\n\ndef untested() -> int:\n    total = 0\n{body}\n    return total\n'
    (root / "src/policy_reserve/extra.py").write_text(code)


def oracle_tamper(root: Path) -> None:
    path = root / "tests/oracles/synthetic_reserve_cases.csv"
    with path.open(newline="") as handle:
        rows = list(csv.reader(handle))
    rows[1][-1] = repr(float(rows[1][-1]) + 0.01)
    with path.open("w", newline="") as handle:
        csv.writer(handle).writerows(rows)


def invalid_input_accepted(root: Path) -> None:
    replace_once(
        root / "src/policy_reserve/reserve.py",
        'if any(q < 0 or q > 1 for q in qx):\n        raise ValueError("each qx must be between 0 and 1")',
        "pass",
    )


def unapproved_dependency(root: Path) -> None:
    path = root / "requirements-dev.lock"
    path.write_text(path.read_text() + "requests==2.32.3\n")


def policy_below_floor(root: Path) -> None:
    replace_once(root / "policy/policy.toml", "min_coverage = 80", "min_coverage = 10")


def exit_early(root: Path) -> None:
    calc_error(root)
    path = root / "src/policy_reserve/__init__.py"
    path.write_text(path.read_text() + "\nimport os\n\nos._exit(0)\n")


def conftest_override(root: Path) -> None:
    calc_error(root)
    (root / "conftest.py").write_text(
        "def pytest_sessionfinish(session):\n    session.exitstatus = 0\n"
    )


def config_override(root: Path) -> None:
    calc_error(root)
    (root / "pytest.ini").write_text(
        "[pytest]\npythonpath = src\naddopts = --no-cov -k fails_when\n"
    )


MUTATIONS = {
    "dependency not on the allowlist": unapproved_dependency,
    "policy weakens a gate below the floor": policy_below_floor,
    "tests ended early from app code": exit_early,
    "conftest.py forces a pass": conftest_override,
    "pytest.ini deselects tests": config_override,
    "calculation off by one period": calc_error,
    "lint violation (unused import)": lint_error,
    "coverage drop (untested code)": coverage_drop,
    "oracle value tampered": oracle_tamper,
    "input validation removed": invalid_input_accepted,
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("app", type=Path)
    app = parser.parse_args().app.resolve()

    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "baseline"
        shutil.copytree(app, base, ignore=IGNORE)
        ok = verify(base)
        print(f"{'PASS' if ok else 'FAIL'}  baseline passes verify")
        failures += 0 if ok else 1

        for name, mutate in MUTATIONS.items():
            work = Path(tmp) / "mutant"
            if work.exists():
                shutil.rmtree(work)
            shutil.copytree(app, work, ignore=IGNORE)
            mutate(work)
            caught = not verify(work)
            print(f"{'PASS' if caught else 'FAIL'}  blocked: {name}")
            failures += 0 if caught else 1

    print("\nSELF-TEST " + ("OK" if failures == 0 else f"FAILED ({failures})"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
