---
type: instruction
owner: devops
updated: 2026-12-21
---

# Запуск Cline Kanban через прокси для OpenRouter

> Проверено 21.12.26 на живой машине: Kanban 0.1.70 (`--no-open --port auto`), hub-демон Cline. Суть: панельный SDK (undici/fetch) **не ходит через прокси из env сам по себе** — без `NODE_OPTIONS=--use-env-proxy` запросы к OpenRouter получают 403 `Access denied by security policy`, с флагом и Xray в env — 200. Ниже — точная команда запуска; ключи провайдеров сюда не попадают (берутся из `~/.cline/data/settings/`).

## Назначение

Поднять hub и панель Kanban так, чтобы в панели работали провайдеры через OpenRouter: нативный `openrouter` (модель `meta/muse-ember-1.1` и др.) и нативный `deepseek`. Кастомный `openai-compatible` панель не поддерживает — см. «Чего не делать».

## Предусловия

- Xray поднят: `xray-client.service` (HTTP на 127.0.0.1:1080). Без него OpenRouter с этого IP отвечает 403.
- Sail-прокси (если нужен маршрут sail из CLI): `openrouter-sail-proxy.service` (127.0.0.1:4000; проверка: `curl http://127.0.0.1:4000/v1/models` → `deepseek-sail`).
- Node из nvm в PATH: `~/.nvm/versions/node/v22.21.0/bin`.
- Провайдеры настроены в `~/.cline/data/settings/providers.json` / `models.json`.
- Автозапуск (основной путь, см. шаг 0): юниты `cline-hub.service` и `cline-kanban.service` в `~/.config/systemd/user/`, `linger` включён (`loginctl show-user max -p Linger` → `Linger=yes`) — user-сервисы стартуют при загрузке системы, до логина.

## Шаги

### 0. Автозапуск через systemd --user (основной путь)

После перезагрузки панель уже поднята — команды вводить не надо, открывай `http://127.0.0.1:3484/iterum-pm-jan` (доски: `/iterum-pm-jan`, `/ibs-pm-jan`, `/asst`).

Юниты уже созданы и включены:

```bash
systemctl --user is-enabled cline-hub.service cline-kanban.service   # enabled / enabled
systemctl --user status cline-hub.service cline-kanban.service --no-pager
```

- `cline-hub.service` — `Type=oneshot`, `RemainAfterExit=yes`: `cline hub start` сам демонизируется и выходит с кодом 0 (проверено 21.12.26), демон усыновляется systemd --user. Старт с `--no-connectors --login-shell-path`.
- `cline-kanban.service` — `Type=simple`, прямой вызов node: `node …/kanban/dist/cli.js --no-open --port 3484` (порт фиксирован, дефолт Kanban 0.1.70). `Restart=always`, `RestartSec=3`.
- Оба юнита: `After=/Wants= network-online.target xray-client.service` (+ kanban ждёт hub), proxy-env из шага 1 вшит в юниты; ключей в юнитах нет (провайдеры — из `~/.cline/data/settings/`). Логи: `/tmp/cline_hub.log`, `/tmp/cline_kanban.log`.
- Если Kanban обновился (`kanban --update`) — поправь версию в пути ExecStart юнита и `systemctl --user daemon-reload && systemctl --user restart cline-kanban.service`.
- Откат к ручному запуску: `systemctl --user disable --now cline-hub.service cline-kanban.service`, дальше — шаги 1–3 ниже.

Переменные окружения (шаг 1) нужны только для ручного запуска из терминала — у юнитов они уже вшиты.

### 1. Переменные окружения (один блок перед ручным запуском)

```bash
export PATH="$HOME/.nvm/versions/node/v22.21.0/bin:$PATH"
export NODE_OPTIONS=--use-env-proxy
export http_proxy=http://127.0.0.1:1080 https_proxy=http://127.0.0.1:1080
export HTTP_PROXY=http://127.0.0.1:1080 HTTPS_PROXY=http://127.0.0.1:1080
export NO_PROXY=127.0.0.1,localhost,::1,[::1] no_proxy=127.0.0.1,localhost,::1,[::1]
export CLINE_TRUST_WORKSPACE=1
```

