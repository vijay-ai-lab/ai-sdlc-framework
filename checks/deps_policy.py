"""Dependency allowlist: every package in the listed files must be approved in the policy.

Run from the app root. CI passes the allowlist from the policy's BASE commit in env DEP_ALLOWED
and DEP_FILES; local runs and the self-test read policy/policy.toml. Lock files must pin every
package with == and may not use URLs, VCS sources or option lines (except --hash).
"""

import os
import re
import sys
import tomllib
from pathlib import Path

# python -I (used in CI) drops the script folder from sys.path; add the trusted framework folder back.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import policy  # noqa: E402

REQ = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?\s*==\s*[A-Za-z0-9.!+*_-]+\s*(;.*)?$")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*")


def requirement_lines(text):
    joined = text.replace("\\\n", " ")
    for raw in joined.splitlines():
        line = raw.split(" #")[0].strip()
        if line and not line.startswith("#"):
            yield re.sub(r"\s--hash=\S+", "", line).strip()


def lock_names(text):
    names, problems = [], []
    for line in requirement_lines(text):
        match = REQ.match(line)
        if line.startswith("-") or "://" in line or "@" in line or not match:
            problems.append(f"not a plain pinned requirement: {line!r}")
        else:
            names.append(match.group(1))
    return names, problems


def pyproject_names(text):
    data = tomllib.loads(text).get("project", {})
    specs = list(data.get("dependencies", []))
    for extra in data.get("optional-dependencies", {}).values():
        specs += extra
    return [NAME.match(s).group(0) for s in specs if NAME.match(s)]


def check(allowed, files, root="."):
    allowed = {policy.norm(n) for n in allowed}
    problems = []
    found = []
    for rel in files:
        path = Path(root) / rel
        if not path.is_file():
            problems.append(f"listed file is missing: {rel}")
            continue
        names, bad = lock_names(path.read_text())
        found += names
        problems += bad
    pyproject = Path(root) / "pyproject.toml"
    if pyproject.is_file():
        found += pyproject_names(pyproject.read_text())
    for name in sorted({policy.norm(n) for n in found} - allowed):
        problems.append(f"package not on the allowlist: {name}")
    return problems


def main():
    try:
        if os.environ.get("DEP_ALLOWED") is not None:
            allowed = [n for n in os.environ["DEP_ALLOWED"].split(",") if n]
            files = [f for f in os.environ.get("DEP_FILES", "").split(",") if f]
        else:
            cfg = policy.load_file(".")
            allowed, files = cfg["dep_allowed"], cfg["dep_files"]
    except policy.PolicyError as error:
        print(f"DEPS FAIL: {error}")
        return 1
    problems = check(allowed, files)
    for item in problems:
        print(f"DEPS FAIL: {item}")
    if not problems:
        print("all dependencies are on the allowlist")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
