#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Готовые промты запуска агентов — по строкам памятки руководителя.

Читает общую Памятку руководителя (`MEMO_FILE` профиля / `--file`): таблицы
`## IBS` / `## Iterum` / `## Студия и Янус`. По умолчанию — только СВОЯ секция
профиля (`MEMO_SECTION`: ibs|iterum|studio), `--all-sections` — все проекты.
Печатает для каждого агента блок, который копируется в чат агента: синхронизация,
задача, как вести свои колонки через `memo.py`.

  launch.py                 # только строки, где есть задача или поручение
  launch.py --all           # все строки агентов
  launch.py --agent ibs-may     # один агент (уникальный код с префиксом проекта)
Ничего не пишет. Коммит не делает.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project as proj  # noqa: E402
import memo as memo_mod  # noqa: E402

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
EMPTY = ('-', '—', '')


def pick(header, needles, exclude=()):
    """Индекс колонки по кускам заголовка (без учёта регистра)."""
    for i, part in enumerate(header):
        h = part.strip().lower()
        if not h:
            continue
        if all(n in h for n in needles) and not any(e in h for e in exclude):
            return i
    return None


def rows(path, section=None):
    """[(code, name, task, doing, will, next)] из таблиц памятки (своя секция)."""
    lines = memo_mod.read(path).split('\n')
    heads = memo_mod.find_headers(lines, section)
    if not heads:
        raise SystemExit('не нашёл таблицу в %s (секция %s)' % (path, section or 'любая'))

    def cell(parts, i):
        return memo_mod.cell_value(parts[i]) if i is not None and i < len(parts) else ''

    out = []
    for head_n, header, _idx, _sec in heads:
        i_code = pick(header, ('код',))
        i_name = pick(header, ('имя',))
        i_task = pick(header, ('задач',))
        i_doing = pick(header, ('делает',), exclude=('будет', 'руковод'))
        i_will = pick(header, ('будет', 'делать'))
        i_next = pick(header, ('дальше',))
        for n, parts in memo_mod._table_rows(lines, head_n):
            name_cell = cell(parts, i_name)
            code = cell(parts, i_code).lower()
            if not code:
                m = memo_mod.re.search(r'\(([A-Za-z][A-Za-z0-9_-]{1,20})\)', name_cell)
                code = m.group(1).lower() if m else ''
            if not code:
                continue
            name = memo_mod.re.sub(r'\([^)]*\)', '', name_cell).strip() or code
            out.append((code, name, cell(parts, i_task), cell(parts, i_doing),
                        cell(parts, i_will), cell(parts, i_next)))
    return out

def section_label(code):
    """Секция по префиксу кода: ibs-* / iterum-* / studio-*."""
    for pref, label in (('ibs-', 'IBS'), ('iterum-', 'Iterum'), ('studio-', 'Студия и Янус')):
        if code.startswith(pref):
            return label
    return 'своя секция'


def prompt(code, name, task, doing, will, next_, all_, scripts_dir='09-Служебное/Скрипты'):
    """Текст промта для чата агента."""
    task = '' if task in EMPTY else task
    doing = '' if doing in EMPTY else doing
    instruction = next_ if next_ not in EMPTY else (will if will not in EMPTY else '')
    if not task and not instruction and not all_:
        return None
    tell = task if task else 'уточни задачу у РП'
    out = [
        'Синхронизируйся (скилл sync-env): правила, доска, памятка — должны быть свежими.',
        '',
        'Ты %s (%s).' % (name, code),
    ]
    if task:
        out.append('Задача: %s — %s' % (task, instruction or 'см. постановку в статье'))
    else:
        out.append('Поручение: %s' % (instruction or 'уточни у РП'))
    if doing:
        out.append('Сейчас в памятке у тебя: %s' % doing)
    out += [
        '',
        'Свои колонки в памятке руководителя (%s) веди через memo.py:' % section_label(code),
        '  python3 %s/memo.py --agent %s --task %s --doing "что делаешь"' % (scripts_dir, code, tell),
        '  python3 %s/memo.py --agent %s --done "краткий отчёт"' % (scripts_dir, code),
        'Статусы задачи — handoff.py. Правила — .clinerules (12-handoff.md).',
    ]
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser(description='Промты запуска агентов по памятке руководителя')
    ap.add_argument('--agent', help='только один агент (уникальный код из колонки «Код»)')
    ap.add_argument('--file', default=DEFAULT_MEMO, help='путь к памятке')
    ap.add_argument('--all', action='store_true', help='включая строки без задачи и поручения')
    ap.add_argument('--section', default=(P.memo_section or None), help='секция Памятки (по умолчанию MEMO_SECTION профиля)')
    ap.add_argument('--all-sections', action='store_true', help='все секции (IBS + Iterum + Студия)')
    a = ap.parse_args(ARGV)

    if not os.path.exists(a.file):
        raise SystemExit('нет файла: %s' % a.file)

    section = None if a.all_sections else a.section
    found = rows(a.file, section)
    scripts_dir = P.scripts_dir or '09-Служебное/Скрипты'
    if a.agent:
        found = [r for r in found if r[0] == a.agent.lower()]
        if not found:
            raise SystemExit('нет строки агента %s в %s' % (a.agent, a.file))

    printed = 0
    for code, name, task, doing, will, next_ in found:
        text = prompt(code, name, task, doing, will, next_, a.all, scripts_dir)
        if not text:
            continue
        printed += 1
        print('--- %s (%s) ---' % (name, code))
        print(text)
        print()
    if not printed:
        if a.agent:
            print('У %s сейчас нет задачи или поручения в памятке '
                  '(«Номер задачи», «Что будет делать», «Что дальше» пустые).' % a.agent)
        else:
            print('Нет строк с задачей или поручением: '
                  '«Номер задачи», «Что будет делать», «Что дальше» пустые.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
