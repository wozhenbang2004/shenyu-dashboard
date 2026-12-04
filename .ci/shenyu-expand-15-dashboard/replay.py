import hashlib
import json
from pathlib import Path
import subprocess
import sys

source, output = (Path(value).resolve() for value in sys.argv[1:])
control = Path(__file__).resolve().parent
manifest = json.loads((control / "manifest.json").read_text())
output.mkdir(parents=True, exist_ok=True)
base = manifest["base"]

def run_test(command, cwd, log):
    with log.open("w") as out:
        proc = subprocess.run(command, cwd=cwd, check=False, stdout=out, stderr=subprocess.STDOUT)
    return proc.returncode

def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

assert git(source, "rev-parse", "HEAD") == base
summary = {}
for case, info in manifest["cases"].items():
    summary[case] = {}
    for variant, patch_name in (("baseline", "test-only.patch"), ("candidate", "candidate.patch")):
        print(f"Running {case} / {variant}", flush=True)
        dest = output / case / variant
        dest.mkdir(parents=True)
        patch = control / case / patch_name
        proof = info[variant]
        assert hashlib.sha256(patch.read_bytes()).hexdigest() == proof["sha256"]
        worktree = output.parent / f"dashboard-{case}-{variant}"
        git(source, "worktree", "add", "--detach", str(worktree), base)
        try:
            (worktree / "node_modules").symlink_to(source / "node_modules", target_is_directory=True)
            git(worktree, "apply", "--index", str(patch))
            git(worktree, "diff", "--cached", "--check")
            tree = git(worktree, "write-tree")
            assert tree == proof["tree"], (case, variant, tree)
            status = run_test(
                [
                    "npm", "run", "test:unit", "--", "--json",
                    "--outputFile", str(dest / "jest.json"), info["test"],
                ],
                worktree, dest / "jest.log",
            )
            assert git(worktree, "write-tree") == tree
            report = json.loads((dest / "jest.json").read_text())
            failed_tests = [
                test["fullName"]
                for result in report["testResults"]
                for test in result["assertionResults"]
                if test["status"] == "failed"
            ]
            expected = info["baseline_failures"] if variant == "baseline" else []
            assert not report["numRuntimeErrorTestSuites"], (case, variant, report)
            assert report["numTotalTests"] > 0
            assert sorted(failed_tests) == sorted(expected), (case, variant, failed_tests)
            assert (status == 0) == (not expected), (case, variant, status)
            summary[case][variant] = dict(
                tree=tree, sha256=proof["sha256"],
                passed=report["numPassedTests"], failed=failed_tests,
            )
        finally:
            git(source, "worktree", "remove", "--force", str(worktree))

print(json.dumps(summary))
(output / "independent.json").write_text(json.dumps(summary, indent=2) + "\n")
for case in manifest["cases"]:
    git(source, "apply", "--index", str(control / case / "candidate.patch"))
(output / "combined-tree.txt").write_text(git(source, "write-tree") + "\n")
