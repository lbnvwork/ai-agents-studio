#!/usr/bin/env bash
# run-agent.sh — запуск агента Iterum из Cline CLI (пилот 0.6, фаза 2/4).
# Использование: run-agent.sh <код-агента> "<промт>" [--route ember|deepseek|sail]
# Коды: iterum-jan|iterum-may|iterum-jun|iterum-apr|iterum-feb|iterum-gds|iterum-mar|iterum-jul
# Маршруты (решение руководителя 20.12.26):
#   ember   — openai-compatible: meta/muse-ember-1.1 (OpenRouter, платный слаг), через Xray
#   deepseek— нативный DeepSeek deepseek-flash (api.deepseek.com)
#   sail    — deepseek/deepseek-v4.1-flash-1017 (Sail Research, FP4) через локальный
#             прокси 127.0.0.1:4000; отдельный профиль ~/.cline-sail (иначе CLI
#             перенастраивает общий openai-compatible), модель deepseek-sail
# По умолчанию: provider deepseek, --auto-approve true ТОЛЬКО для headless read-only
# пилотов; для работы с файлами — интерактивный TUI (-i) или --auto-approve false
# в настоящем терминале (без TTY run_commands абортится).
set -euo pipefail
export PATH="$HOME/.nvm/versions/node/v22.21.0/bin:$PATH"
export CLINE_TRUST_WORKSPACE=1
# Xray-прокси студии (как в VS Code http.proxy): без него CLI не ходит в openrouter/meta.
export http_proxy="http://127.0.0.1:1080" https_proxy="http://127.0.0.1:1080"
export HTTP_PROXY="$http_proxy" HTTPS_PROXY="$https_proxy"

code="${1:?код агента}"; prompt="${2:?промт}"; shift 2 || true
ROUTE="${ROUTE:-deepseek}"
for a in "$@"; do case "$a" in --route=*) ROUTE="${a#--route=}";; esac; done
# sail: отдельный config/data-dir, чтобы не ломать общий openai-compatible (Ember)
case "$ROUTE" in
  sail)    EXTRA=(--config "$HOME/.cline-sail" --data-dir "$HOME/.cline-sail/data" --provider openai-compatible) ;;
  ember)   EXTRA=(--provider openai-compatible) ;;
  deepseek) EXTRA=(--provider deepseek) ;;
  *) echo "неизвестный маршрут: $ROUTE (ember|deepseek|sail)" >&2; exit 2 ;;
esac
export NO_PROXY="127.0.0.1,localhost" no_proxy="127.0.0.1,localhost"
case "$code" in
  iterum-jan)  dir=pm-jan ;;
  iterum-apr)  dir=lead-apr ;;
  iterum-may)  dir=dev-may ;;
  iterum-jun)  dir=dev-jun ;;
  iterum-feb)  dir=analyst-feb ;;
  iterum-gds)  dir=design-gds ;;
  iterum-mar)  dir=tester-mar ;;
  iterum-jul)  dir=devops-jul ;;
  *) echo "неизвестный код: $code" >&2; exit 2 ;;
esac
ROOT="/home/max/work/lazurit/projects/iterum/agents/$dir"
exec timeout "${TIMEOUT:-280}" cline --cwd "$ROOT" "${EXTRA[@]}" \
  --auto-approve "${AUTO_APPROVE:-true}" --json "$prompt"
