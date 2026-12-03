from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree
import json
import re
import sys


group, variant, exit_code, report, source = sys.argv[1:]
status = int(exit_code)
control = Path(__file__).resolve().parent
manifest = json.loads((control / group / (group + "-sources.json")).read_text())
path = Path(report)
test_digest = sha256((Path(source) / manifest["test"]).read_bytes()).hexdigest()
assert test_digest == manifest["test_sha256"]

if group == "10":
    log = path.read_text()
    cases = dict(re.findall(r"^test (register_\w+) \.\.\. (ok|FAILED)$", log, re.MULTILINE))
    targets = {
        "register_falls_back_after_transport_error",
        "register_falls_back_after_invalid_json",
        "register_preserves_success_and_exhaustion_behavior",
    }
    expected = "FAILED" if variant == "baseline" else "ok"
    assert cases == dict.fromkeys(targets, expected), cases
    assert status == (101 if variant == "baseline" else 0), status
    if variant == "baseline":
        section = log.split("---- register_preserves_success_and_exhaustion_behavior stdout ----", 1)[1]
        assert "POST /shenyu-client/register-metadata" in section and "GET /platform/login?" in section
    result = {"cases": cases, "passed": list(cases.values()).count("ok")}
elif group == "12":
    summary = json.loads(path.read_text())
    expected_failures = {
        "clears selection after filter changes applied by the Query button",
        "clears selection after filter changes applied by a page size change",
        "clears selection after filter changes applied by a successful search retry",
    }
    failed = {}
    for suite in summary["testResults"]:
        for case in suite["assertionResults"]:
            if case["status"] == "failed":
                failed[case["title"]] = " ".join(case["failureMessages"])
    expected = set() if variant == "candidate" else expected_failures
    assert set(failed) == expected, failed.keys()
    assert all("row-a" in message and "registry/delete" in message for message in failed.values())
    assert summary["numTotalTests"] == 14 and summary["numPendingTests"] == 0
    assert status == (0 if variant == "candidate" else 1), status
    result = {"failed_cases": sorted(failed), "passed": summary["numPassedTests"], "total": summary["numTotalTests"]}
else:
    suite = ElementTree.parse(path).getroot()
    cases = list(suite.iter("testcase"))
    expected_operations = {"register_metadata", "register_uri", "register_discovery_config", "offline_register"}
    failed = {}
    for case in cases:
        name = case.get("name")
        assert case.find("error") is None and case.find("skipped") is None, name
        failure = case.find("failure")
        if failure is not None:
            assert name.startswith("test_register_service_in_each_namespace") and "blue;green" in name
            description = failure.get("message", "") + "".join(failure.itertext())
            assert "green" in description and "Right contains one more item" in description, description
            operation = name.split("[", 1)[1].split("-", 1)[0]
            failed[operation] = name
    assert len(cases) == 13, len(cases)
    assert set(failed) == (expected_operations if variant == "baseline" else set()), failed
    assert status == (1 if variant == "baseline" else 0), status
    result = {"failed_operations": failed, "passed": len(cases) - len(failed), "total": len(cases)}

print(json.dumps({"variant": variant, "test_sha256": test_digest, **result}, indent=2))
