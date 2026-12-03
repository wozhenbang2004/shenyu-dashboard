import hashlib
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def check_tree(mode, repo, base, patch):
    repo = Path(repo).resolve()
    patch_path = Path(__file__).parent / f"{patch}.patch"
    if mode == "prepare":
        assert git(repo, "rev-parse", "HEAD") == base
        git(repo, "apply", "--index", "--check", str(patch_path.resolve()))
        git(repo, "apply", "--index", str(patch_path.resolve()))
        git(repo, "diff", "--cached", "--check")
    git(repo, "diff", "--exit-code")
    tree = git(repo, "write-tree")
    identity = {
        "base": base,
        "tree": tree,
        "patch_sha256": hashlib.sha256(patch_path.read_bytes()).hexdigest(),
    }
    if mode == "verify":
        assert identity == json.loads(Path("results/source.json").read_text())
    return identity


def check_java(variant, report_dir, status):
    reports = [ET.parse(path).getroot() for path in Path(report_dir).glob("TEST-*.xml")]
    report = next(item for item in reports if item.attrib["name"].endswith("ShenyuClientOptionalRequestParamTest"))
    cases = list(report.iter("testcase"))
    assert len(cases) == 2
    expected = 0 if variant == "candidate" else 2
    failures = [item.find("failure") for item in cases if item.find("failure") is not None]
    assert len(failures) == expected
    assert not any(item.find("error") is not None or item.find("skipped") is not None for item in cases)
    for item in failures:
        assert "/items?q=null&sort=name" in item.attrib["message"]
        assert "/items?limit=null" in item.attrib["message"]
    assert (int(status) == 0) == (variant == "candidate")
    return dict(
        regression_cases=len(cases), regression_failures=len(failures),
        suites=len(reports), executed=sum(int(item.attrib["tests"]) for item in reports),
        skipped=sum(int(item.attrib["skipped"]) for item in reports),
    )


def check_dashboard(variant, report_file, status):
    result = json.loads(Path(report_file).read_text())
    assert len(result["testResults"]) == 1
    case = next(item for item in result["testResults"][0]["assertionResults"]
                if item["title"] == "clears the previous selection when submitting a registry search")
    expected = 0 if variant == "candidate" else 1
    assert result["numFailedTests"] == expected and result["numPassedTests"] >= 9
    assert result["numPendingTests"] == 0 and result["numTotalTests"] == result["numPassedTests"] + expected
    assert case["status"] == ("passed" if variant == "candidate" else "failed")
    if variant == "baseline":
        assert all(token in case["failureMessages"][0] for token in ("registry/delete", "row-a", "beta"))
    assert (int(status) == 0) == (variant == "candidate")
    return dict(executed=result["numTotalTests"], failed=expected)


mode, *args = sys.argv[1:]
if mode in ("prepare", "verify"):
    print(json.dumps(check_tree(mode, *args)))
else:
    print(json.dumps({"java": check_java, "dashboard": check_dashboard}[mode](*args)))
