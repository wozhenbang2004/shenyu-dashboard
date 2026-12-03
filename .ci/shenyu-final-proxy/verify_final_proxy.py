from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree
import json
import sys


variant, exit_code, report, source = sys.argv[1:]
manifest = json.loads(Path(__file__).with_name("02-sources.json").read_text())
test_digest = sha256((Path(source) / manifest["test"]).read_bytes()).hexdigest()
assert test_digest == manifest["test_sha256"]
suite = ElementTree.parse(report).getroot()
assert suite.get("name", "").endswith(".ShenyuClientHttpStatusTest")
observations = {}
for case in suite.findall("testcase"):
    name = case.get("name").split("(")[0]
    outcome = next((node.tag for node in case if node.tag in ("failure", "error", "skipped")), "passed")
    observations.setdefault(name, []).append(outcome)

assert all(len(outcomes) == 2 for outcomes in observations.values())
target = {
    "resolvesInheritedReturnTypesAgainstTheClientInterface",
    "resolvesInheritedTextAndRawResponseTypes",
    "keepsMethodTypeVariablesIndependentOfInterfaceBindings",
}
assert target <= observations.keys()
for name, outcomes in observations.items():
    if variant == "baseline" and name in target:
        assert all(outcome in ("failure", "error") for outcome in outcomes), (name, outcomes)
    else:
        assert outcomes == ["passed", "passed"], (name, outcomes)
counts = {key: int(suite.get(key, "0")) for key in ("tests", "failures", "errors", "skipped")}
expected = 6 if variant == "baseline" else 0
assert counts["tests"] == 34 and counts["failures"] + counts["errors"] == expected and counts["skipped"] == 0
assert int(exit_code) == (1 if variant == "baseline" else 0)
print(json.dumps({"test_sha256": test_digest, "totals": counts, "cases": observations}, indent=2))
