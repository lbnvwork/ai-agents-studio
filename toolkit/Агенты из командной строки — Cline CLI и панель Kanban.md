---
type: instruction
owner: devops
updated: 2026-12-20
---

# Агенты из командной строки — Cline CLI и панель Kanban

> Пилот CLIPILOT-001 (0.6): консольные агенты Cline CLI. Цель: не держать N окон VS Code ради чатов с агентами. Одно окно VS Code (Янус) — для размышлений; агенты проекта ведут работу из Cline CLI в терминале, а всеми переписками управляешь из одной панели Kanban. VS Code-чаты при этом не ломаются: база сессий общая (`~/.cline/data/db/sessions.db`).

## 1. Что где лежит

| Что | Где |
|---|---|
| Панель (Kanban) | `http://127.0.0.1:3484/iterum-pm-jan` (порт может отличаться — смотри лог запуска) |
| Hub (демон) | `ws://127.0.0.1:25463/hub` |
| Агенты Iterum | `projects/iterum/agents/<имя>` (pm-jan, lead-apr, dev-may, dev-jun, …) |
| Доки | `projects/iterum/iterum-docs` (симлинк `docs` в каждом клоне) |
| Обёртка запуска | `agents/toolkit/run-agent.sh` |
| Стоимость сессий | `agents/toolkit/cost_report.py` |

## 2. Предусловия (один раз)

Машина: Xray должен идти (`xray-client.service`, порт 1080) и sail-прокси (`openrouter-sail-proxy.service`, порт 4000) — без них CLI не ходит в OpenRouter/Sail. Node — через nvm:

```bash
export PATH="$HOME/.nvm/versions/node/v22.21.0/bin:$PATH"
npm i -g cline kanban@latest   # уже установлено 20.12.26, при чистой машине — эта строка
```

## 3. Ежедневный старт (три терминала)

Всё запускается из каталога пилота с trust-переменной:

```bash
export PATH="$HOME/.nvm/versions/node/v22.21.0/bin:$PATH"
export CLINE_TRUST_WORKSPACE=1
export http_proxy=http://127.0.0.1:1080 https_proxy=http://127.0.0.1:1080
export HTTP_PROXY=http://127.0.0.1:1080 HTTPS_PROXY=http://127.0.0.1:1080
export NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
cd /home/max/work/lazurit/projects/iterum/agents/iterum-pm-jan

cline hub start --cwd /home/max/work/lazurit/projects/iterum/agents/iterum-pm-jan   # терминал 1 (фон)
kanban --no-open --port auto                                                  # терминал 2 — панель
# адрес панели — из лога kanban (http://127.0.0.1:<порт>/iterum-pm-jan); открыть в браузере
```

Hub и Kanban не нужно держать постоянно: поднял — поработал — `cline hub stop`. Панель (Kanban) при этом покажет сессии из общей базы.

## 4. Как вести работу с агентом (принцип)

Один агент = одна CLI-сессия = один каталог `agents/<имя>`. Сессия создаётся первым промтом и живёт в базе; продолжение — всегда тем же `--id`, а не новым чатом. Правила агента CLI подхватывает сам из `.clinerules/` его клона.

**Интерактивно (обычная работа, рекомендуется):**

```bash
cd /home/max/work/lazurit/projects/iterum/agents/iterum-dev-may
cline -i        # TUI: виден диалог, можно отвечать на аппрувы, файлы правит с подтверждением
```

`--auto-approve false` — с файлами и командами работает только так (с подтверждением). В TUI агент полностью функциональный, как в VS Code, но окно VS Code не нужно.

**Параллельно:** второй агент — второй терминал (или tmux-окно) со своим `cd` и своей сессией. Переключение между терминалами/вкладками Kanban выполнение не прерывает — в отличие от окон VS Code. В Kanban сессии видны все сразу (группировка по cwd = по агентам).

**Запустить/продолжить из скрипта (headless):**

```bash
# обёртка: агент, промт, маршрут модели
bash agents/toolkit/run-agent.sh iterum-jan "Синхронизируйся и детализируй WBS 0.2" --route=sail
bash agents/toolkit/run-agent.sh iterum-may "Прочитай статью 0.3 и напиши статус" --route=deepseek
# продолжить существующую сессию:
cline --cwd /home/max/work/lazurit/projects/iterum/agents/iterum-pm-jan --id <session-id> "продолжай"
cline history --limit 5     # найти session-id и статус/цену (source: cli|vscode)
```

Маршруты моделей (`--route=`): `ember` — openai-compatible `meta/muse-ember-1.1`; `deepseek` — нативный DeepSeek; `sail` — `deepseek/deepseek-v4.1-flash-1017` через локальный прокси 4000 (профиль `~/.cline-sail`). Детали и цены — INS-026 у Деса.

**Важно про approve:** в headless без TTY с `--auto-approve false` агент абортится на любой команде («requires approval in a TTY session»). Автономные read-only прогоны — `--auto-approve true` + промт «ничего не меняй»; рабочую правку файлов — только интерактивно (TUI/VS Code).

## 4.1 Панель Kanban глазами (что означают экраны)

Открыв `http://127.0.0.1:3484/iterum-pm-jan`, ты видишь:

