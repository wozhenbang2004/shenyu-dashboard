import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


folder = Path(sys.argv[1])
results = {}
for report in folder.glob("TEST-*.xml"):
    suite = ET.parse(report).getroot()
    counts = {key: int(suite.get(key, "0")) for key in ("tests", "errors", "failures", "skipped")}
    assert counts["errors"] == counts["failures"] == 0, report.name
    label = suite.get("name").rsplit(".", 1)[-1]
    results[label] = counts
assert results["ShenyuClientHttpStatusTest"]["tests"] == 24
assert results["ShenyuClientHttpStatusTest"]["skipped"] == 0
assert results["ShenyuClientMethodHandlerTest"]["tests"] == 11
assert results["ShenyuClientMethodHandlerTest"]["skipped"] == 1
assert results["CookiePreferencesScenarioTest"]["tests"] == 2
assert results["CookiePreferencesScenarioTest"]["skipped"] == 0
assert results["CookieValueParameterProcessorTest"]["tests"] == 6
assert results["RequestHeaderParameterProcessorTest"]["tests"] == 6
totals = {field: sum(row[field] for row in results.values()) for field in ("tests", "errors", "failures", "skipped")}
print(json.dumps({"suites": results, "totals": totals}, indent=2))
