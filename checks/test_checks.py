import pr_size
import traceability as t

BODY = "### Problem or goal\nx\n\n### Acceptance criteria\n\n- a\n- b\n\n### Data touched\nNone"
OK = {"user": {"login": "me"}, "created_at": "1", "updated_at": "1"}


def test_criteria_and_link():
    assert t.criteria(BODY) == ["- a", "- b"]
    assert t.linked_issue("## Linked intent\nCloses #12\n") == 12
    assert t.linked_issue("Closes #") is None


def test_approval_rejects_changes_edits_and_other_authors():
    good = {**OK, "body": f"ac-approved: {t.digest(['- a', '- b'])}"}
    assert t.approved([good], {"me"}, t.digest(["- a", "- b"]))
    assert not t.approved([good], {"me"}, t.digest(["- a"]))
    assert not t.approved([good], {"someone"}, t.digest(["- a", "- b"]))
    assert not t.approved([{**good, "updated_at": "2"}], {"me"}, t.digest(["- a", "- b"]))


def test_skipped_tests_do_not_count(tmp_path):
    (tmp_path / "test_x.py").write_text(
        "import pytest\ndef test_ac12_1_a(): pass\n@pytest.mark.skip\ndef test_ac12_2_b(): pass\n"
    )
    assert t.missing(12, 2, t.test_names(tmp_path)) == [2]


def test_size_excludes_lock_and_oracles():
    stat = "10\t5\tsrc/a.py\n900\t0\trequirements-dev.lock\n9\t9\ttests/oracles/c.csv"
    assert pr_size.changed_lines(stat) == 15


def test_size_exclusions_come_from_policy():
    stat = "10\t5\tsrc/a.py\n900\t0\tdocs/big.md"
    assert pr_size.changed_lines(stat, ["docs/*"]) == 15
