#!/usr/bin/env bash
# Copy what the Hugging Face Space needs into a local clone of the Space repo.
# Usage: deploy/hf-space/sync.sh path/to/space-clone
set -euo pipefail

target="${1:?usage: sync.sh <path to a local clone of the Space repo>}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

mkdir -p "$target"
rm -rf "${target:?}/app"
cp -R "$root/app" "$target/app"
find "$target/app" -name __pycache__ -type d -prune -exec rm -rf {} +
cp "$root/pyproject.toml" "$root/uv.lock" "$root/.python-version" "$target/"
cp "$root/deploy/hf-space/Dockerfile" "$root/deploy/hf-space/README.md" "$target/"
echo "Synced to $target. Next: cd $target && git add -A && git commit -m 'Sync' && git push"
