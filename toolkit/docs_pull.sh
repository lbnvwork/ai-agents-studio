#!/usr/bin/env bash
# Фоновая подтяжка канонов доков для Obsidian руководителя (вариант Б).
# Семантика: fetch всегда; merge --ff-only ТОЛЬКО если дерево чистое и нет локальных
# коммитов впереди origin. Грязный канон или diverge — пропуск без единого изменения
# рабочего дерева. Никакого rebase/autostash/reset.
set -u
LOG="${XDG_STATE_HOME:-$HOME/.local/state}/docs-pull.log"
mkdir -p "$(dirname "$LOG")"
for repo in "$@"; do
  [ -d "$repo/.git" ] || { echo "$(date '+%F %T') SKIP $repo (no .git)" >> "$LOG"; continue; }
  git -C "$repo" fetch -q origin 2>>"$LOG" || { echo "$(date '+%F %T') FETCH-FAIL $repo" >> "$LOG"; continue; }
  if [ -n "$(git -C "$repo" status --porcelain 2>/dev/null)" ]; then
    echo "$(date '+%F %T') DIRTY-SKIP $repo" >> "$LOG"; continue
  fi
  ahead=$(git -C "$repo" rev-list --count HEAD..origin/main 2>/dev/null || echo 0)
  behind=$(git -C "$repo" rev-list --count origin/main..HEAD 2>/dev/null || echo 0)
  if [ "$behind" != "0" ]; then echo "$(date '+%F %T') AHEAD-SKIP $repo (local ahead $behind)" >> "$LOG"; continue; fi
  if [ "$ahead" != "0" ]; then
    git -C "$repo" merge -q --ff-only origin/main >>"$LOG" 2>&1 && echo "$(date '+%F %T') FF $repo (+$ahead)" >> "$LOG" || echo "$(date '+%F %T') FF-FAIL $repo" >> "$LOG"
  fi
done
