#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Помощь агенту в памятке руководителя: заполнить только СВОИ колонки.

Памятка руководителя — ОДИН общий файл на студию (`MEMO_FILE` профиля, обычно
`/home/max/work/lazurit/docs/Памятки.md`): внутри таблицы по проектам
`## IBS` / `## Iterum` / `## Студия и Янус`. Скрипт НЕ пересобирает таблицы
и НЕ трогает чужие колонки: он находит строку агента (по уникальному коду с
префиксом проекта — `ibs-may`, `iterum-jan`, `studio-nov`; `--agent` пишется
этим кодом, старые короткие коды и алиасы `dec/sysadm/lazurit` ещё понимаются,
но ищут только в СВОЕЙ секции профиля) и меняет только свои ячейки:

    Номер задачи  ·  Что сделал (агент)  ·  Что делает (агент)

Остальное — форматирование, ширина колонок, записи руководителя — сохраняется.

Примеры:
  # взял задачу в работу
  python3 <SCRIPTS_DIR>/memo.py --agent ibs-may --task 5.65 \\
    --doing "правлю twig/twig, composer.lock" --will "прогон make ci"

  # закончил: краткий отчёт в «Сделал», «Делает» очищается
  python3 <SCRIPTS_DIR>/memo.py --agent ibs-may \\
    --done "twig 3.31.1, audit 0, make ci 23/23"

  # ничего не писать — только показать строку и распознанные колонки
  python3 <SCRIPTS_DIR>/memo.py --agent ibs-may --check

Флаги:
  --file PATH   другая памятка (по умолчанию MEMO_FILE профиля)
  --section S   писать только в секцию S (ibs|iterum|studio; по умолчанию MEMO_SECTION профиля)
  --dry-run     показать результат, файл не менять
