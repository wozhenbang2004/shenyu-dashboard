import hashlib
import json
from pathlib import Path
import subprocess
import sys


CONTROL = Path(__file__).resolve().parent
MANIFEST = json.loads((CONTROL / "manifest.json").read_text())
BASE = MANIFEST["base"]
DOCUMENT = "src/routes/Document"
MODAL = f"{DOCUMENT}/components/ImportSwaggerModal"
TREE = f"{DOCUMENT}/components/SearchApi"
MODAL_TEST = f"{MODAL}.test.js"
PAGE_TEST = f"{DOCUMENT}/ApiDoc.swaggerImport.test.js"
TESTS = (PAGE_TEST, MODAL_TEST, f"{TREE}.test.js")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def apply(repo, filename, digest):
    patch = CONTROL / filename
    assert hashlib.sha256(patch.read_bytes()).hexdigest() == digest, filename
    git(repo, "apply", "--index", str(patch))


def run_variant(source, output, name, spec):
    result_dir = output / name
    result_dir.mkdir()
    worktree = output.parent / f"swagger-check-{name}"
    git(source, "worktree", "add", "--detach", str(worktree), BASE)
    try:
        (worktree / "node_modules").symlink_to(source / "node_modules")
        for patch in spec["patches"]:
            apply(worktree, patch, MANIFEST["patches"][patch])
        if "edit" in spec:
            edit = spec["edit"]
            path = worktree / edit["file"]
            text = path.read_text()
            assert text.count(edit["from"]) == 1, (name, path)
            path.write_text(text.replace(edit["from"], edit["to"], 1))
            git(worktree, "add", "--", edit["file"])
        git(worktree, "diff", "--cached", "--check")
        tree = git(worktree, "write-tree")
        if "tree" in spec:
            assert tree == spec["tree"], (name, tree)
        tests = [MODAL_TEST] if name == "upstream-modal" else list(TESTS)
        report_path = result_dir / "jest.json"
        with (result_dir / "jest.log").open("w") as log:
            command = ["npm", "run", "test:unit", "--", "--json", "--outputFile", str(report_path), *tests]
            result = subprocess.run(command, cwd=worktree, stdout=log, stderr=subprocess.STDOUT)
        report = json.loads(report_path.read_text())
        failed = [
            test["fullName"]
            for suite in report["testResults"]
            for test in suite["assertionResults"]
            if test["status"] == "failed"
        ]
        assert not report["numRuntimeErrorTestSuites"], name
        assert report["numTotalTests"] == spec["tests"], (name, report["numTotalTests"])
        assert (result.returncode == 0) == (not failed), (name, result.returncode, failed)
        assert git(worktree, "write-tree") == tree and not git(worktree, "diff", "--name-only"), name
        return {"tree": tree, "passed": report["numPassedTests"], "failed": failed}
    finally:
        git(source, "worktree", "remove", "--force", str(worktree))


action, repo, directory = sys.argv[1:]
source, output = Path(repo).resolve(), Path(directory).resolve()
assert git(source, "rev-parse", "HEAD") == BASE
output.mkdir(exist_ok=True)
if action == "combined":
    for case in MANIFEST["combined"]:
        patch = f"{case}/candidate.patch"
        apply(source, patch, MANIFEST["patches"][patch])
    git(source, "diff", "--cached", "--check")
    tree = git(source, "write-tree")
    assert tree == MANIFEST["combined_tree"], tree
    (output / "combined-tree.txt").write_text(tree + "\n")
else:
    assert action == "independent", action
    summary = {}
    for name, spec in MANIFEST["comparisons"].items():
        print(f"Checking {name}", flush=True)
        summary[name] = run_variant(source, output, name, spec)
        (output / "independent.json").write_text(json.dumps(summary, indent=2) + "\n")
    differences = {
        name: result["failed"]
        for name, result in summary.items()
        if sorted(result["failed"]) != sorted(MANIFEST["comparisons"][name]["fails"])
    }
    assert not differences, differences
