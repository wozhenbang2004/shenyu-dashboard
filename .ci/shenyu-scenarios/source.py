import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


CONTROL = Path(__file__).resolve().parent
RESULTS = Path("results").resolve()
JAVA_BASE = "29bc013f3a827e3b34ff66b1e4dce30f2ec71572"
DASHBOARD_BASE = "ec6d9d644547c4453afc33a29f6f99d5d4fb88c7"
TREE = {
    "11": "59d4c86e16b6b46baf5da928b1efb7f5caffca3c",
    "12": "fe91800c7c3ca8918d58ffcd4e33eb43a9bb14a2",
}
PATCH_SHA = {
    "11": "2989248ddd5e3f5985839b1aa6b064818aa23a786414a5e1f83f367a26766f6f",
    "12": "9991d28640378c3b5f9614d4490f1a15a29c2fd05af13aca4f9ba880c19a3730",
}
SDK_MODULE = Path("shenyu-sdk/shenyu-sdk-spring")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source(repo, number, variant):
    base = JAVA_BASE if number == "11" else DASHBOARD_BASE
    assert git(repo, "rev-parse", "HEAD") == base
    expected = git(repo, "rev-parse", "HEAD^{tree}")
    patch_sha = None
    if variant == "candidate":
        patch = CONTROL / (number + ".patch")
        patch_sha = sha(patch)
        assert patch_sha == PATCH_SHA[number]
        git(repo, "apply", "--index", "--check", str(patch))
        git(repo, "apply", "--index", str(patch))
        expected = TREE[number]
    assert git(repo, "write-tree") == expected
    git(repo, "diff", "--exit-code")
    identity = {"base": base, "tree": expected, "patch_sha256": patch_sha, "variant": variant}
    (RESULTS / f"source-{number}-{variant}.json").write_text(json.dumps(identity) + "\n")
    return identity


def sdk_fixture(repo):
    dependencies = {
        "org.springframework": "spring-webmvc",
        "org.apache.tomcat.embed": "tomcat-embed-core",
    }
    pom = Path(repo) / SDK_MODULE / "pom.xml"
    text = pom.read_text()
    assert text.count("</dependencies>") == 1
    overlay = ""
    for group, artifact in dependencies.items():
        overlay += f"""        <dependency>
            <groupId>{group}</groupId>
            <artifactId>{artifact}</artifactId>
            <scope>test</scope>
        </dependency>
"""
    pom.write_text(text.replace("    </dependencies>", overlay + "    </dependencies>"))
    test = CONTROL / "RealSpringMvcParamTest.java"
    target = Path(repo) / SDK_MODULE / "src/test/java/org/apache/shenyu/sdk/spring/query" / test.name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(test, target)
    (RESULTS / "mvc-fixture.json").write_text(json.dumps({
        "pom_overlay": list(dependencies.values()),
        "fixture_sha256": sha(test),
    }) + "\n")


def verify(repo, number, variant):
    path = RESULTS / f"source-{number}-{variant}.json"
    snapshot = json.loads(path.read_text())
    assert git(repo, "write-tree") == snapshot["tree"]
    changes = git(repo, "diff", "--name-only").splitlines()
    assert changes == ([str(SDK_MODULE / "pom.xml")] if number == "11" else [])
    if number == "11":
        for transport in ("apache", "okhttp"):
            case = json.loads((Path(repo) / SDK_MODULE / "target" / f"use-case-{transport}.json").read_text())
            expected = (200, 25) if variant == "candidate" else (400, None)
            assert (case["optionalStatus"], case["optionalLimit"]) == expected
            assert (case["defaultStatus"], case["defaultLimit"]) == expected
            assert (case["explicitStatus"], case["explicitLimit"]) == (200, 10)
            (RESULTS / f"{transport}.json").write_text(json.dumps(case) + "\n")
    (RESULTS / f"verified-{number}-{variant}.json").write_text(json.dumps(snapshot) + "\n")


if __name__ == "__main__":
    action, repo, number, variant = sys.argv[1:]
    RESULTS.mkdir(exist_ok=True)
    if action == "prepare":
        source(repo, number, variant)
        if number == "11":
            sdk_fixture(repo)
    else:
        verify(repo, number, variant)