Коммит не делает.
"""
import argparse
import fcntl
import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project as proj  # noqa: E402

P, ARGV = proj.split_argv(sys.argv[1:], os.path.dirname(os.path.abspath(__file__)))
LOCAL_DOCS = proj.docs_root(__file__)
CANON = LOCAL_DOCS if LOCAL_DOCS and os.path.isdir(LOCAL_DOCS) else (P.docs if P.docs and os.path.isdir(P.docs) else LOCAL_DOCS)
MEMO_FILE = (P.data.get('MEMO_FILE') or '').strip()


def memo_path():
    """Путь к памятке руководителя. Единая для всех проектов — лежит выше
    (`lazurit/docs/Памятки.md`), на старом месте в IBS-доках — симлинк на неё.

    Если в профиле не указан MEMO_FILE — искать каноничный файл наверху,
    иначе каждая дорожка правит свою копию (и плодит файлы, как Дуся).
    """
    if MEMO_FILE:
        return os.path.realpath(MEMO_FILE) if os.path.isabs(MEMO_FILE) else os.path.join(CANON, MEMO_FILE)
    for alt in ('/home/max/work/lazurit/docs/Памятки.md',
                '/home/max/work/lazurit/projects/ibs/ibs-docs/09-Служебное/Памятки.md',
                '/home/max/work/lazurit/projects/ibs/agents/ibs-pm-jan/docs/09-Служебное/Памятки.md'):
        if os.path.exists(alt):
            return os.path.realpath(alt)
    return os.path.join(CANON, '09-Служебное/Памятки.md')


DEFAULT_MEMO = memo_path()
EMPTY = '-'


def split_parts(line):
    """Разбить строку таблицы по `|`, не трогая экранированные `\\|`.

    Сканирование посимвольно: `\\|` — не разделитель и не пара `\\\\` + разделитель,
    поэтому вставка значения с экранированным пайпом не двигает соседние колонки.
    """
    parts, buf, i = [], '', 0
    while i < len(line):
        ch = line[i]
        if ch == '\\' and i + 1 < len(line) and line[i + 1] == '|':
            buf += '\\|'
            i += 2
            continue
        if ch == '|':
            parts.append(buf)
            buf = ''
        else:
            buf += ch
        i += 1
    parts.append(buf)
    return parts


def cell_value(part):
    return part.strip()


def norm(text):
    """Имя для сравнения: без ё, регистра и лишних пробелов."""
    s = (text or '').replace('ё', 'е').replace('Ё', 'Е')
    return re.sub(r'\s+', ' ', s).strip().lower()


def is_sep(parts):
    cells = [c.strip() for c in parts if c.strip()]
    return bool(cells) and all(re.match(r'^:?-+:?$', c) for c in cells)


def set_cell(part, value):
    """Заменить значение ячейки, сохранив ширину колонки и отступы.

    `|` внутри значения обязан экранироваться как `\\\\|` — иначе таблица
    рвётся на лишние колонки (инцидент Э́йпа, 14.12.2026). Ширина не урезается ниже
    исходной ячейки, чтобы не ломать выравнивание Obsidian.
    """
    value = value.replace('\\', '\\\\').replace('|', '\\|').replace('\n', '<br>')
    if not part.strip():
        width = len(part)
        return ' ' + value + ' ' * max(0, width - len(value) - 1)
    lead = part[:len(part) - len(part.lstrip(' '))]
    width = len(part)
    pad = width - len(lead) - len(value)
    return lead + value + ' ' * (pad if pad > 0 else 1)


def columns(header_parts):
    """Индексы колонок агента: task / done / doing (по заголовкам таблицы)."""
    idx = {}
    for i, part in enumerate(header_parts):
        if i == 0 or not part.strip():
            continue
        h = part.strip().lower()
        if 'задач' in h and 'task' not in idx:
            idx['task'] = i
        elif 'сделал' in h and 'руковод' not in h and 'done' not in idx:
            idx['done'] = i
        elif 'будет' in h and 'делать' in h and 'руковод' not in h and 'will' not in idx:
            idx['will'] = i
        elif (('делает' in h) or ('делаю' in h)) and 'будет' not in h \
                and 'руковод' not in h and 'doing' not in idx:
            idx['doing'] = i
        elif h.strip('| ') in ('код', 'code') or h.startswith('код'):
            idx['code'] = i
        elif h.strip('| ') == 'имя' or h.startswith('имя'):
            idx['name'] = i
    return idx


# Секции мульти-Памятки: заголовок ## -> ключ секции профиля (MEMO_SECTION).
# Таблица принадлежит ближайшему заголовку СВОЕЙ секции сверху; чужие секции
# скрипт не трогает (даже если код/имя там совпали).
SECTION_KEYS = (
    ('## Студия', 'studio'),
    ('## IBS', 'ibs'),
    ('## Iterum', 'iterum'),
)


def section_of(line):
    s = line.strip()
    for head, key in SECTION_KEYS:
        if s.startswith(head):
            return key
    return None


def find_headers(lines, want_section=None):
    """Все таблицы памятки: [(head_n, header_parts, idx, section)].

    Секция таблицы — ближайший заголовок `## IBS/Iterum/Студия` сверху
    (None — таблица до первой секции, легаси).
    """
    out, cur = [], None
    for n, line in enumerate(lines):
        sec = section_of(line)
        if sec is not None:
            cur = sec
            continue
        if want_section and cur != want_section:
            continue
        if not line.strip().startswith('|'):
            continue
        parts = split_parts(line)
        idx = columns(parts)
        if 'name' in idx and 'task' in idx:
            out.append((n, parts, idx, cur))
    return out


def find_header(lines):
    """Первая таблица (легаси: launch.py собирает все через find_headers)."""
    heads = find_headers(lines)
    if heads:
        return heads[0][0], heads[0][1], heads[0][2]
    return None, None, None


def row_code(parts, idx):
    cell = parts[idx['name']] if idx.get('name') and idx['name'] < len(parts) else ''
    m = re.search(r'\(([A-Za-z][A-Za-z0-9_-]{1,20})\)', cell)
    if m:
        return m.group(1).lower()
    for part in parts:
        m = re.search(r'\(([A-Za-z][A-Za-z0-9_-]{1,20})\)', part)
        if m:
            return m.group(1).lower()
    return ''


def read(path):
    return io.open(path, encoding='utf-8').read()


def write_atomic(path, text):
    # На старом месте памятки — симлинк на канон наверху; rename на путь-симлинк
    # заменил бы сам симлинк обычным файлом (развилка!). Пишем всегда в цель.
    path = os.path.realpath(path)
    folder = os.path.dirname(path) or '.'
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.memo-', suffix='.tmp')
    with io.open(fd, 'w', encoding='utf-8') as fh:
        fh.write(text)
    os.replace(tmp, path)


def _table_rows(lines, head_n):
    """Строки одной таблицы: от заголовка до пустой строки / следующего ##."""
    rows = []
    for n in range(head_n + 1, len(lines)):
        line = lines[n]
        if not line.strip() or section_of(line) is not None:
            break
        if not line.strip().startswith('|'):
            continue
        parts = split_parts(line)
        if is_sep(parts):
            continue
        rows.append((n, parts))
    return rows


