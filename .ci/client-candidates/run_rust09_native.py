import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

toolchain, target = sys.argv[1:]
root = Path.cwd()
results = root / 'results'
results.mkdir(exist_ok=True)
profiles = [('default-debug', []), ('default-release', ['--release']),
            ('all-features-debug', ['--all-features']),
            ('all-features-release', ['--all-features', '--release'])]
records = []


def run(variant, name, command, cwd):
    env = os.environ.copy()
    env['CARGO_TARGET_DIR'] = str(root / ('native-target-' + variant))
    record = {'variant': variant, 'name': name, 'command': command,
              'cwd': str(cwd), 'target': target, 'toolchain': toolchain,
              'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    path = results / (variant + '-' + name + '.log')
    print('BEGIN ' + json.dumps(record), flush=True)
    with path.open('w', encoding='utf-8') as log:
        try:
            process = subprocess.run(command, cwd=cwd, env=env, stdout=log,
                                     stderr=subprocess.STDOUT, timeout=900)
            record['exit_code'] = process.returncode
        except subprocess.TimeoutExpired:
            record['exit_code'] = 124
            record['timed_out_seconds'] = 900
        except OSError as error:
            record['exit_code'] = 125
            record['error'] = str(error)
    record['finished_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    record['log_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    (results / (variant + '-' + name + '.json')).write_text(json.dumps(record, indent=2) + '\n')
    print(path.read_text(encoding='utf-8', errors='replace'), flush=True)
    print('END ' + json.dumps(record), flush=True)
    records.append(record)
    return record['exit_code']


failures = []
for name, flags in profiles:
    command = ['cargo', '+' + toolchain, 'test', '--target', target, '--locked', *flags]
    if run('candidate', name, command, root / 'source'):
        failures.append((name, command))

example_failures = []
for example in ['axum-example', 'actix-web-example']:
    command = ['cargo', '+' + toolchain, 'run', '--target', target, '--locked']
    if run('candidate', example, command, root / 'source' / 'examples' / example):
        example_failures.append((example, command))

# Reproduce only unexpected native failures on unchanged production source.
# The baseline has no candidate regression tests; its results classify pre-existing failures.
for name, command in failures:
    run('baseline', name, command, root / 'baseline')
for example, command in example_failures:
    run('baseline', example, command, root / 'baseline' / 'examples' / example)

summary = {'toolchain': toolchain, 'target': target, 'records': records,
           'native_candidate_tests_passed': not failures,
           'example_exit_failures': [name for name, _ in example_failures]}
(results / 'native-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
# Upstream deliberately tolerates example exit failures. Preserve them separately.
raise SystemExit(1 if failures else 0)
