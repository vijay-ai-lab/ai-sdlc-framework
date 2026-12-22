"""Per-app policy file: load, validate, resolve from the right commit.

Usage:
  policy.py check [app_dir]     validate app_dir/policy/policy.toml (local runs, self-test)
  policy.py resolve <app_dir>   CI: print key=value lines for GITHUB_OUTPUT. In a pull request
                                the policy comes from the BASE commit (env EVENT_NAME, BASE_SHA).
"""

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

POLICY_PATH = "policy/policy.toml"
FLOOR_COVERAGE = 80  # an app may ask for more, never less
CEILING_LINES = 600  # an app may ask for fewer, never more

# Paths that an agent-authored pull request may never change. An app may add to this list
# (policy [protected].extra), never remove from it. Patterns without a slash match the file
# name at any depth; patterns with a slash match the whole path.
PROTECTED_FLOOR = (
    ".github/*", "policy/*", "CODEOWNERS", "AGENTS.md", "CLAUDE.md", "Makefile",
    ".claude/*", ".githooks/*", ".husky/*", ".pre-commit-config.yaml",
    "pyproject.toml", "conftest.py", "pytest.ini", "tox.ini", "setup.cfg", "setup.py",
    ".coveragerc", "ruff.toml", ".ruff.toml", "*.lock", "requirements*.in", "requirements*.txt",
)

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")
RELPATH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
PATTERN = re.compile(r"^[A-Za-z0-9_*./-]+$")
PREFIX = re.compile(r"^[A-Za-z0-9_\[\]-]+$")
USER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")
PKG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class PolicyError(Exception):
    pass


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _table(raw, key, problems):
    value = raw.get(key)
    if not isinstance(value, dict):
        problems.append(f"[{key}] table is missing")
        return {}
    return value


def _str(table, key, pattern, problems, where):
    value = table.get(key)
    if not isinstance(value, str) or not pattern.match(value) or ".." in value:
        problems.append(f"{where}.{key} is missing or has unsafe characters")
        return ""
    return value


def _list(table, key, pattern, problems, where, allow_empty=False):
    value = table.get(key)
    ok = isinstance(value, list) and all(isinstance(v, str) and pattern.match(v) for v in value)
    if not ok or (not value and not allow_empty):
        problems.append(f"{where}.{key} must be a {'' if allow_empty else 'non-empty '}list of safe strings")
        return []
    return value


def validate(raw):
    problems = []
    project = _table(raw, "project", problems)
    oracle = _table(raw, "oracle", problems)
    gates = _table(raw, "gates", problems)
    approvals = _table(raw, "approvals", problems)
    deps = _table(raw, "dependencies", problems)
    protected = raw.get("protected", {})
    if not isinstance(protected, dict):
        problems.append("[protected] must be a table")
        protected = {}
    extra = []
    if "extra" in protected:
        extra = _list(protected, "extra", PATTERN, problems, "protected", allow_empty=True)
    cfg = {
        "package": _str(project, "package", IDENT, problems, "project"),
        "smoke_module": _str(project, "smoke_module", IDENT, problems, "project"),
        "oracle_csv": _str(oracle, "csv", RELPATH, problems, "oracle"),
        "oracle_prefix": _str(oracle, "test_prefix", PREFIX, problems, "oracle"),
        "size_exclude": _list(gates, "size_exclude", PATTERN, problems, "gates", allow_empty=True),
        "approvers": _list(approvals, "intent_approvers", USER, problems, "approvals"),
        "dep_files": _list(deps, "files", RELPATH, problems, "dependencies"),
        "dep_allowed": sorted({norm(n) for n in _list(deps, "allowed", PKG, problems, "dependencies")}),
    }
    cfg["protected"] = sorted(set(PROTECTED_FLOOR) | set(extra) | set(cfg["dep_files"]))
    cov, lines = gates.get("min_coverage"), gates.get("max_changed_lines")
    if not isinstance(cov, int) or isinstance(cov, bool) or not FLOOR_COVERAGE <= cov <= 100:
        problems.append(f"gates.min_coverage must be an integer from {FLOOR_COVERAGE} to 100")
    if not isinstance(lines, int) or isinstance(lines, bool) or not 1 <= lines <= CEILING_LINES:
        problems.append(f"gates.max_changed_lines must be an integer from 1 to {CEILING_LINES}")
    if problems:
        raise PolicyError("; ".join(problems))
    cfg["min_coverage"], cfg["max_lines"] = cov, lines
    return cfg


def load_text(text):
    try:
        return validate(tomllib.loads(text))
    except tomllib.TOMLDecodeError as error:
        raise PolicyError(f"policy file is not valid TOML: {error}") from error


def load_file(app_dir="."):
    path = Path(app_dir) / POLICY_PATH
    if not path.is_file():
        raise PolicyError(f"{POLICY_PATH} not found")
    return load_text(path.read_text())


def resolve(app_dir, event_name, base_sha):
    """Return (cfg, source). Pull requests use the base commit, so a PR cannot loosen its gates."""
    if event_name.startswith("pull_request") and base_sha:
        spec = f"{base_sha}:{POLICY_PATH}"
        exists = subprocess.run(
            ["git", "-C", str(app_dir), "cat-file", "-e", spec], capture_output=True, check=False
        )
        if exists.returncode == 0:
            shown = subprocess.run(
                ["git", "-C", str(app_dir), "show", spec],
                capture_output=True, text=True, check=True,
            )
            return load_text(shown.stdout), f"base commit {base_sha[:7]}"
        return load_file(app_dir), "this branch (no policy on the base yet: bootstrap)"
    return load_file(app_dir), "checked-out commit"


def outputs(cfg):
    return {
        "min_coverage": cfg["min_coverage"],
        "max_lines": cfg["max_lines"],
        "approvers": ",".join(cfg["approvers"]),
        "package": cfg["package"],
        "smoke_module": cfg["smoke_module"],
        "oracle_csv": cfg["oracle_csv"],
        "oracle_prefix": cfg["oracle_prefix"],
        "size_exclude": ",".join(cfg["size_exclude"]),
        "dep_files": ",".join(cfg["dep_files"]),
        "dep_allowed": ",".join(cfg["dep_allowed"]),
        "protected": ",".join(cfg["protected"]),
    }


def from_env_or_file(app_dir="."):
    """CI passes validated values in env; local runs and the self-test read the file."""
    if os.environ.get("POLICY_PACKAGE"):
        return {
            "package": os.environ["POLICY_PACKAGE"],
            "oracle_csv": os.environ["POLICY_ORACLE_CSV"],
            "oracle_prefix": os.environ["POLICY_ORACLE_PREFIX"],
            "min_coverage": int(os.environ["MIN_COVERAGE"]),
        }
    return load_file(app_dir)


def main(argv):
    if len(argv) < 2 or argv[1] not in ("check", "resolve"):
        print(__doc__)
        return 2
    app = argv[2] if len(argv) > 2 else "."
    try:
        if argv[1] == "check":
            load_file(app)
            print("policy ok")
            return 0
        cfg, source = resolve(app, os.environ.get("EVENT_NAME", ""), os.environ.get("BASE_SHA", ""))
    except PolicyError as error:
        print(f"POLICY FAIL: {error}", file=sys.stderr)
        return 1
    print(f"policy read from {source}", file=sys.stderr)
    for key, value in outputs(cfg).items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
