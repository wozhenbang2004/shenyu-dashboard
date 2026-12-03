"""Rebuild the review variants and verify which tests actually ran."""

import json
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree


INPUTS = Path(__file__).resolve().parent
IDENTITIES = json.loads((INPUTS / "identities.json").read_text())
PATCHES = {
    "02": ["02.patch"],
    "02-upstream-control": ["02-upstream-http-tests.patch", "02-upstream-public-test.patch"],
    "02-r4-control": ["02-r4.patch", "02-public-constructor-test.patch"],
    "07": ["07.patch"],
    "07-upstream-control": ["07-upstream-tests.patch"],
    "06+07": ["06.patch", "07.patch"],
}
HTTP = "org.apache.shenyu.sdk.spring.status.ShenyuClientHttpStatusTest"
METHOD = "org.apache.shenyu.sdk.spring.proxy.ShenyuClientMethodHandlerTest"
LEGACY_TEST = "preservesErasedReturnTypeWithPublicConstructor"


def git(directory, *args):
    return subprocess.check_output(["git", "-C", str(directory), *args], text=True).strip()


def verify_tree(directory, case, prepare):
    identity = IDENTITIES[case]
    head = git(directory, "rev-parse", "HEAD")
    if prepare:
        assert head == identity["base"]
        for patch in PATCHES[case]:
            git(directory, "apply", "--index", "--check", str(INPUTS / patch))
            git(directory, "apply", "--index", str(INPUTS / patch))
    elif head != identity["base"]:
        assert git(directory, "rev-parse", "HEAD^") == identity["base"]
        assert git(directory, "rev-parse", "HEAD^{tree}") == identity["tree"]
    assert git(directory, "write-tree") == identity["tree"], (case, "staged source differs")
    git(directory, "diff", "--exit-code")
    print(json.dumps({"case": case, "base": identity["base"], "tree": identity["tree"], "checkout": head}))


def suite(path):
    element = ElementTree.parse(path).getroot()
    if element.tag == "testsuites":
        element, = element
    assert element.tag == "testsuite", path
    return element


def counts(result):
    return tuple(int(result.attrib.get(field, "0")) for field in ("tests", "failures", "errors", "skipped"))


def verify_java(case, directory, exit_code):
    reports = directory / "shenyu-sdk/shenyu-sdk-spring/target/surefire-reports"
    if case in ("02", "02-upstream-control"):
        response = suite(reports / f"TEST-{HTTP}.xml")
        expected = (24, 0, 0, 0) if case == "02" else (24, 6, 0, 0)
        assert counts(response) == expected, (HTTP, counts(response))
        print(json.dumps({"suite": HTTP, "tests_failures_errors_skips": counts(response)}))
    if case in ("02", "02-upstream-control", "02-r4-control"):
        methods = suite(reports / f"TEST-{METHOD}.xml")
        matching = [test for test in methods.findall("testcase") if test.get("name") == LEGACY_TEST]
        check, = matching
        failure = check.find("failure")
        if case == "02-r4-control":
            assert counts(methods) == (1, 1, 0, 0), counts(methods)
            assert failure is not None and "BoundedItem" in (failure.get("message", "") + (failure.text or ""))
        else:
            assert failure is None and check.find("skipped") is None and check.find("error") is None
            if case == "02-upstream-control":
                assert counts(methods) == (1, 0, 0, 0), counts(methods)
        print(json.dumps({"test": LEGACY_TEST, "suite_counts": counts(methods), "failed": failure is not None}))
    assert (exit_code == 0) == (case == "02"), (case, exit_code)


def verify_python(case, path, exit_code):
    tests = suite(path)
    expected = {
        "07": (10, 0, 0, 0),
        "06+07": (14, 0, 0, 0),
        "07-upstream-control": (10, 9, 0, 0),
    }[case]
    assert counts(tests) == expected, (case, counts(tests))
    assert exit_code == (1 if case == "07-upstream-control" else 0), (case, exit_code)
    print(json.dumps({"case": case, "tests_failures_errors_skips": counts(tests)}))


command, variant, path, *arguments = sys.argv[1:]
if command in ("prepare", "verify"):
    verify_tree(Path(path), variant, command == "prepare")
elif command == "java":
    verify_java(variant, Path(path), int(arguments[0]))
elif command == "python":
    verify_python(variant, Path(path), int(arguments[0]))