def find_row(lines, head_n, idx, want, names):
    # Легаси-алиасы + уникальные коды с префиксом (полные имена приоритетнее коротких)
    rows = _table_rows(lines, head_n)
    alias = {'lazurit': 'studio-asst', 'sysadm': 'studio-dus', 'dec': 'studio-des',
             'asst': 'studio-asst', 'dus': 'studio-dus', 'des': 'studio-des',
             'nov': 'studio-nov', 'aug': 'studio-aug', 'sep': 'studio-sep'}
    want_c = alias.get(want, want)
    i = idx.get('code')
    if i is not None:
        for n, parts in rows:
            # код в своей колонке ИЛИ последней непустой (строки разной ширины)
            cells = [cell_value(c).lower() for c in parts]
            cand = [cells[i]] if i < len(cells) else []
            last = [c for c in cells if c]
            if last:
                cand.append(last[-1])
            if any(alias.get(c, c) == want_c for c in cand):
                return n, parts
    # Код может стоять не в той колонке (строки разной ширины после миграции):
    # опознаём по коду в скобках и по имени, без зависимости от позиции.
    for n, parts in rows:
        if alias.get(row_code(parts, idx), row_code(parts, idx)) == want_c:
            return n, parts
    i = idx.get('name')
    if i is not None and names:
        for n, parts in rows:
            name = norm(re.sub(r'\([^)]*\)', '', cell_value(parts[i]))) if i < len(parts) else ''
            if name and name in names:
                return n, parts
    return None, None


def add_code(a):
    lines = read(a.file).split('\n')
    heads = find_headers(lines, a.section)
    if not heads:
        raise SystemExit('не нашёл таблицу в %s (секция %s)' % (a.file, a.section or 'любая'))
    if all('code' in idx for _n, _p, idx, _s in heads):
        print('Колонка «Код» уже есть — ничего не меняю.')
        return 0
    head_n, head_parts, idx = heads[0][0], heads[0][1], heads[0][2]
    overrides = {}
    for item in (a.codes or '').split(','):
        if '=' in item:
            k, v = item.split('=', 1)
            overrides[norm(k)] = v.strip().lower()
    name_i = idx.get('name')
    out, filled, empty = [], [], []
    for n, line in enumerate(lines):
        if n < head_n or not line.strip().startswith('|'):
            out.append(line)
            continue
        parts = split_parts(line)
        if n == head_n:
            parts.insert(-1, ' Код ')
            out.append('|'.join(parts))
            continue
        if is_sep(parts):
            parts.insert(-1, ' :---: ')
            out.append('|'.join(parts))
            continue
        name, code = '', ''
        if name_i is not None and name_i < len(parts):
            raw = cell_value(parts[name_i])
            name = re.sub(r'\([^)]*\)', '', raw).strip()
            m = re.search(r'\(([A-Za-z][A-Za-z0-9_-]{1,20})\)', raw)
            if m:
                code = m.group(1).lower()
        code = overrides.get(norm(name), code)
        if not code:
            for x in P.agents:
                if norm(x['short']) == norm(name):
                    code = x['code']
                    break
        parts.insert(-1, ' %s ' % (code or '-'))
        if code:
            filled.append('%s=%s' % (name or '?', code))
        else:
            empty.append(name or '?')
        out.append('|'.join(parts))
    write_atomic(a.file, '\n'.join(out))
    print('OK: колонка «Код» добавлена в %s' % a.file)
    print('  коды: %s' % (', '.join(filled) if filled else '—'))
    if empty:
        print('  без кода (впиши руками): %s' % ', '.join(empty))
    return 0


