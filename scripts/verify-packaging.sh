#!/usr/bin/env bash
set -euo pipefail

TMPDIR_PKG=$(mktemp -d)
trap 'rm -rf "$TMPDIR_PKG"' EXIT

echo "==> Creating temporary venv in $TMPDIR_PKG/venv ..."
uv venv "$TMPDIR_PKG/venv"

echo "==> Installing package in editable mode ..."
uv pip install -e . --python "$TMPDIR_PKG/venv/bin/python" --quiet

echo "==> Checking entry point (kaji --help) ..."
"$TMPDIR_PKG/venv/bin/kaji" --help > /dev/null

echo "==> Checking package metadata ..."
"$TMPDIR_PKG/venv/bin/python" -c "
import importlib.metadata
meta = importlib.metadata.metadata('kaji')
print(f\"  Name: {meta['Name']}\")
print(f\"  Version: {meta['Version']}\")
"

echo "==> Checking bundled assets (sdist, wheel from tree, wheel from sdist) ..."
# Builds in a temporary directory, installs each artifact into its own temporary venv, and compares
# load_bundle() (called with python -I from outside the repository) against plan_bundle(<repo root>).
"$TMPDIR_PKG/venv/bin/python" scripts/verify_bundle.py --build --work-dir "$TMPDIR_PKG/bundle"

echo "==> verify-packaging: OK"
