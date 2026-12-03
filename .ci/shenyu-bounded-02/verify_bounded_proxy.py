import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET


variant, exit_code, report_dir = sys.argv[1:]
root = Path(report_dir)
suites = {}
for path in root.glob("TEST-*.xml"):
    report = ET.parse(path).getroot()
    name = report.get("name").rsplit(".", 1)[-1]
    suites[name] = (report, {key: int(report.get(key, "0")) for key in ("tests", "errors", "failures", "skipped")})

status_test, _ = suites["ShenyuClientHttpStatusTest"]
expectations = {
    "preservesErasureForBoundedMethodReturn": False,
    "preservesErasureForBoundedMethodArray": False,
    "stillDecodesBoundedElementsInParameterizedResponse": False,
    "preservesErasureForDeclaredListArray": variant == "prior",
    "preservesErasureForRawInheritedReturn": variant == "prior",
}
for method, fails in expectations.items():
    observations = [case for case in status_test.findall("testcase") if case.get("name").split("(")[0] == method]
    assert len(observations) == 2, (method, observations)
    for case in observations:
        assert case.find("skipped") is None and case.find("error") is None
        issue = case.find("failure")
        assert (issue is not None) == fails
        if fails:
            details = issue.get("message", "") + "".join(issue.itertext())
            assert "LinkedHashMap" in details and "Item" in details

if variant in ("candidate", "combined"):
    for method in ("resolvesInheritedReturnTypesAgainstTheClientInterface", "resolvesInheritedTextAndRawResponseTypes",
                   "keepsMethodTypeVariablesIndependentOfInterfaceBindings"):
        cases = [case for case in status_test.findall("testcase") if case.get("name").split("(")[0] == method]
        assert len(cases) == 2 and all(case.find("skipped") is None for case in cases), method

if variant == "combined":
    handler, _ = suites["ShenyuClientMethodHandlerTest"]
    cases = [case for case in handler.findall("testcase") if case.get("name").split("(")[0] == "combinesCookieFieldsAfterBinding"]
    assert len(cases) == 3
    assert suites["CookiePreferencesScenarioTest"][1]["tests"] == 2

totals = {key: sum(counts[key] for _, counts in suites.values()) for key in ("tests", "errors", "failures", "skipped")}
assert totals["errors"] == 0 and totals["failures"] == (4 if variant == "prior" else 0)
assert int(exit_code) == (1 if variant == "prior" else 0)
print(json.dumps({"variant": variant, "tests": {name: s[1] for name, s in suites.items()}, "totals": totals,
                  "proxy_cases_per_test": 2}, indent=2))
