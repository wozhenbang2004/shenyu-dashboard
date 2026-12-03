#!/usr/bin/env bash
set -euo pipefail

control=control/.ci/shenyu-unsubmitted-r2
python --version | tee results/python-version.log
python -c 'import requests; print(requests.__version__)' | tee results/requests-version.log
for variant in baseline candidate; do
  status=0
  (cd "$variant" && python -m pytest -q --junitxml="../results/$variant.xml" test) 2>&1 \
    | tee "results/pytest-$variant.log" || status=$?
  python "$control/verify_python.py" "results/$variant.xml" "$variant" "$status" "results/verified-$variant.json"
done
