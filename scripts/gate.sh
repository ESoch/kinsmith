#!/bin/sh
# Everything that must pass before a release, run on a clean clone of the current commit.
#   scripts/gate.sh [--linux]      --linux also runs it in a new Linux container (needs Docker)
set -eu
export NO_COLOR=1 PYTHON_COLORS=0
here=$(cd "$(dirname "$0")/.." && pwd)
temp=$(mktemp -d)
passed=no
trap 'rm -rf "$temp"; test $passed = yes || echo "FAILED"' EXIT
test -z "$(git -C "$here" status --porcelain)" || { echo "There are uncommitted changes. This tests commits."; exit 1; }
git clone -q "$here" "$temp/kinsmith"
cd "$temp/kinsmith"
echo "Commit $(git rev-parse --short HEAD)"

one='set -e
"$PY" --version
"$PY" scripts/test.py
"$PY" scripts/test.py evals.traps.test_traps
own=$(mktemp -d); trap "rm -rf \"$own\"" EXIT  # so that two gates at once do not share a file
"$PY" scripts/kinsmith demo "$own/demo" > "$own/demo.txt"; tail -3 "$own/demo.txt"; test -f "$own/demo/site/index.html"'

for python in ${PYTHONS:-/usr/bin/python3 python3}; do
    echo "== $(uname -s), $python"
    PY=$python sh -c "$one"
done
scripts/kinsmith demo "$temp/demo" > "$temp/demo.txt" && echo "scripts/kinsmith demo: exit 0, $(grep ' steps ' "$temp/demo.txt")"

if [ "${1:-}" = "--linux" ]; then
    for image in python:3.9-slim python:3-slim; do
        echo "== Linux container, $image"
        docker run --rm --network none -v "$temp/kinsmith:/given:ro" -e PY=python3 -e NO_COLOR=1 -e PYTHON_COLORS=0 \
            -e JOBS "$image" sh -c "cp -r /given /work && cd /work && $one"
    done
fi
passed=yes
echo "Everything passed for $(git rev-parse --short HEAD)"
