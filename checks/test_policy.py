import subprocess

import deps_policy as d
import policy as p
import pytest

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
allowed = ["Foo_Bar", "baz"]
"""


def test_good_policy_loads_and_normalises():
    cfg = p.load_text(GOOD)
    assert cfg["min_coverage"] == 85 and cfg["dep_allowed"] == ["baz", "foo-bar"]


@pytest.mark.parametrize(
    "old,new",
    [
        ("min_coverage = 85", "min_coverage = 10"),
        ("max_changed_lines = 300", "max_changed_lines = 9000"),
        ('package = "pkg"', 'package = "pkg; rm -rf /"'),
        ('csv = "tests/oracles/c.csv"', 'csv = "../../etc/passwd"'),
        ('intent_approvers = ["alice"]', "intent_approvers = []"),
        ("min_coverage = 85", "min_coverage = true"),
    ],
)
def test_bad_policy_is_rejected(old, new):
    with pytest.raises(p.PolicyError):
        p.load_text(GOOD.replace(old, new))


def test_invalid_toml_is_rejected():
    with pytest.raises(p.PolicyError):
        p.load_text("not [valid")


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_pull_request_uses_base_policy(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "policy").mkdir()
    target = tmp_path / p.POLICY_PATH
    target.write_text(GOOD)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    base = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    target.write_text(GOOD.replace("min_coverage = 85", "min_coverage = 80"))  # PR loosens its gate
    cfg, source = p.resolve(tmp_path, "pull_request", base)
    assert cfg["min_coverage"] == 85 and "base" in source
    cfg, _ = p.resolve(tmp_path, "push", "")
    assert cfg["min_coverage"] == 80


def test_bootstrap_when_base_has_no_policy(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "x").write_text("x")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    base = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    (tmp_path / "policy").mkdir()
    (tmp_path / p.POLICY_PATH).write_text(GOOD)
    _, source = p.resolve(tmp_path, "pull_request", base)
    assert "bootstrap" in source


def test_lock_parsing():
    names, bad = d.lock_names("foo==1.0 \\\n    --hash=sha256:abc\nBar_Baz==2.0 ; python_version>'3'\n# c\n")
    assert names == ["foo", "Bar_Baz"] and bad == []
    for line in ["foo", "foo>=1", "foo @ https://x/y.whl", "git+https://x/y", "-r other.txt", "-e ."]:
        assert d.lock_names(line)[1], line


def test_allowlist_check(tmp_path):
    (tmp_path / "req.lock").write_text("foo-bar==1\nevil==9\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nname="a"\ndependencies=["Sneaky>=1"]\n')
    problems = d.check(["foo_bar"], ["req.lock"], tmp_path)
    assert "package not on the allowlist: evil" in problems
    assert "package not on the allowlist: sneaky" in problems
    assert d.check(["foo-bar", "evil", "sneaky"], ["req.lock"], tmp_path) == []
    assert d.check(["foo-bar"], ["gone.lock"], tmp_path)  # a deleted lock file cannot pass
