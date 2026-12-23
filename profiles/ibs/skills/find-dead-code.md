---
name: find-dead-code
description: "Поиск мёртвого кода в ibs (веб-стек: PHP/Symfony + Vue). Команды поиска и состояние анализаторов."
---

# Find-dead-code (ibs): команды и инструменты

Общее правило и порядок — в скилле ядра (`find-dead-code`). Здесь — как это делается в ibs.

## Сбор кандидатов из дифа
```bash
git diff develop...HEAD --name-only                      # файлы задачи
git diff develop...HEAD -U0 | grep -E '^\+\s*(export\s+)?(final\s+|abstract\s+)?(class|interface|trait|enum|function|const|public function|private function|protected function)'
```
Фронт: имена новых компонентов/хелперов (`export const|export function|export class|defineProps|`).

## Поиск использований вне тестов
```bash
# PHP: класс/метод живёт вне tests?
grep -rn --include='*.php' 'ИмяСимвола' api/src api/config api/migrations api/bin | grep -v '/tests/'
grep -rn --include='*.php' '->имяМетода(' api/src api/config | grep -v '/tests/'
grep -rn --include='*.php' 'ИмяСимвола' api | grep -v '/tests/' | grep -v '/vendor/'

# JS/Vue: экспорт/функция/компонент вне спецификаций
grep -rn --include='*.js' --include='*.vue' --include='*.html' 'имяЭкспорта' frontend/src | grep -v '\.spec\.js'
```

## Состояние анализаторов в ibs
- **PHP:** `phpstan analyse` (level max, `phpstan-symfony`) ловит часть unused (private-методы/свойства). Расширения для unused **public** (`tomasvotruba/unused-public`) в проекте **нет** — публичные методы, живущие только для тестов, проверяются вручную по шагам 1–4.
- **JS/Vue:** `eslint`/`knip`/`depcheck` не заведены — проверка ручная (grep). Заводить ли линтер unused — отдельная задача, решает Лид/руководитель.
- Ускоритель для фронта (одноразовый скрипт, без зависимостей):
  ```bash
  for name in $(grep -rhoE '^export (const|function|class) [A-Za-z0-9_]+' frontend/src | awk '{print $3}' | sort -u); do
    hits=$(grep -rn --include='*.js' --include='*.vue' --include='*.html' "\\b$name\\b" frontend/src | grep -v '\.spec\.js')
    [ -z "$hits" ] && echo "КАНДИДАТ (только вне специй не найден): $name"
  done
  ```

## Пример из проекта
Задача `4.13` — инвариант «нет профильных костылей»: `isBakulevo` в прод-коде = **0** вхождений (единственное — инвариант-тест). Такой код в прод не тянем: символ только для теста — удаляем символ и переписываем тест.
