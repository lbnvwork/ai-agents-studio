---
type: instruction
owner: devops
updated: 2026-12-21
---

# Cline Kanban — настройка доски для агента

> Проверено на пилоте 21.12.26 (доски Януса `asst` и Iterum `pm-jan`). Kanban 0.1.70, Cline CLI из nvm node v22.21.0. Ключевые факты из опыта: Kanban признаёт воркспейс только как git-репозиторий, а worktree карточки ломают относительные симлинки — оба чинятся локальным служебным git в воркспейсе.

## Назначение

Зарегистрировать воркспейс агента (например, `studio/agents/asst` или `projects/iterum/agents/iterum-pm-jan`) как доску в Cline Kanban и добиться, чтобы из worktree карточки читались `.clinerules/`, `.cline/` и `docs` (канонический репозиторий доков проекта).

## Предусловия

- Kanban и Cline установлены: `export PATH="$HOME/.nvm/versions/node/v22.21.0/bin:$PATH"`.
- У воркспейса есть `.cline/` и `.clinerules/` (ставит `setup.sh` ядра) и симлинк `docs` на канон доков проекта.
- Панель запущена (см. «Запуск Cline Kanban через прокси для OpenRouter») — или запускается после настройки из любого git-корня.

## Шаги

### 1. Служебный локальный git в воркспейсе агента

Kanban требует git-репозиторий и хотя бы один коммит (база для worktree), иначе доску не признать, а карточку в работу не перевести. Remote не нужен и не ставится — репозиторий чисто локальный, на GitHub ничего не появляется. Коммит в нём — служебная необходимость запуска, а не проектный коммит; автор укажи честно (имя агента).

```bash
cd /home/max/work/lazurit/studio/agents/asst   # воркспейс агента
git init -q -b main .
printf '.cline/\n.clinerules/\ndocs\n' > .gitignore
git add .gitignore
git -c user.name='Janus' -c user.email='janus@local' commit -q -m 'asst: служебный git воркспейса для Kanban worktree'
git remote -v   # пусто — правильно
```

Почему именно так:

- Трекается только `.gitignore`. Сами `.cline/`, `.clinerules/` и `docs` — gitignored: Kanban при создании worktree зеркалит gitignored-пути физического репозитория в worktree **абсолютными** симлинками (`syncIgnoredPathsIntoWorktree`: все пути из `git ls-files --others --ignored`). Поэтому относительный `docs -> ../../lazurit-docs` в worktree становится рабочим абсолютным, а переносимость физического клона не страдает.
- Если трекать `docs`-симлинк и правила, worktree унаследует относительные ссылки, и `docs` из `~/.cline/worktrees/<id>/<агент>` будет битым — агент доки не увидит (как первый снимок `0fdd17f`).

Для каждого агента команды те же, меняется только каталог.

### 2. Регистрация в реестре Kanban

Имя доски (`workspaceId`) Kanban вычисляет сам: slug имени папки воркспейса (`toWorkspaceIdBase`: basename → lowercase → `[^a-z0-9]+` → `-`). Для `asst` это `asst`, для `iterum-pm-jan` — `iterum-pm-jan`.

Штатный путь — запустить Kanban из git-корня воркспейса: он сам создаст запись в `~/.cline/kanban/workspaces/index.json` и каталог состояния `~/.cline/kanban/workspaces/<id>/`. Ручная правка реестра допустима только вместе с шагами 1 и 3, иначе запись «висячая»: сервер её отбросит, а клиент при неизвестном проекте уведёт на первую доску (симптом: `/asst` редиректит на `/iterum-pm-jan`).

**Переименование каталога воркспейса** меняет `workspaceId` и адрес доски: старый адрес становится неизвестным проектом (клиент фолбэчится на первую доску), а в юнитах автозапуска `WorkingDirectory`/`--cwd` хаба на старом пути дают `200/CHDIR` после перезагрузки — перепривязывай юниты сразу (инцидент 26.12.26: `agents/pm-jan` → `agents/iterum-pm-jan`).

Если регистрируешь вручную, запись нужна в обоих местах:

```json
{
  "entries": {
    "asst": { "workspaceId": "asst", "repoPath": "/home/max/work/lazurit/studio/agents/asst" }
  },
  "repoPathToId": {
    "/home/max/work/lazurit/studio/agents/asst": "asst"
  }
}
```

### 3. Проверка доски

SPA на любом пути отдаёт 200 всегда — это не проверка. Настоящая проверка — снимок состояния через WebSocket (именно так клиент получает список проектов):