`NODE_OPTIONS=--use-env-proxy` — главное: без него undici игнорирует `*_proxy` в env. Проверено голым `fetch('https://openrouter.ai/api/v1/models')`: без флага 403, с флагом 200.

### 2. Каталог запуска

Kanban стартует из git-корня воркспейса, чья доска нужна первой (сервер запоминает стартовый cwd и при не-git запуске берёт первую доску из индекса). Для панели со всеми досками достаточно любого зарегистрированного воркспейса, например Iterum-РП:

```bash
cd /home/max/work/lazurit/projects/iterum/agents/iterum-pm-jan
```

### 3. Hub и панель

```bash
cline hub start --cwd /home/max/work/lazurit/projects/iterum/agents/iterum-pm-jan   # терминал 1 (фон)
kanban --no-open --port auto                                                  # терминал 2
```

Адрес панели — из лога kanban или `ss -tlnp` (обычно 3484). Доски выбираются именем каталога воркспейса: `/iterum-pm-jan` (Iterum), `/ibs-pm-jan` (IBS), `/asst` (студия) — регистрацию см. в инструкции «Cline Kanban — настройка доски для агента».

Проверка env живых процессов (печатаются только имена переменных, без ключей):

```bash
for pid in $(pgrep -f 'bin/kanban|hub-daemon'); do
  echo "-- pid=$pid cwd=$(readlink /proc/$pid/cwd)"
  tr '\0' '\n' < /proc/$pid/environ | grep -E '^(NODE_OPTIONS|HTTPS_PROXY|HTTP_PROXY|NO_PROXY)='
done
```

### 4. Проверка провайдеров

- **deepseek** — дефолт панели, работает и без прокси.
- **openrouter** (нативный, модель `meta/muse-ember-1.1`) — работает только с env из шага 1 у **обоих** процессов (hub и kanban). Тест — новой карточкой в панели с этим провайдером; упавшую карточку не чинить — создавать новую (`clineSettings{providerId,modelId}` фиксируется на карточке).

Живой env запущенных процессов (21.12.26):

```
NODE_OPTIONS=--use-env-proxy
HTTP_PROXY=http://127.0.0.1:1080
http_proxy=http://127.0.0.1:1080
HTTPS_PROXY=http://127.0.0.1:1080
https_proxy=http://127.0.0.1:1080
NO_PROXY=127.0.0.1,localhost,::1,[::1]
```

## Примеры

CLI-альтернатива без панели (тот же Sail):

```bash
cd /home/max/work/lazurit/studio/settings
./toolkit/run-agent.sh studio-asst "твой промт" --route=sail
```

## Чего не делать

- Провайдер `openai-compatible` в панели не использовать: в панельном SDK только 12 встроенных провайдеров каталога, кастомный в сессию не регистрируется (`Unknown or disabled provider`) — Ember там только через нативный `openrouter`, Sail только через CLI `run-agent.sh --route=sail`.
- Не запускать hub/kanban без `NODE_OPTIONS` «для скорости»: OpenRouter вернёт 403, и это выглядит как «провайдер отказал», а не как проблема прокси.
- Не светить ключи из `providers.json` в чаты и логи — в env нужны только прокси-переменные.

## Чек-лист

- [ ] Автозапуск: `systemctl --user is-enabled cline-hub.service cline-kanban.service` → `enabled/enabled`, `loginctl show-user max -p Linger` → `Linger=yes`
- [ ] `ss -tlnp` показывает 1080 (xray), 25463 (hub), 3484 (kanban)
- [ ] У обоих процессов в env есть `NODE_OPTIONS=--use-env-proxy` и `*_proxy` на 127.0.0.1:1080
- [ ] `curl http://127.0.0.1:3484/<доска>` — 200; WS-снимок отдаёт нужный `currentProjectId`
- [ ] Тестовая карточка на deepseek отвечает; на openrouter отвечает только с env из шага 1
