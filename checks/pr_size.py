"""PR size norm: fail when changed lines (minus the policy's exclusions) exceed the limit."""

import fnmatch
import os
import subprocess
import sys

DEFAULT_EXCLUDE = ("*.lock", "tests/oracles/*")


def changed_lines(numstat, exclude=DEFAULT_EXCLUDE):
    total = 0
    for line in numstat.splitlines():
        added, deleted, path = line.split("\t", 2)
        if added == "-" or any(fnmatch.fnmatch(path, pattern) for pattern in exclude):
            continue
        total += int(added) + int(deleted)
    return total


def main():
    numstat = subprocess.run(
        ["git", "diff", "--numstat", "--no-renames", f"{os.environ['BASE_SHA']}...HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout
    exclude = [x for x in os.environ.get("SIZE_EXCLUDE", "").split(",") if x]
    total, limit = changed_lines(numstat, exclude), int(os.environ["MAX_LINES"])
    print(f"changed lines: {total} (limit {limit})")
    return 1 if total > limit else 0


if __name__ == "__main__":
    sys.exit(main())
