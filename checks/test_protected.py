import subprocess

import policy as p
import protected_paths as pp

LIST = ["*.lock", ".github/*", "conftest.py", "policy/*", "tests/oracles/*"]


def test_who_counts_as_an_agent():
    assert pp.is_agent("vijay-ai-lab-agent[bot]", "Bot")
    assert pp.is_agent("someone[bot]", "")
    assert not pp.is_agent("dependabot[bot]", "Bot")
    assert not pp.is_agent("vingle-cmyk", "User")


def test_path_matching():
    assert pp.is_protected(".github/workflows/ci.yml", LIST)
    assert pp.is_protected("requirements-dev.lock", LIST)
    assert pp.is_protected("conftest.py", LIST)
    assert pp.is_protected("pkg/sub/conftest.py", LIST)
    assert pp.is_protected("tests/oracles/c.csv", LIST)
    assert not pp.is_protected("src/policy_reserve/reserve.py", LIST)
    assert not pp.is_protected("tests/test_new.py", LIST)


def test_agent_touching_protected_path_fails():
    ok, message = pp.evaluate("a[bot]", "Bot", ["src/x.py", ".github/workflows/ci.yml"], LIST)
    assert not ok and ".github/workflows/ci.yml" in message and "src/x.py" not in message


def test_agent_touching_only_normal_paths_passes():
    ok, _ = pp.evaluate("a[bot]", "Bot", ["src/x.py", "tests/test_new.py"], LIST)
    assert ok


def test_people_and_dependabot_are_not_blocked_here():
    assert pp.evaluate("vingle-cmyk", "User", [".github/x.yml"], LIST)[0]
    assert pp.evaluate("dependabot[bot]", "Bot", ["requirements-dev.lock"], LIST)[0]


GOOD = """
[project]
package = "pkg"
smoke_module = "pkg.smoke"
[oracle]
csv = "tests/oracles/c.csv"
test_prefix = "test_x["
[gates]
min_coverage = 85
max_changed_lines = 300
size_exclude = ["*.lock"]
[approvals]
intent_approvers = ["alice"]
[dependencies]
files = ["req.lock"]
allowed = ["baz"]
"""


def test_policy_without_protected_table_gets_the_floor():
    cfg = p.load_text(GOOD)
    assert ".github/*" in cfg["protected"] and "policy/*" in cfg["protected"]
    assert "req.lock" in cfg["protected"]


def test_policy_can_add_but_not_remove():
    cfg = p.load_text(GOOD + '[protected]\nextra = ["tools/*"]\n')
    assert "tools/*" in cfg["protected"] and ".github/*" in cfg["protected"]
    cfg = p.load_text(GOOD + "[protected]\nextra = []\n")
    assert ".github/*" in cfg["protected"]


def test_bad_protected_entries_are_rejected():
    for body in ('extra = ["bad path; rm"]', 'extra = "tools/*"', "extra = [1]"):
        try:
            p.load_text(GOOD + "[protected]\n" + body + "\n")
        except p.PolicyError:
            continue
        raise AssertionError(body)


def test_changed_paths_reads_the_pull_request_diff(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (tmp_path / "a.txt").write_text("a")
    git("add", "-A")
    git("commit", "-qm", "base")
    base = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
                          check=True, capture_output=True, text=True).stdout.strip()
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "x.yml").write_text("x")
    (tmp_path / "b.txt").write_text("b")
    git("add", "-A")
    git("commit", "-qm", "change")
    import os
    old = os.getcwd()
    os.chdir(tmp_path)
    try:
        assert sorted(pp.changed_paths(base)) == [".github/x.yml", "b.txt"]
    finally:
        os.chdir(old)
