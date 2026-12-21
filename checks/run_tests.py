"""Test gate, used by CI and by the self-test. Run from the app root.

Does not trust the pytest exit code alone, and ignores config files a PR could add.
Limit: PR code runs in the same process and could forge the report. Code review covers that.
"""

import csv
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


def main() -> int:
    report = Path(tempfile.mkdtemp()) / "report.xml"
    cmd = [sys.executable, "-P", "-m", "pytest", "-c", "pyproject.toml", "--rootdir", ".",
           "--noconftest", "-p", "no:cacheprovider", f"--junitxml={report}",
           "--cov=policy_reserve", "--cov-config=pyproject.toml",
           f"--cov-fail-under={os.environ.get('MIN_COVERAGE', '80')}"]
    code = subprocess.run(cmd).returncode
    if code != 0:
        return code
    if not report.is_file():
        print("GATE FAIL: pytest ended without writing a report")
        return 1
    with open("tests/oracles/synthetic_reserve_cases.csv", newline="") as handle:
        expected = len(list(csv.DictReader(handle)))
    ran = [c for c in ET.parse(report).iter("testcase")
           if c.get("name", "").startswith("test_matches_synthetic_oracle[")
           and c.find("skipped") is None]
    if expected == 0 or len(ran) != expected:
        print(f"GATE FAIL: {len(ran)} of {expected} oracle cases ran")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
