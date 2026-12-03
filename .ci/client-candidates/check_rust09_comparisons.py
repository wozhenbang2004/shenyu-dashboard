import os
from pathlib import Path
import subprocess
import sys

version = sys.argv[1]
bundle = Path(__file__).resolve().parent
results = Path('results')
results.mkdir(exist_ok=True)
cases = [
    ('base-final-tests', 'baseline', 'tests_axum::', 101, '2 passed; 2 failed', [
        'test tests_axum::root_mount_metadata_matches_served_paths ... ok',
        'test tests_axum::nested_metadata_matches_served_paths ... FAILED',
        'test tests_axum::nest_preserves_custom_rule_names ... FAILED']),
    ('superseded-final-tests', 'superseded', 'root_mount_metadata_matches_served_paths', 101,
     '0 passed; 1 failed', ['mount prefix: ""', 'left: [("", ""), ("/health", "/health")]']),
]
for name, source, selection, expected_code, expected_count, expected_lines in cases:
    env = os.environ.copy()
    env['CARGO_TARGET_DIR'] = str(Path('rust-target-' + source).resolve())
    command = [sys.executable, str(bundle / 'run_logged.py'), '--log', str(results / (name + '.log')),
               '--cwd', source, '--', 'cargo', '+' + version, 'test', '-p', 'shenyu-client-rust',
               '--features', 'axum', '--locked', '--lib', selection, '--',
               '--skip', 'test_login', '--skip', 'build_client', '--nocapture']
    result = subprocess.run(command, env=env)
    log = (results / (name + '.log')).read_text()
    if result.returncode != expected_code or expected_count not in log or any(x not in log for x in expected_lines):
        raise SystemExit('Comparison did not fail for the expected behavior: ' + name)
    print('Expected behavior confirmed: ' + name, flush=True)
