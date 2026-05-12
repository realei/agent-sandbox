#!/usr/bin/env bash
# Sets up the workspace/ directory:
#   workspace/input/   — empty, for task inputs
#   workspace/output/  — empty, agent writes results here
#   workspace/skills/  — clones the pptx skill from anthropics/skills
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
WS="$ROOT/workspace"

mkdir -p "$WS/input" "$WS/output" "$WS/skills"

if [ ! -d "$WS/skills/pptx" ]; then
  echo "[setup] fetching pptx skill from anthropics/skills..."
  TMP=$(mktemp -d)
  git clone --depth 1 --filter=blob:none --sparse \
    https://github.com/anthropics/skills.git "$TMP/skills"
  (cd "$TMP/skills" && git sparse-checkout set skills/pptx)
  cp -r "$TMP/skills/skills/pptx" "$WS/skills/pptx"
  rm -rf "$TMP"
  echo "[setup] pptx skill installed at $WS/skills/pptx"
else
  echo "[setup] pptx skill already present, skipping"
fi

echo
echo "Workspace ready at: $WS"
echo "  input/   $(ls "$WS/input"  | wc -l) file(s)"
echo "  output/  $(ls "$WS/output" | wc -l) file(s)"
echo "  skills/  $(ls "$WS/skills" | wc -l) skill(s)"
