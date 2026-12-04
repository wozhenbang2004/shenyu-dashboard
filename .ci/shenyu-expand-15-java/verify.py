import json
from pathlib import Path
import sys
from xml.etree import ElementTree

variant, status, result_dir = sys.argv[1:]
reports = [ElementTree.parse(path).getroot() for path in Path(result_dir).glob("TEST-*.xml")]
assert reports
total = {
    key: sum(int(report.attrib[key]) for report in reports)
    for key in ("tests", "errors", "failures", "skipped")
}
regression = next(
    case
    for report in reports
    for case in report.findall("testcase")
    if case.attrib["name"] == "testRestartPreservesSharedRegistry"
)
if variant == "baseline":
    assert status != "0"
    assert total == dict(tests=1, errors=0, failures=1, skipped=0), total
    failure = regression.find("failure")
    assert failure is not None
    failure_details = failure.attrib.get("message", "") + (failure.text or "")
    assert "expected: <7.0> but was: <null>" in failure_details, failure_details
else:
    assert status == "0"
    assert total["tests"] > 1
    assert not any(total[key] for key in ("errors", "failures", "skipped")), total
    assert regression.find("failure") is None
print(json.dumps(total))