- **Projects** — папки, из которых запускали Kanban/hub (cwd). Для Iterum — `iterum-pm-jan` (`agents/iterum-pm-jan`). `ibs-pm-jan` рядом — остаток первого запуска из старой сессии Януса; игнорируй.
- **Backlog / In Progress / Review / Done** — карточки-задачи Kanban, **не** переписки и не статусы статей. Карточка = задание агенту в папке проекта: `C` — создать, `Ctrl+B` — старт из Backlog, `Alt+Shift+Enter` — старт+открыть, переписка и терминал (`Ctrl+J`) — внутри карточки. Две карточки = две параллельные сессии; переключение не прерывает выполнение (ради этого всё и затевалось).
- **Вкладка Kanban Agent** (рядом с Projects) — отдельный «мета-агент» самой панели, а не чат с агентом проекта: ему пишут «Ask Cline to add, edit, start, or link tasks» / «разбей фичу на связанные подзадачи». Он создаёт/правит/запускает карточки от твоего имени; сами карточки потом выполняются уже агентами проектов. Стартовый промт Яна туда не кладут. Если проекта не выбрано — «Select a project to use the agent».
- **Open ▾** — открыть папку проекта в редакторе (VS Code/Cursor/Zed/…). Для управления из панели не требуется.
- **Settings → Agent: Cline** (выбран по умолчанию) — то, что надо; Claude Code/Codex/Droid/Kiro не ставить. Провайдер/модель в панели не трогать: маршруты моделей задаются обёрткой `run-agent.sh --route=…` в терминале и остаются единственной правдой. Git Prompts — шаблоны Commit/PR внутри задач (по желанию), Script shortcuts — свои команды (пока пусто).

Практический цикл: выбрал проект `iterum-pm-jan` → `C` → описал задачу (напр. «детализируй WBS 0.2») → карточка в Backlog → `Ctrl+B` → агент работает в `agents/iterum-pm-jan` по `.clinerules` Яна → двигай карточку по колонкам. Для другого агента — карточка в его папке (cwd выбирается при создании; сессии Майка уже есть в базе).

## 5. Ручная проверка (7 шагов)

1. Поднять hub + Kanban (раздел 3), открыть панель — видна ли сессия Януса (VS Code) и CLI-сессии Яна/Майка?
2. В панели переключить контекст на сессию Яна — не прервалось ли выполнение VS Code-сессии?
3. `cline history --json --limit 5` — источник `cli`, `cwd=agents/iterum-pm-jan`, статус, цена?
4. Продолжить сессию Яна по `--id` коротким промтом — работает в `agents/iterum-pm-jan`, сам не коммитит?
5. Запустить вторую сессию (Майк) параллельно — обе живут и видны в панели?
6. Открыть design-gds/analyst-feb через их `.code-workspace` — docs-репозиторий виден в Source Control?
7. `setup.sh --project iterum --check` — «Дрейфа нет».

## 6. Откат в VS Code

Ничего не ломается: открой клон агента через его `<имя>.code-workspace` (File → Open Workspace from File), продолжи сессию в VS Code — база одна, `cline history` показывает и те, и другие. CLI — это способ запуска, а не замена VS Code навсегда.

## 7. Грабли

- Нет `*_proxy` в оболочке → провайдеры «отказывают» (DNS/403). Лечится экспортом из раздела 3 или обёрткой `run-agent.sh`.
- `ECONNREFUSED 127.0.0.1:4000` → sail-прокси не поднят: `systemctl --user start openrouter-sail-proxy`.
- Фоновые процессы в Background-шелле умирают с вызовом — долгие задачи гонять передним планом или в tmux.
- Старый `cwd` мёртвой сессии (`spawn ENOENT`) → шим-симлинк старого адреса на новый каталог (скилл `terminal-recovery`).
- `Unknown or disabled provider "openai-compatible"` в панели → в панельном SDK встроены только 12 провайдеров каталога (`openai-native`, `anthropic`, `deepseek`, `openrouter`, …); кастомный `openai-compatible` в сессии не регистрируется (баг/ограничение панели) — Ember и sail через **панель** этим маршрутом недоступны, только CLI/VS Code. Прямой `openrouter` в панели — `Access denied by security policy` без прокси; **с прокси Xray в env hub+kanban работает** (проверено 20.12.26 вечером: сессия `completed` на `deepseek/deepseek-v4.1-flash-1017`). Дефолт панели — `deepseek` (`deepseek-v4-flash`). Мусор в списке моделей (`m`, `me`, `meta/mu`, …) — UI панели писал каждый символ ввода отдельной моделью в `models.json`; лечить — чисткой файла до настоящих моделей и перезапуском hub+Kanban. Тест провайдера в панели — **новой** карточкой (`clineSettings{providerId,modelId}`), не перезапуском упавшей.
- Sail/самый дешёвый провайдер в панели: OpenRouter сам выбирает провайдера — без форса это случайный (Wafer/InferenceNet), с `sort=price` — самый дешёвый в моменте, с `provider.order=["Sail Research"]` — именно Sail (проверено 20.12.26). Панельный SDK сортировку/порядок провайдеров не пробрасывает, поэтому sail в панели — только CLI (`run-agent.sh --route=sail`, локальный прокси 127.0.0.1:4000). Ember в панели — через прямой `openrouter` с моделью `meta/muse-ember-1.1`.
