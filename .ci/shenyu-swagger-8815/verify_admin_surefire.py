import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET


reports = {}
for path in Path(sys.argv[1]).glob("TEST-*.xml"):
    suite = ET.parse(path).getroot()
    name = suite.get("name").rsplit(".", 1)[-1]
    assert name not in reports
    reports[name] = {field: int(suite.get(field, "0")) for field in ("tests", "failures", "errors", "skipped")}
assert set(reports) == {"SwaggerImportServiceImplTest", "SwaggerUpstreamProtocolTest", "WebsocketDataChangedListenerTest"}
assert reports["SwaggerUpstreamProtocolTest"]["tests"] + reports["WebsocketDataChangedListenerTest"]["tests"] == 43
assert all(r["tests"] > 0 and r["failures"] == r["errors"] == r["skipped"] == 0 for r in reports.values())
print(json.dumps(reports, indent=2))
