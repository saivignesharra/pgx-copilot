#!/usr/bin/env bash
# Pull the CPIC tables bundled in PharmCAT (phenotype maps + prescribing guidance).
# Pinned to the commit the evaluation was run on. Override with PHARMCAT_REF=<sha|branch>.
set -euo pipefail

REF=${PHARMCAT_REF:-8e6f81b9372da54f9281d452cd171253c6a8974f}
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
src=src/main/resources/org/pharmgkb/pharmcat

git -C "$tmp" init --quiet
git -C "$tmp" remote add origin https://github.com/PharmGKB/PharmCAT.git
git -C "$tmp" sparse-checkout set --no-cone "/$src/phenotype/*.json" "/$src/reporter/prescribing_guidance.json"
git -C "$tmp" fetch --quiet --depth 1 --filter=blob:none origin "$REF"
git -C "$tmp" checkout --quiet FETCH_HEAD

mkdir -p data/raw/phenotype
cp "$tmp/$src"/phenotype/*.json data/raw/phenotype/
cp "$tmp/$src"/reporter/prescribing_guidance.json data/raw/
git -C "$tmp" log -1 --format='%H %cs' > data/raw/SOURCE_COMMIT

rm -rf "$tmp"
echo "Done. PharmCAT commit: $(cat data/raw/SOURCE_COMMIT)"
