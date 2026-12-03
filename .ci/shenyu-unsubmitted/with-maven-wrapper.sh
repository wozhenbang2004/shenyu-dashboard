#!/usr/bin/env bash
set -euo pipefail

properties=.mvn/wrapper/maven-wrapper.properties
original="$(mktemp)"
cp "$properties" "$original"
trap 'cp "$original" "$properties"; rm -f "$original"' EXIT
sed -i 's|https://repo.maven.apache.org/maven2/|https://maven-central.storage-download.googleapis.com/maven2/|g' "$properties"
bash .github/scripts/ensure-maven-wrapper.sh
./mvnw "$@"
