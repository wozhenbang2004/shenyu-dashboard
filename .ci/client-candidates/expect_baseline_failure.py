import json
from pathlib import Path
import subprocess
import sys

toolchain = sys.argv[1]
command = ["cargo", "+" + toolchain, "test", "-p", "shenyu-client-rust", "--features", "axum", "--locked", "--test", "token_failover", "--", "--nocapture"]
result = subprocess.run(command, cwd="baseline", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
Path("results").mkdir(exist_ok=True)
Path("results/baseline-token-failover.log").write_text(result.stdout)
print(result.stdout, flush=True)
required = [
    'register_falls_back_after_transport_error ... FAILED',
    'register_falls_back_after_invalid_json ... FAILED',
    'register_preserves_success_and_exhaustion_behavior ... ok',
    '1 passed; 2 failed; 0 ignored; 0 measured; 0 filtered out',
    'POST /shenyu-client/register-metadata HTTP/1.1',
    'GET /platform/login?userName=admin&password=test-password HTTP/1.1',
]
# --nocapture can insert assertion output between the test name and FAILED.
checks = {value: value in result.stdout for value in required[2:]}
for name in ['register_falls_back_after_transport_error', 'register_falls_back_after_invalid_json']:
    checks[name] = name in result.stdout.split('failures:')[-1]
report = {"command": command, "exit_code": result.returncode, "checks": checks,
          "expected": "Both fallback cases fail at the backup login request assertion; the control passes."}
Path("results/baseline-verdict.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2), flush=True)
if result.returncode != 101 or not all(checks.values()):
    raise SystemExit("Baseline did not fail in the expected behavior assertions")
