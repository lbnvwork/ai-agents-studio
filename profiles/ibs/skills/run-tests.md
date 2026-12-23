---
name: run-tests
description: "Прогон тестов и линтеров ibs (веб-стек: Symfony/PHP + Vue/Node)."
---

# Run-tests (ibs)

- Бэкенд: `docker compose -p <проект> exec -T php sh -lc 'vendor/bin/phpunit'` (workdir `/var/www/html`, PHP 8.3).
- Бэкенд-статика: `docker compose -p <проект> exec -T php sh -lc 'vendor/bin/phpstan analyse --no-progress'`.
- Фронтенд: `docker compose -p <проект> exec -T node sh -lc 'npm test'` (workdir `/app`, Node 20.20.2). Скрипт в `frontend/package.json` — **`test`** (`vitest run`), есть ещё `test:watch`; **`test:unit` не существует**. Локально не гоняется: Node 18.20.8 ломает vitest (`rolldown` требует `node:util.styleText` из Node ≥ 20.12).
- Линтеры (жёсткий режим, fail): PHP CS Fixer (`@PSR12 + @Symfony`, `--dry-run --diff`), PHPStan с расширениями (`strict-rules`, `deprecation-rules`, `unused-public`, `phpstan-doctrine`, `phpstan-phpunit`), `composer-unused`, Deptrac (границы контекстов по ADR); ESLint (flat + vue + sort-imports) / Prettier / Stylelint; Knip. Либо `make ci` целиком.
- Результат в отчёт/PR: `phpunit OK (N tests)` · `phpstan analyse OK` · `npm test OK (N файлов / N тестов)`.

## Xdebug — не ломая настройки

`docker/php/xdebug.ini`, `docker-compose.override.yml` и `.vscode/launch.json` — общие и личные
настройки, их **не правишь**. Режим задаётся переменной окружения на одну команду
(`XDEBUG_MODE` перекрывает `xdebug.mode` из ini и на другие прогоны не влияет):

```bash
# покрытие (медленнее в 2–5 раз — только когда оно действительно нужно)
docker compose exec -T -e XDEBUG_MODE=coverage php sh -lc 'vendor/bin/phpunit --coverage-text'
# читаемые ошибки и stack trace в логах
docker compose exec -T -e XDEBUG_MODE=develop php sh -lc 'vendor/bin/phpunit --filter SomeTest'
# массовый прогон — выключить, чтобы не терять скорость
docker compose exec -T -e XDEBUG_MODE=off php sh -lc 'vendor/bin/phpunit'
```

**`XDEBUG_SESSION` не выставляешь никогда:** это триггер ожидания слушателя на 9003, команда
повиснет до таймаута. Триггер включает человек в VS Code.
Подробно — `04-Разработка/Инструкции/Xdebug в Docker (VS Code).md` (INS-020).

## Если тесты падают на «undefined column/table»

Это не код, а **устаревшая тестовая БД** (`symfony_test` не мигрируется сама). Догони миграции:

```bash
docker compose exec -T php sh -lc 'php bin/console doctrine:migrations:migrate --env=test --no-interaction --allow-no-migration'
```

Совсем старая схема (нет `regions`/`federal_districts`) — пересоздать тестовую БД:

```bash
docker compose exec -T php sh -lc 'php bin/console doctrine:database:drop --env=test --force --if-exists \
  && php bin/console doctrine:database:create --env=test \
  && php bin/console doctrine:migrations:migrate --env=test --no-interaction'
```

`make test` / `make ci` теперь мигрируют тестовую БД сами (`backend_test_db` в `scripts/ci.sh`).

## Покрытие (последний шаг перед PR)

Контура два, подробности — в скилле `check-coverage`:

```bash
# frontend: гейт + отчёт (пороги в frontend/coverage-thresholds.json)
cd frontend && npm run test:coverage && node scripts/coverage-report.mjs

# backend: Xdebug в контейнере, PHPUnit 12
docker compose exec -T php sh -lc 'XDEBUG_MODE=coverage vendor/bin/phpunit \
  --coverage-filter src/Ibs/Context/<Context> --coverage-text --colors=never'
```

Цель — 100% по изменённым файлам; в PR — строка `покрытие (изменённые файлы): …; непокрыто: …`.
