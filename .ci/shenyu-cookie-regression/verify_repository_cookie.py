import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET


variant, code, report_dir = sys.argv[1:]
suites = {}
for p in Path(report_dir).glob("TEST-*.xml"):
    root = ET.parse(p).getroot()
    name = root.get("name").rsplit(".", 1)[-1]
    suites[name] = {key: int(root.get(key, "0")) for key in ("tests", "errors", "failures", "skipped")}
    if name == "ShenyuClientMethodHandlerTest":
        added = [c for c in root.findall("testcase") if c.get("name").startswith("combinesCookieFieldsAfterBinding")]
        assert len(added) == 3
        assert all((case.find("failure") is not None) == (variant == "baseline") for case in added)
assert set(suites) == {"ShenyuClientMethodHandlerTest", "CookieValueParameterProcessorTest", "CookiePreferencesScenarioTest"}
assert suites["ShenyuClientMethodHandlerTest"]["tests"] == 10
assert suites["CookieValueParameterProcessorTest"]["tests"] == 6
assert suites["CookiePreferencesScenarioTest"]["tests"] == 2
totals = {key: sum(case[key] for case in suites.values()) for key in ("tests", "errors", "failures", "skipped")}
assert totals == {"tests": 18, "errors": 0, "failures": 3 if variant == "baseline" else 0, "skipped": 1}
assert int(code) == (1 if variant == "baseline" else 0)
print(json.dumps({"variant": variant, "suites": suites, "totals": totals}, indent=2))