def main():
    ap = argparse.ArgumentParser(description='Колонки агента в памятке руководителя')
    ap.add_argument('--agent', help='уникальный код агента с префиксом проекта (ibs-may, iterum-jan, studio-nov)')
    ap.add_argument('--name', help='имя агента в таблице (если код другой)')
    ap.add_argument('--task', help='номер задачи, над которой работаешь')
    ap.add_argument('--doing', help='что делаешь сейчас (одна строка)')
    ap.add_argument('--will', help='что будешь делать дальше (следующий шаг)')
    ap.add_argument('--done', help='краткий отчёт о шаге; «Делает» очищается')
    ap.add_argument('--file', default=DEFAULT_MEMO, help='путь к памятке')
    ap.add_argument('--check', action='store_true', help='только показать строку')
    ap.add_argument('--dry-run', action='store_true', help='показать результат, не писать')
    ap.add_argument('--add-code', action='store_true', help='разово добавить колонку «Код»')
    ap.add_argument('--codes', help='для --add-code: «Янус=studio-asst,Дуся=studio-dus»')
    ap.add_argument('--section', default=(P.memo_section or None), help='секция Памятки: ibs|iterum|studio (по умолчанию MEMO_SECTION профиля)')
    a = ap.parse_args(ARGV)

    # Два агента могут писать одновременно: read-modify-write под общим lock.
    lock = open(os.path.join(tempfile.gettempdir(), 'ibs-memo.lock'), 'w')
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        return _run(a)
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def _run(a):
    if not os.path.exists(a.file):
        raise SystemExit('нет файла: %s' % a.file)
    if a.add_code:
        return add_code(a)
    if not a.agent:
        raise SystemExit('нужен --agent')

    lines = read(a.file).split('\n')
    heads = find_headers(lines, a.section)
    if not heads:
        raise SystemExit('не нашёл таблицу с колонками «Имя» и «Номер задачи» в %s '
                         '(секция %s; проверь ## IBS / ## Iterum / ## Студия и Янус)'
                         % (a.file, a.section or 'любая'))

    want = a.agent.lower()
    names = set()
    if a.name:
        names.add(norm(a.name))
    agent = P.agent_by_code(want)
    if agent and agent.get('short'):
        names.add(norm(agent['short']))

    # Ищем по всем таблицам СВОЕЙ секции (чужие секции — другой проект).
    row_n = parts = head_n = head_parts = idx = None
    for h_n, h_parts, h_idx, _sec in heads:
        r_n, r_parts = find_row(lines, h_n, h_idx, want, names)
        if r_n is not None:
            row_n, parts, head_n, head_parts, idx = r_n, r_parts, h_n, h_parts, h_idx
            break
    if row_n is None:
        rows = []
        for h_n, _hp, h_idx, _sec in heads:
            i = h_idx.get('name')
            for n, p in _table_rows(lines, h_n):
                if i is not None and i < len(p) and cell_value(p[i]):
                    rows.append(cell_value(p[i]))
        raise SystemExit('в памятке нет строки агента %s (секция %s). Строки:\n  %s\n'
                         'Проверь уникальный код с префиксом проекта (--agent ibs-may / '
                         'iterum-jan / studio-nov) или --name «Имя».' % (
                             a.agent, a.section or 'любая', '\n  '.join(rows[:25])))

    if a.check:
        print('Файл:   %s' % a.file)
        print('Секция: %s' % (a.section or 'любая'))
        print('Строка: %d' % (row_n + 1))
        for key in ('task', 'done', 'doing', 'will'):
            i = idx.get(key)
            print('  %-6s колонка %s: %s' % (
                key, i, cell_value(parts[i]) if i is not None and i < len(parts) else '— нет колонки —'))
        return 0

    if not (a.task or a.doing or a.will or a.done):
        raise SystemExit('нечего писать: укажи --task, --doing, --will и/или --done')

    # Нельзя паддить короткую строку в конец: индексы уедут, код окажется не в своей колонке.
    # Короткая строка — отказ с диагностикой, таблицу правит человек (обычно Obsidian).
    width = len(head_parts)
    if len(parts) != width:
        raise SystemExit('ОТКАЗ записи: строка агента уже развалилась '
                         '(%d/%d колонок). Почини таблицу руками (добавь недостающие |), файл не изменён.' % (
                             len(parts), width))
    changes = []
    if a.task is not None and 'task' in idx:
        parts[idx['task']] = set_cell(parts[idx['task']], a.task)
        changes.append('задача = %s' % a.task)
    if a.done is not None and 'done' in idx:
        parts[idx['done']] = set_cell(parts[idx['done']], a.done)
        changes.append('сделал = %s' % a.done)
        if 'doing' in idx:
            parts[idx['doing']] = set_cell(parts[idx['doing']], EMPTY)
            changes.append('делает очищено')
    if a.doing is not None and 'doing' in idx:
        parts[idx['doing']] = set_cell(parts[idx['doing']], a.doing)
        changes.append('делает = %s' % a.doing)
    if a.will is not None and 'will' in idx:
        parts[idx['will']] = set_cell(parts[idx['will']], a.will)
        changes.append('будет делать = %s' % a.will)
    new_line = '|'.join(parts)
    # Самопроверка: после записи строка обязана разбираться в ту же ширину,
    # что и заголовок, а код агента — остаться в своей колонке. Иначе файл не трогаем.
    code_before = cell_value(parts[idx['code']]) if idx.get('code') is not None else ''
    name_before = cell_value(parts[idx['name']]) if idx.get('name') is not None else ''
    check_parts = split_parts(new_line)
    if len(check_parts) != width:
        raise SystemExit('ОТКАЗ записи: строка развалилась (%d/%d колонок). Файл не изменён.' % (
            len(check_parts), width))
    code_after = cell_value(check_parts[idx['code']]) if idx.get('code') is not None and idx['code'] < len(check_parts) else ''
    name_after = cell_value(check_parts[idx['name']]) if idx.get('name') is not None and idx['name'] < len(check_parts) else ''
    if code_before != code_after:
        raise SystemExit('ОТКАЗ записи: код агента сдвинулся из своей колонки. Файл не изменён.')
    if name_before != name_after:
        raise SystemExit('ОТКАЗ записи: имя агента сдвинулось из своей колонки. Файл не изменён.')
    if new_line == lines[row_n]:
        print('Без изменений: строка %s уже такая' % a.agent)
        return 0
    if a.dry_run:
        print('Строка %d станет:' % (row_n + 1))
        print(new_line)
        return 0
    lines[row_n] = new_line
    write_atomic(a.file, '\n'.join(lines))
    print('OK %s: %s' % (a.agent, '; '.join(changes)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
