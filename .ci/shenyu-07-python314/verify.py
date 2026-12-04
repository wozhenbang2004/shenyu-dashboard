from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET


def git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def verify_source(source, phase):
    root = Path(__file__).parent
    manifest = json.loads((root / "fingerprints.json").read_text())
    expected = manifest["variants"][phase]
    patch = root / expected["patch"]
    if git(source, "rev-parse", "HEAD") != manifest["base"] or digest(patch) != expected["sha256"]:
        raise SystemExit("Pinned base or patch changed")
    if git(source, "write-tree") != expected["tree"] or git(source, "diff", "--name-only"):
        raise SystemExit("Applied tree changed")
    files = {relative: digest(source / relative) for relative in expected["files"]}
    if files != expected["files"]:
        raise SystemExit("Applied worktree does not match the file digests")
    return {"phase": phase, "base": manifest["base"], "tree": expected["tree"], "files": files}


def verify_test_result(report, phase, pytest_status):
    cases = ET.parse(report).findall(".//testcase")
    failures = [case for case in cases if case.find("failure") is not None]
    expected_count = 0 if phase == "candidate" else 9
    if (len(cases) != 10 or len(failures) != expected_count
            or any(case.find("error") is not None or case.find("skipped") is not None for case in cases)
            or pytest_status != int(expected_count > 0)):
        raise SystemExit("Unexpected number or status of tests")
    stage = Counter()
    for case in failures:
        if not case.get("name", "").startswith("test_decorated_flask_view["):
            raise SystemExit("Unexpected failed test " + case.get("name", ""))
        failure = case.find("failure")
        detail = failure.get("message", "") + "\n" + (failure.text or "")
        ast_str = ("module 'ast' has no attribute 'Str'" in detail
                   and "werkzeug/routing/rules.py" in detail)
        view_invoke = (
            "did not return a valid response" in detail
            or "unexpected keyword argument" in detail
            or "positional argument" in detail
        )
        if phase == "old-dependencies" and ast_str:
            stage["werkzeug_route_build_ast_str"] += 1
        elif phase == "upstream" and not ast_str and view_invoke:
            stage["original_decorator_call_or_return"] += 1
        else:
            raise SystemExit("Unexpected failure stage for " + case.get("name", ""))
    return {"tests": len(cases), "passed": len(cases) - len(failures),
            "failed": len(failures), "failure_stages": dict(stage)}


source, phase = Path(sys.argv[1]), sys.argv[2]
result = verify_source(source, phase)
if len(sys.argv) == 5:
    result["tests"] = verify_test_result(sys.argv[3], phase, int(sys.argv[4]))
print(json.dumps(result, indent=2, sort_keys=True))
