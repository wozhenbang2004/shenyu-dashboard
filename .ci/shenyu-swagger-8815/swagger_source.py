import hashlib
import json
from pathlib import Path
import subprocess
import sys


action, variant, repo = sys.argv[1:]
control = Path(__file__).resolve().parent
data = json.loads((control / "8815-identities.json").read_text())
patch = control / "8815.diff"


def git(*args):
    return subprocess.check_output(("git", "-C", repo, *args), text=True).strip()


assert git("rev-parse", "HEAD") == data["base"]
assert hashlib.sha256(patch.read_bytes()).hexdigest() == data["patch_sha256"]
if variant == "candidate" and action == "prepare":
    git("apply", "--index", "--check", str(patch))
    git("apply", "--index", str(patch))
tree = git("write-tree")
assert tree == data[f"{variant}_tree"]
git("diff", "--exit-code")
print(json.dumps({"variant": variant, "master": data["base"], "tree": tree,
                  "pr_head": data["head_pr"] if variant == "candidate" else None, "phase": action}))
