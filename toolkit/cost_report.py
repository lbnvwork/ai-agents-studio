#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cost_report.py — стоимость/токены Cline-сессий по агенту и cwd (PLAN-001 Фаза 0.2, прототип).

Читает ~/.cline/data/db/sessions.db (таблица sessions) + metadata_json
(totalCost, tokensIn/Out). Секретов не печатает. Запуск:
  python3 Служебное/cost_report.py [--limit N]
"""
import argparse
import json
import sqlite3
import collections

DB = "/home/max/.cline/data/db/sessions.db"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="только последние N сессий (0 = все)")
    a = ap.parse_args()

    con = sqlite3.connect(DB)
    q = ("SELECT session_id, source, status, provider, model, cwd, started_at, "
         "ended_at, metadata_json FROM sessions ORDER BY started_at DESC")
    rows = con.execute(q).fetchall()
    if a.limit:
        rows = rows[:a.limit]

    by_cwd = collections.defaultdict(lambda: [0, 0.0, 0, 0])
    by_status = collections.Counter()
    total_cost = 0.0
    for _sid, _src, status, _prov, _model, cwd, *_rest, meta in rows:
        by_status[status] += 1
        try:
            m = json.loads(meta) if meta else {}
        except Exception:
            m = {}
        cost = float(m.get("totalCost") or 0)
        tin = int(m.get("tokensIn") or 0)
        tout = int(m.get("tokensOut") or 0)
        b = by_cwd[cwd]
        b[0] += 1
        b[1] += cost
        b[2] += tin
        b[3] += tout
        total_cost += cost

    print(f"сессий: {len(rows)}  статусы: {dict(by_status)}  суммарно: ${total_cost:.4f}")
    print(f"{'cwd':<60} {'n':>3} {'$':>10} {'tokIn':>12} {'tokOut':>10}")
    for cwd, (n, cost, tin, tout) in sorted(by_cwd.items(), key=lambda kv: -kv[1][1]):
        print(f"{cwd:<60} {n:>3} {cost:>10.4f} {tin:>12} {tout:>10}")


if __name__ == "__main__":
    main()
