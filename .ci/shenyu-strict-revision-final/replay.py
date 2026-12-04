import hashlib
import json
from pathlib import Path
import subprocess
import sys

action, repo, directory = sys.argv[1:]
source, output = Path(repo).resolve(), Path(directory).resolve()
control = Path(__file__).resolve().parent
manifest = json.loads((control / "manifest.json").read_text())
base = manifest["base"]


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def apply_patch(repo, case, variant):
    entry = manifest["cases"][case][variant]
    filename = "test-only.patch" if variant == "baseline" else f"{variant}.patch"
    patch = control / case / filename
    assert hashlib.sha256(patch.read_bytes()).hexdigest() == entry["sha256"]
    git(repo, "apply", "--index", str(patch))


def run_variant(case, info, variant):
    run_dir = output / case / variant
    run_dir.mkdir(parents=True)
    tree_dir = output.parent / f"strict-{case}-{variant}"
    git(source, "worktree", "add", "--detach", str(tree_dir), base)
    try:
        (tree_dir / "node_modules").symlink_to(source / "node_modules", target_is_directory=True)
        start = "candidate" if variant == "mutation" else variant
        apply_patch(tree_dir, case, start)
        assert git(tree_dir, "write-tree") == info[start]["tree"]
        if variant == "mutation":
            spec = info["mutation"]
            path = tree_dir / spec["target"]
            text = path.read_text()
            assert text.count(spec["old"]) == 1
            path.write_text(text.replace(spec["old"], spec["new"], 1))
            git(tree_dir, "add", "--", spec["target"])
        tree = git(tree_dir, "write-tree")
        with (run_dir / "jest.log").open("w") as log:
            result = subprocess.run(
                ["npm", "run", "test:unit", "--", "--json", "--outputFile", str(run_dir / "jest.json"), *info["tests"]],
                cwd=tree_dir, stdout=log, stderr=subprocess.STDOUT,
            )
        assert git(tree_dir, "write-tree") == tree
        assert not git(tree_dir, "diff", "--name-only")
        report = json.loads((run_dir / "jest.json").read_text())
        failed = [
            test["fullName"]
            for suite in report["testResults"]
            for test in suite["assertionResults"]
            if test["status"] == "failed"
        ]
        expected = {
            "baseline": info["baseline_failures"],
            "previous": info.get("previous_failures"),
            "candidate": [],
            "mutation": info["mutation"]["failures"],
        }[variant]
        assert not report["numRuntimeErrorTestSuites"], (case, variant, report)
        assert report["numTotalTests"] > 0
        assert sorted(failed) == sorted(expected), (case, variant, failed)
        assert (result.returncode == 0) == (not expected), (case, variant, result.returncode)
        return {"tree": tree, "passed": report["numPassedTests"], "failed": failed}
    finally:
        git(source, "worktree", "remove", "--force", str(tree_dir))


assert git(source, "rev-parse", "HEAD") == base
output.mkdir(exist_ok=True)
if action == "combined":
    for case in manifest["cases"]:
        apply_patch(source, case, "candidate")
    git(source, "diff", "--cached", "--check")
    tree = git(source, "write-tree")
    (output / "combined-tree.txt").write_text(tree + "\n")
    print(tree)
else:
    assert action == "independent"
    summary = {}
    for case, info in manifest["cases"].items():
        summary[case] = {}
        variants = ["baseline", "candidate", "mutation"]
        if "previous" in info:
            variants.append("previous")
        for variant in variants:
            print(f"Running {case} / {variant}", flush=True)
            summary[case][variant] = run_variant(case, info, variant)
        (output / "independent.json").write_text(json.dumps(summary, indent=2) + "\n")
