import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main():
    action, group, variant, repo = sys.argv[1:]
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / f"{group}-sources.json").read_text())
    selected = manifest["variants"][variant]

    def git(*args):
        return subprocess.check_output(("git", "-C", repo, *args), text=True).strip()

    assert git("rev-parse", "HEAD") == manifest["base"]
    if selected["patch"] is not None:
        patch = root / selected["patch"]
        assert hashlib.sha256(patch.read_bytes()).hexdigest() == selected["sha256"]
        if action == "prepare":
            git("apply", "--index", "--check", str(patch))
            git("apply", "--index", str(patch))
    tree = git("write-tree")
    assert tree == selected["tree"]
    git("diff", "--exit-code")
    print(json.dumps({"base": manifest["base"], "phase": action, "variant": variant, **selected}))


if __name__ == "__main__":
    main()
