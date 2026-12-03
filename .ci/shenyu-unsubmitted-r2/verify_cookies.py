from collections import Counter
import json
from pathlib import Path
import sys


result_dir = Path(sys.argv[1])
variant = sys.argv[2]
fixture = result_dir / "flask.log"
requests = [json.loads(line) for line in fixture.read_text().splitlines() if line.startswith("{")]
scenarios = ("annotations", "static", "late", "single")
assert Counter(request["scenario"] for request in requests) == dict.fromkeys(scenarios, 2)
expected_pairs = {"locale=fr", "theme=dark"}
for request in requests:
    scenario = request["scenario"]
    assert request["protocol"] == "HTTP/1.1"
    assert request["trace_fields"] == (["first", "second"] if scenario in {"static", "late"} else [])
    fields = request["cookie_fields"]
    if scenario == "single":
        assert fields == ["locale=en"]
        assert (request["locale"], request["theme"]) == ("en", "<missing>")
    elif variant == "candidate" or (variant == "prior" and scenario == "annotations"):
        assert len(fields) == 1 and set(fields[0].split("; ")) == expected_pairs
        assert (request["locale"], request["theme"]) == ("fr", "dark")
    else:
        assert len(fields) == 2 and set(fields) == expected_pairs
        assert "<missing>" in (request["locale"], request["theme"])
        key, _ = fields[0].split("=", 1)
        assert key in {"locale", "theme"} and "," in request[key]

response_pairs = []
for transport in ("apache", "okhttp"):
    lines = (result_dir / f"cookies-{transport}.txt").read_text().splitlines()
    assert len(lines) == len(scenarios)
    response_pairs.extend(tuple(line.split("\t", 1)) for line in lines)
assert Counter(response_pairs) == Counter(
    (request["scenario"], f'{request["locale"]}/{request["theme"]}') for request in requests
)
(result_dir / "verified-cookies.json").write_text(json.dumps({"variant": variant, "requests": requests}, indent=2) + "\n")
