#!/usr/bin/env bash
# Exercise the same generator installation path used by a consumer.
set -euo pipefail
cd "$(dirname "$0")"
driver=scoop
binary=target/users
if [[ "${OS:-}" == Windows_NT ]]; then
  driver=sco
  binary=target/users.exe
fi
"$driver" fmt --workspace --check
"$driver" fmt --check fixtures/invalid.scoop
"$driver" check --release -p scoop:scoop-openapi-generator --tests
"$driver" install scoop:scoop-codec-generator
"$driver" install --path packages/scoop-openapi-generator
"$driver" check --workspace --release --tests
"$driver" build --workspace --release
"$driver" test --workspace --release
"$driver" build integration --release -o "$binary"
python integration/http_test.py "$binary"
python integration/diagnostics.py "$driver"
