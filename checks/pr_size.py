"""PR size norm: fail when changed lines (excluding lock and oracle files) exceed the limit."""

import os
import subprocess
import sys


def changed_lines(numstat):
    total = 0
    for line in numstat.splitlines():
        added, deleted, path = line.split("\t", 2)
        if path.endswith(".lock") or path.startswith("tests/oracles/") or added == "-":
            continue
        total += int(added) + int(deleted)
    return total


def main():
    numstat = subprocess.run(
        ["git", "diff", "--numstat", "--no-renames", f"{os.environ['BASE_SHA']}...HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout
    total, limit = changed_lines(numstat), int(os.environ["MAX_LINES"])
    print(f"changed lines: {total} (limit {limit})")
    return 1 if total > limit else 0


if __name__ == "__main__":
    sys.exit(main())
