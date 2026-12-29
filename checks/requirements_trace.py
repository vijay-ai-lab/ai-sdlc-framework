"""Requirements traceability.

Blocking: once docs/requirements.md on the BASE branch lists requirements, the intent issue behind a
pull request must name at least one of them, and only IDs that exist.
Warning only: requirements that no intent issue covers yet.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import traceability  # noqa: E402

REQUIREMENTS = "docs/requirements.md"
LINE = re.compile(r"(?m)^\s*[-*]\s+(REQ-\d{3,})\s*:\s*(\S.*)$")


def parse(text):
    visible = re.sub(r"(?s)<!--.*?-->", "", (text or "").replace("\r\n", "\n"))
    return {rid: words.strip() for rid, words in LINE.findall(visible)}


def cited(issue_body):
    text = (issue_body or "").replace("\r\n", "\n")
    match = re.search(r"(?ms)^### Requirements covered\n(.*?)(?=^### |\Z)", text)
    return set(re.findall(r"REQ-\d{3,}", match.group(1))) if match else set()


def coverage(reqs, issues):
    """issues: list of (number, body). Returns {requirement id: [issue numbers]}."""
    found = {rid: [] for rid in reqs}
    for number, body in issues:
        for rid in cited(body):
            if rid in found:
                found[rid].append(number)
    return found


def problems(reqs, issue_body):
    ids = cited(issue_body)
    if not ids:
        return ["the intent issue names no requirement under 'Requirements covered'"]
    return [f"{rid} is not in {REQUIREMENTS} on the base branch" for rid in sorted(ids - set(reqs))]


def base_requirements(app_dir, base_sha):
    shown = subprocess.run(
        ["git", "-C", app_dir, "show", f"{base_sha}:{REQUIREMENTS}"],
        capture_output=True, text=True, check=False,
    )
    return parse(shown.stdout) if shown.returncode == 0 else {}


def intent_issues():
    result, page = [], 1
    while batch := traceability.api(f"issues?labels=intent&state=all&per_page=100&page={page}"):
        result += [
            (i["number"], i.get("body"))
            for i in batch
            if "pull_request" not in i and i.get("state_reason") != "not_planned"
        ]
        page += 1
    return result


def main(argv):
    reqs = base_requirements(argv[1], os.environ["BASE_SHA"])
    if not reqs:
        print("no requirements on the base branch yet: skipped")
        return 0
    pr = traceability.api(f"pulls/{os.environ['PR_NUMBER']}")
    if pr["user"]["login"] in traceability.EXEMPT_AUTHORS:
        print("exempt author")
        return 0
    if traceability.docs_only(traceability.pr_files(os.environ["PR_NUMBER"])):
        print("documents only: skipped")
        return 0
    issue = traceability.linked_issue(pr["body"])
    if issue is None:
        print("REQUIREMENTS FAIL: PR body needs exactly one 'Closes #N' line")
        return 1
    bad = problems(reqs, traceability.api(f"issues/{issue}")["body"])
    for item in bad:
        print(f"REQUIREMENTS FAIL: {item}")
    for rid, numbers in coverage(reqs, intent_issues()).items():
        if not numbers:
            print(f"::warning::{rid} has no intent issue yet")
    if not bad:
        print(f"issue #{issue} traces to approved requirements")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
