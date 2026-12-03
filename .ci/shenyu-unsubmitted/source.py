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
patch = control / f"{candidate_id}.patch"
assert git(repo, "rev-parse", "HEAD") == data["base"]
assert hashlib.sha256(patch.read_bytes()).hexdigest() == data["patch_sha256"]
if action == "prepare" and variant == "candidate":
    git(repo, "apply", "--index", "--check", str(patch))
    git(repo, "apply", "--index", str(patch))
assert git(repo, "write-tree") == data[f"{variant}_tree"]
git(repo, "diff", "--exit-code")
print(json.dumps({
    "candidate": candidate_id, "variant": variant, "base": data["base"],
    "tree": data[f"{variant}_tree"], "patch_sha256": data["patch_sha256"] if variant == "candidate" else None,
    "phase": action,
}))
