"""Agent pull requests must not change protected paths.

A pull request opened by a bot account (an agent) fails when it changes a protected file.
People may change protected files, with code-owner review. Dependabot is exempt from this
rule; its pull requests still need review.
"""

import fnmatch
import os
import subprocess
import sys

EXEMPT_AUTHORS = {"dependabot[bot]"}


def is_agent(login, kind):
    return (kind == "Bot" or login.endswith("[bot]")) and login not in EXEMPT_AUTHORS


def is_protected(path, patterns):
    name = path.rsplit("/", 1)[-1]
    for pattern in patterns:
        if "/" in pattern:
            if fnmatch.fnmatchcase(path, pattern):
                return True
        elif fnmatch.fnmatchcase(name, pattern) or fnmatch.fnmatchcase(path, pattern):
            return True
    return False


def evaluate(login, kind, paths, patterns):
    """Return (ok, message)."""
    if not is_agent(login, kind):
        return True, f"author {login} is not an agent: nothing to check"
    hit = sorted(p for p in paths if is_protected(p, patterns))
    if hit:
        listing = "\n  ".join(hit)
        return False, (
            f"PROTECTED PATHS FAIL: agent {login} changed protected files:\n  {listing}\n"
            "A person must make these changes in their own pull request."
        )
    return True, f"agent {login} changed {len(paths)} file(s), none protected"


def changed_paths(base_sha):
    out = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", f"{base_sha}...HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout
    return [p for p in out.split("\0") if p]


def main():
    patterns = [x for x in os.environ.get("PROTECTED", "").split(",") if x]
    if not patterns:
        print("PROTECTED PATHS FAIL: no protected list was provided")
        return 1
    ok, message = evaluate(
        os.environ.get("PR_AUTHOR", ""),
        os.environ.get("PR_AUTHOR_TYPE", ""),
        changed_paths(os.environ["BASE_SHA"]),
        patterns,
    )
    print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
