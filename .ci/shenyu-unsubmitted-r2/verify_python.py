import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


def verify(path, variant, status):
    suite = ET.parse(path).getroot()
    cases = list(suite.iter("testcase"))
    failures = [case.attrib["name"] for case in cases if case.find("failure") is not None]
    assert not any(case.find("error") is not None or case.find("skipped") is not None for case in cases)
    names = [case.attrib["name"] for case in cases]
    assert "test_register_service_in_each_namespace[blue]" in names
    assert "test_register_service_in_each_namespace[blue;green]" in names
    if variant == "baseline":
        assert status == 1 and failures == ["test_register_service_in_each_namespace[blue;green]"]
        assert "register-uri', 'blue'" in suite.find(".//failure").text
    else:
        assert status == 0 and failures == [] and len(cases) == 3
    return {"variant": variant, "status": status, "cases": names, "failures": failures}


path, variant, status, output = sys.argv[1:]
result = verify(path, variant, int(status))
Path(output).write_text(json.dumps(result, indent=2) + "\n")
