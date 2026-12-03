#!/usr/bin/env bash
set -euo pipefail

control=control/.ci/shenyu-final-regressions
python --version | tee results/python-version.log
python -c 'import requests; print(requests.__version__)' | tee results/requests-version.log
for variant in baseline candidate; do
  status=0
  (cd "$variant" && python -m pytest -q --junitxml="../results/$variant.xml" test) 2>&1 \
    | tee "results/$variant-pytest.log" || status=$?
  python "$control/verify_regressions.py" 14 "$variant" "$status" "results/$variant.xml" "$variant" \
    | tee "results/$variant-tests.json"
done
