#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Передача задачи агентом: смена статуса статьи + Канбан и витрины.

Запуск из docs любого агента проекта:
  python3 09-Служебное/Скрипты/handoff.py \
    --agent may --task 5.65 --to review --awaiting Лид \
    --done "twig/twig 3.31.1, audit 0"

Что делает:
  1. проверяет переход и WIP=1;
  2. обновляет status/awaiting/updated/assignee в статье задачи;
  3. пишет событие в канал агента (comment_stamp.py);
  4. пересобирает Канбан и витрины (--no-refresh отключает);
  5. запускает check_meta.py.
Свои колонки в памятке руководителя заполняются отдельно — `memo.py`.
Коммит не делает.
"""
import argparse
import datetime
import fcntl
import io
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project as proj  # noqa: E402

P, ARGV = proj.split_argv(sys.argv[1:], os.path.dirname(os.path.abspath(__file__)))
LOCAL_DOCS = proj.docs_root(__file__)
CANON = LOCAL_DOCS if LOCAL_DOCS and os.path.isdir(LOCAL_DOCS) else (P.docs if P.docs and os.path.isdir(P.docs) else LOCAL_DOCS)
TOOLS = os.path.join(proj.section_dir(CANON, 'Служебное'), 'Скрипты')
TASKS_DIR = os.path.join(proj.section_dir(CANON, 'Задачи'), 'Спринты')

TRANSITIONS = {
    'spec': {'planned', 'ready', 'cancelled'},
    'planned': {'ready', 'blocked', 'cancelled'},
    'ready': {'in_progress', 'blocked', 'cancelled'},
    'in_progress': {'review', 'blocked', 'cancelled'},
    'review': {'testing', 'in_progress', 'blocked', 'cancelled'},
    'testing': {'deploy', 'in_progress', 'blocked', 'cancelled'},
    'deploy': {'done', 'testing', 'blocked', 'cancelled'},
    'blocked': {'planned', 'ready', 'in_progress', 'review', 'testing', 'deploy', 'cancelled'},
    'done': set(),
    'cancelled': set(),
}


def read(path):
    return io.open(path, encoding='utf-8').read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    io.open(path, 'w', encoding='utf-8').write(text)


def frontmatter(path):
    text = read(path)
    m = re.match(r'^---\n(.*?)\n---', text, re.S)
    fm = {}
    for line in (m.group(1).split('\n') if m else []):
        mm = re.match(r'^([a-z_]+):\s*(.*)$', line)
        if mm:
            fm[mm.group(1)] = mm.group(2).strip().strip('"')
    return fm


def set_fields(text, changes):
    m = re.match(r'^---\n(.*?)\n---', text, re.S)
    if not m:
        raise SystemExit('нет frontmatter')
    lines = m.group(1).split('\n')
    for key, value in changes.items():
        found = False
        for i, line in enumerate(lines):
            if re.match(r'^%s:' % re.escape(key), line):
                lines[i] = '%s: %s' % (key, value)
                found = True
                break
        if not found:
            lines.append('%s: %s' % (key, value))
    return '---\n' + '\n'.join(lines) + '\n---' + text[m.end():]


def find_task(code):
    for base, dirs, files in os.walk(TASKS_DIR):
        if 'Архив' in base:
            continue
        for name in sorted(files):
            if not name.endswith('.md'):
                continue
            path = os.path.join(base, name)
            if frontmatter(path).get('code') == code:
                return path
    raise SystemExit('задача %s не найдена в %s' % (code, TASKS_DIR))


def active_task_statuses(agent_dir, own_code):
    out = []
    for base, dirs, files in os.walk(TASKS_DIR):
        if 'Архив' in base:
            continue
        for name in files:
            if not name.endswith('.md'):
                continue
            p = os.path.join(base, name)
            fm = frontmatter(p)
            if (fm.get('status') == 'in_progress' and fm.get('assignee') == agent_dir
                    and fm.get('code') != own_code):
                out.append(fm.get('code', name))
    return out


def run_cmd(*args):
    cmd = [sys.executable, os.path.join(TOOLS, args[0])] + list(args[1:])
    r = subprocess.run(cmd, cwd=CANON, text=True, capture_output=True)
    if r.returncode:
        print(r.stdout[-1000:])
        print(r.stderr[-1000:])
        raise SystemExit('ошибка: %s' % ' '.join(args))


def refresh():
    run_cmd('kanban_sync.py', '--write')
    run_cmd('sprint_plan.py', '--write')
    run_cmd('check_meta.py')


def main():
    ap = argparse.ArgumentParser(description='Передача задачи: смена статуса и Канбан')
    ap.add_argument('--agent', required=True, help='код агента (may, apr, jan, ...)')
    ap.add_argument('--task', required=True, help='код задачи (5.65)')
    ap.add_argument('--to', required=True, choices=sorted(TRANSITIONS), help='новый статус')
    ap.add_argument('--awaiting', help='кто держит мяч (Лид, Тест, DevOps, ...)')
    ap.add_argument('--done', default='—', help='что сделано (одна строка, в канал)')
    ap.add_argument('--no-refresh', action='store_true', help='не пересобирать Канбан/витрины')
    ap.add_argument('--dry-run', action='store_true', help='только показать, не писать')
    a = ap.parse_args(ARGV)

    agent = P.agent_by_code(a.agent)
    if not agent:
        raise SystemExit('агент %s не найден в профиле %s (памятку ведёт memo.py)' % (
            a.agent, P.name))
    task_path = find_task(a.task)
    cur = frontmatter(task_path).get('status', '')
    if a.to not in TRANSITIONS.get(cur, set()):
        raise SystemExit('недопустимый переход %s: %s → %s (разрешено: %s)' % (
            a.task, cur, a.to, ', '.join(sorted(TRANSITIONS.get(cur, set())))))
    awaiting = a.awaiting or ('—' if a.to in ('done', 'cancelled') else '')
    if not awaiting:
        raise SystemExit('для %s нужен --awaiting' % a.to)
    if awaiting != '—' and awaiting not in P.awaiting:
        raise SystemExit('awaiting=%r нет в словаре профиля' % awaiting)
    if a.to == 'in_progress':
        busy = active_task_statuses(agent['dir'], a.task)
        if busy:
            raise SystemExit('WIP=1: у %s уже in_progress: %s' % (agent['short'], ', '.join(busy)))
    # Гейты ролей: очередь запускает Лид/РП, закрывает РП (или руководитель).
    if a.to == 'ready' and agent['lane'] not in ('lead', 'pm'):
        raise SystemExit('planned → ready делает Лид или РП (у %s дорожка %s)' % (
            agent['short'], agent['lane']))
    if a.to == 'done' and agent['lane'] != 'pm' and agent['code'] != P.owner_code:
        raise SystemExit('done закрывает РП или руководитель (у %s дорожка %s)' % (
            agent['short'], agent['lane']))

    changes = {'status': a.to, 'awaiting': awaiting,
               'updated': datetime.datetime.now().strftime('%Y-%m-%d')}
    if a.to == 'in_progress':
        changes['assignee'] = agent['dir']
    if a.dry_run:
        print('TASK   %s' % task_path)
        print('CHANGES %s' % changes)
        return 0

    lock = open(os.path.join(tempfile.gettempdir(), 'ibs-handoff.lock'), 'w')
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        write(task_path, set_fields(read(task_path), changes))
        cs = os.path.join(TOOLS, 'comment_stamp.py')
        r = subprocess.run([sys.executable, cs, '--agent', a.agent, '--type', 'статус',
                            '--file', task_path, '--write',
                            '%s → %s; %s' % (a.task, a.to, a.done)],
                           cwd=CANON, text=True, capture_output=True)
        if r.returncode:
            print(r.stdout[-800:]); print(r.stderr[-800:])
            raise SystemExit('comment_stamp не сработал')
        if not a.no_refresh:
            refresh()
        print('OK %s: %s → %s' % (a.task, cur, a.to))
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


if __name__ == '__main__':
    main()