```python
import socket, base64, os, struct
s = socket.create_connection(('127.0.0.1', 3484), timeout=5)
key = base64.b64encode(os.urandom(16)).decode()
s.sendall(f"GET /api/runtime/ws?workspaceId=asst HTTP/1.1\r\nHost: 127.0.0.1:3484\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
buf = b''
while b'\r\n\r\n' not in buf: buf += s.recv(4096)
head, data = buf.split(b'\r\n\r\n', 1)
s.settimeout(3)
try:
    while len(data) < 2: data += s.recv(4096)
except Exception: pass
ln = data[1] & 0x7f; off = 2
if ln == 126: ln = struct.unpack('>H', data[2:4])[0]; off = 4
elif ln == 127: ln = struct.unpack('>Q', data[2:10])[0]; off = 10
print(data[off:off+ln][:1500].decode(errors='replace'))
```

В снимке должны быть `"currentProjectId": "asst"` и проект `asst` в списке `projects`. Плюс tRPC с заголовком воркспейса должен вернуть конфиг именно этого проекта (`projectConfigPath` внутри воркспейса):

```bash
curl -s -H 'x-kanban-workspace-id: asst' 'http://127.0.0.1:3484/api/trpc/runtime.getConfig?input=%7B%22json%22%3Anull%7D' | head -c 400
```

### 4. Тестовая карточка

В панели: Backlog → новая карточка → провайдер **deepseek** → старт. Промт проверки:

> Ты Янус (studio-asst). Ответь одним словом: completed. Кто ты по .clinerules/00-role.md и в каком каталоге находишься?

Ожидаемо: агент называет себя, каталог — `~/.cline/worktrees/<id>/<агент>`, а `docs/09-Служебное/Сскрипты/memo.py` из worktree читается.

## Примеры

Доска студии — `http://127.0.0.1:3484/asst`, доска Iterum-РП — `http://127.0.0.1:3484/iterum-pm-jan`, доска IBS-РП — `http://127.0.0.1:3484/ibs-pm-jan`. Один процесс Kanban обслуживает все зарегистрированные воркспейсы; доска выбирается именем каталога. Сервер при старте из не-git каталога берёт первую доску из индекса — поэтому «первая доска» в адресе не повод для паники: проверяй снимок, а не редирект.

## Чек-лист

- [ ] В воркспейсе есть локальный `.git`, remote пуст, коммитов ≥ 1
- [ ] Трекается только `.gitignore`; `.cline/`, `.clinerules/`, `docs` — gitignored
- [ ] В `~/.cline/kanban/workspaces/index.json` есть запись воркспейса
- [ ] WS-снимок отдаёт `currentProjectId` именно этого воркспейса
- [ ] Тестовая карточка отвечает, `docs` из worktree читается
- [ ] В физическом клоне абсолютных симлинков не появилось

## Скиллы в Kanban: два требования (инцидент с Жаном, 23.12)

Watcher Kanban собирает скиллы по каталогам `<workspace>/.cline/skills/<имя>/SKILL.md` и парсит frontmatter настоящим YAML. Оба требования — молчаливые: нарушение = скилл просто не появляется в available skills, без ошибки в чате.

1. **Каталог скилла — реальный, не симлинк.** Сканирование идёт через `readdir(withFileTypes)` и фильтр `isDirectory()`; для симлинка на каталог Node возвращает `false` — скилл невидим. Поэтому `setup.sh` ставит глобальные скиллы реальным каталогом с симлинком на файл внутри:
   ```
   ln -s $CORE/skills/<имя>/SKILL.md <каталог>/<имя>/SKILL.md   # <каталог> — реальный
   ```
   Содержимое по-прежнему единственное в ядре; дрейф ловит `setup.sh --check`.
2. **Frontmatter валиден как YAML.** `description: ...: ...` без кавычек — `Nested mappings are not allowed in compact mappings`, скилл пропускается. Правило: `description:` с «: » внутри — **только** в двойных кавычках (`description: "Триггеры: ..."`). `setup.sh --check` прогоняет гард по всем источникам ядра и профиля (PyYAML; если его нет — предупреждение, не падение).

Симптом «скилл недоступен» при наличии файла на диске = проверить оба пункта по цепочке: ядро (`settings/skills/<имя>/SKILL.md`) → оверлей профиля (`profiles/<проект>/skills/`) → раскатка (`setup.sh --check`, затем раскатка) → в клоне убедиться, что список из `ls -la .cline/skills` равен числу видимых скиллов.
