"""Every acceptance criterion of the linked intent issue has a named test.

Criterion k (k-th line) of issue N needs a test function named test_acN_k_*.
A listed approver must have commented `ac-approved: <hash>`, unedited, so that
later changes to the criteria fail this check.
"""

import ast
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

EXEMPT_AUTHORS = {"dependabot[bot]"}


def linked_issue(pr_body):
    found = set(re.findall(r"(?im)^\s*closes\s+#(\d+)\b", pr_body or ""))
    return int(found.pop()) if len(found) == 1 else None


def criteria(issue_body):
    text = (issue_body or "").replace("\r\n", "\n")
    match = re.search(r"(?ms)^### Acceptance criteria\n(.*?)(?=^### |\Z)", text)
    lines = match.group(1).split("\n") if match else []
    return [line.strip() for line in lines if line.strip()]


def digest(items):
    return hashlib.sha256("\n".join(items).encode()).hexdigest()[:12]


def approved(comments, approvers, expected):
    return any(
        c["user"]["login"] in approvers
        and c["created_at"] == c["updated_at"]
        and f"ac-approved: {expected}" in (c["body"] or "")
        for c in comments
    )


def test_names(tests_dir):
    names = []
    for path in Path(tests_dir).rglob("test_*.py"):
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.FunctionDef):
                marks = " ".join(ast.dump(d) for d in node.decorator_list)
                if "'skip'" not in marks and "'skipif'" not in marks and "'xfail'" not in marks:
                    names.append(node.name)
    return names


def missing(issue, count, names):
    return [k for k in range(1, count + 1)
            if not any(n.startswith(f"test_ac{issue}_{k}_") for n in names)]


def api(path):
    request = urllib.request.Request(
        f"https://api.github.com/repos/{os.environ['REPO']}/{path}",
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                 "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def docs_only(paths):
    """True when a pull request changes nothing but Markdown files directly under docs/."""
    return bool(paths) and all(re.fullmatch(r"docs/[A-Za-z0-9_-]+\.md", p) for p in paths)


def pr_files(number):
    paths, page = [], 1
    while batch := api(f"pulls/{number}/files?per_page=100&page={page}"):
        for item in batch:
            paths.append(item["filename"])
            if item.get("previous_filename"):
                paths.append(item["previous_filename"])
        page += 1
    return paths


def fail(message):
    print(f"TRACEABILITY FAIL: {message}")
    return 1


def main():
    pr = api(f"pulls/{os.environ['PR_NUMBER']}")
    if pr["user"]["login"] in EXEMPT_AUTHORS:
        print("exempt author")
        return 0
    issue = linked_issue(pr["body"])
    if issue is None:
        return fail("PR body needs exactly one 'Closes #N' line")
    items = criteria(api(f"issues/{issue}")["body"])
    if not items:
        return fail(f"issue #{issue} has no acceptance criteria")
    comments, page = [], 1
    while batch := api(f"issues/{issue}/comments?per_page=100&page={page}"):
        comments += batch
        page += 1
    approvers = set(os.environ["APPROVERS"].replace(",", " ").split())
    if not approved(comments, approvers, digest(items)):
        return fail(f"an approver must comment on #{issue}: ac-approved: {digest(items)}")
    if docs_only(pr_files(os.environ["PR_NUMBER"])):
        print("documents only: issue approved, no tests needed")
        return 0
    gaps = missing(issue, len(items), test_names(sys.argv[1]))
    if gaps:
        return fail("no test for " + ", ".join(f"test_ac{issue}_{k}_*" for k in gaps))
    print(f"{len(items)} criteria traced to tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
