#!/bin/sh
set -eu

REPO_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
SKILLS_DIR="$REPO_ROOT/skills"
TARGET_DIR="${1:-$HOME/.agents/skills}"

if [ ! -d "$SKILLS_DIR" ]; then
    echo "error: skills directory not found: $SKILLS_DIR" >&2
    exit 1
fi

mkdir -p "$TARGET_DIR"

failed=0
found=0

for skill_path in "$SKILLS_DIR"/*; do
    [ -d "$skill_path" ] || continue
    [ -f "$skill_path/SKILL.md" ] || continue
    found=1

    name=$(basename -- "$skill_path")
    source_path=$(CDPATH= cd -- "$skill_path" && pwd -P)
    link_path="$TARGET_DIR/$name"

    if [ -L "$link_path" ]; then
        existing_target=$(CDPATH= cd -- "$link_path" 2>/dev/null && pwd -P || true)
        if [ "$existing_target" != "$source_path" ]; then
            echo "[FAIL] $name: $link_path points to '${existing_target:-<broken>}' instead of '$source_path'" >&2
            failed=1
            continue
        fi
        action="OK (existing)"
    elif [ -e "$link_path" ]; then
        echo "[FAIL] $name: $link_path already exists and is not a symlink" >&2
        failed=1
        continue
    else
        ln -s "$source_path" "$link_path"
        action="linked"
    fi

    resolved_target=$(CDPATH= cd -- "$link_path" 2>/dev/null && pwd -P || true)
    if [ -z "$resolved_target" ] || [ ! -d "$resolved_target/../../tools" ]; then
        echo "[FAIL] $name: resolved target '${resolved_target:-<unresolved>}' cannot find ../../tools" >&2
        failed=1
        continue
    fi

    echo "[ OK ] $name: $action ($link_path -> $resolved_target; tools verified)"
done

if [ "$found" -eq 0 ]; then
    echo "error: no skills found under $SKILLS_DIR" >&2
    exit 1
fi

exit "$failed"
