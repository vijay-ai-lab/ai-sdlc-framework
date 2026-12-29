import requirements_trace as r
import traceability as t

DOC = "# R\n<!--\n- REQ-999: example\n-->\n- REQ-001: first\n* REQ-002: second\n"
ISSUE = "### Requirements covered\n\nREQ-001, REQ-002\n\n### Problem or goal\nREQ-777"


def test_parse_ignores_comments():
    assert r.parse(DOC) == {"REQ-001": "first", "REQ-002": "second"}


def test_only_the_requirements_section_counts():
    assert r.cited(ISSUE) == {"REQ-001", "REQ-002"}
    assert r.cited("### Problem or goal\nREQ-001") == set()


def test_missing_and_unknown_ids_fail():
    reqs = r.parse(DOC)
    assert r.problems(reqs, ISSUE) == []
    assert r.problems(reqs, "no section")
    assert "REQ-005" in r.problems(reqs, "### Requirements covered\nREQ-005\n")[0]


def test_coverage_shows_gaps():
    assert r.coverage(r.parse(DOC), [(4, "### Requirements covered\nREQ-001\n")]) == {
        "REQ-001": [4],
        "REQ-002": [],
    }


def test_docs_only_is_narrow():
    assert t.docs_only(["docs/requirements.md", "docs/design.md"])
    assert not t.docs_only([])
    assert not t.docs_only(["docs/design.md", "src/a.py"])
    assert not t.docs_only(["docs/sub/x.md"])
    assert not t.docs_only(["docs/run.py"])
