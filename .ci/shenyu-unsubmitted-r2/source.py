import hashlib
import json
from pathlib import Path
import subprocess
import sys


def git(repo, *args):
    return subprocess.check_output(("git", "-C", repo, *args), text=True).strip()


action, repo, candidate_id, variant = sys.argv[1:]
control = Path(__file__).resolve().parent
data = json.loads((control / "identities.json").read_text())[candidate_id]
patch = control / (f"{candidate_id}-prior.patch" if variant == "prior" else f"{candidate_id}.patch")
digest = data["prior_patch_sha256"] if variant == "prior" else data["patch_sha256"]
assert git(repo, "rev-parse", "HEAD") == data["base"]
assert hashlib.sha256(patch.read_bytes()).hexdigest() == digest
lifecycle = action.endswith("-lifecycle")
patches = [] if variant == "baseline" else [patch]
if lifecycle:
    endpoints = control / "06-endpoints.diff"
    assert hashlib.sha256(endpoints.read_bytes()).hexdigest() == data["endpoint_patch_sha256"]
    patches.append(endpoints)
if action.startswith("prepare"):
    for item in patches:
        git(repo, "apply", "--index", "--check", str(item))
        git(repo, "apply", "--index", str(item))
tree = data[f"{variant}_lifecycle_tree" if lifecycle else f"{variant}_tree"]
assert git(repo, "write-tree") == tree
git(repo, "diff", "--exit-code")
print(json.dumps({
    "candidate": candidate_id, "variant": variant, "base": data["base"],
    "tree": tree, "patch_sha256": None if variant == "baseline" else digest,
    "endpoint_patch_sha256": data.get("endpoint_patch_sha256") if lifecycle else None, "phase": action,
}))
