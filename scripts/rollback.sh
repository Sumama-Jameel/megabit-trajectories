#!/usr/bin/env bash
# Restore the corpus metadata to its pre-repair state and rebuild what is derived.
#
# A repair in this repository changes containers, not content. When a repair turns
# out to be wrong, the way back must be one command rather than a day of manual
# work. The frozen tag records the tree as audited, before any of it.
#
#   bash scripts/rollback.sh [tag]
#
# Content files are restored too: sanitize_paths and reconcile_index both rewrite
# sample metadata, and a partial rollback would leave a sample whose digest no
# longer matches its finalization record.

set -euo pipefail

TAG="${1:-dataset-v3.1-frozen}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! git rev-parse -q --verify "refs/tags/${TAG}" > /dev/null; then
  echo "rollback: tag ${TAG} does not exist" >&2
  exit 2
fi
if [ -n "$(git status --porcelain | grep -v '^??' || true)" ]; then
  echo "rollback: the tree has uncommitted changes; commit or discard them first" >&2
  git status --short | head -20 >&2
  exit 2
fi

echo "rollback: restoring tracked files from ${TAG}"
git checkout "${TAG}" -- .

if [ -f redaction_map.json ]; then
  rm -f redaction_map.json
fi

echo "rollback: recomputing derived files"
python3 verify.py --quiet
python3 scripts/build_splits.py
python3 scripts/metrics.py
python3 scripts/render_docs.py
python3 scripts/check_evidence.py --quiet || true

echo "rollback: done. The tree now matches ${TAG} plus regenerated derived files."
echo "rollback: take the repair again with: git checkout HEAD -- . && make release"
