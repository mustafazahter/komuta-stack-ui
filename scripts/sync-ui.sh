#!/usr/bin/env bash
# Vendor stack_ui (the optional admin panel) and its skills into a stack repository.
# stack_kit itself is vendored separately with stack-kit/scripts/sync-kit.sh (stack_ui needs it).
#
#   scripts/sync-ui.sh <target-repo>            copy stack_ui/ -> <target-repo>/stack_ui/
#   scripts/sync-ui.sh <target-repo> --skills   also copy skills-shared/* -> <target-repo>/.claude/skills/
#                                                (an existing, different skill is kept; the new version is
#                                                 left next to it as SKILL.md.ui-new)
set -euo pipefail

UI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${1:-}"
WITH_SKILLS="${2:-}"

if [[ -z "$TARGET" || ! -d "$TARGET" ]]; then
  echo "usage: scripts/sync-ui.sh <target-repo> [--skills]" >&2
  exit 2
fi
TARGET="$(cd "$TARGET" && pwd)"
if [[ "$TARGET" == "$UI_DIR" ]]; then
  echo "error: target is stack-ui itself" >&2
  exit 2
fi
if [[ ! -d "$TARGET/stack_kit" ]]; then
  echo "warning: $TARGET has no stack_kit/; vendor it too (stack-kit/scripts/sync-kit.sh)" >&2
fi

rm -rf "$TARGET/stack_ui"
mkdir -p "$TARGET/stack_ui"
(cd "$UI_DIR/stack_ui" && find . -type f -not -path '*/__pycache__/*' -not -name '*.pyc' -print0 \
  | while IFS= read -r -d '' f; do mkdir -p "$TARGET/stack_ui/$(dirname "$f")"; cp "$f" "$TARGET/stack_ui/$f"; done)
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$UI_DIR/pyproject.toml" | head -1)"
printf 'Vendored copy of stack_ui %s (komuta-stack-ui). Do not edit here; change stack-ui and re-run scripts/sync-ui.sh.\nNeeds stack_kit/ next to it and the cryptography package for UI_AUTH=komuta.\n' \
  "$VERSION" > "$TARGET/stack_ui/VENDORED.txt"
echo "stack_ui $VERSION -> $TARGET/stack_ui"

if [[ "$WITH_SKILLS" == "--skills" ]]; then
  mkdir -p "$TARGET/.claude/skills"
  for dir in "$UI_DIR"/skills-shared/*/; do
    name="$(basename "$dir")"
    if [[ -e "$TARGET/.claude/skills/$name" ]]; then
      if cmp -s "$dir/SKILL.md" "$TARGET/.claude/skills/$name/SKILL.md"; then
        echo "skill $name up to date"
      else
        cp "$dir/SKILL.md" "$TARGET/.claude/skills/$name/SKILL.md.ui-new"
        echo "WARNING: skill $name differs; kept yours, new version saved as .claude/skills/$name/SKILL.md.ui-new" >&2
      fi
    else
      cp -R "$dir" "$TARGET/.claude/skills/$name"
      echo "skill $name -> $TARGET/.claude/skills/$name"
    fi
  done
fi
