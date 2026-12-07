#!/usr/bin/env python3
"""STEP 3 - build the download cohort for a job: pick studies, drop what is already on disk, find each study's
OCI path and storage tier.  Read-only (no download, no restore).

  python3 -I prep.py <name> --source latest --label POS [--since 2024-01-01] [--limit 500]
  python3 -I prep.py <name> --source missed_overcalled --kind MISSED,OVERCALLED --tier A
  python3 -I prep.py <name> --source /path/any.csv            # any CSV with study_id (+ study_iuid)

Writes jobs/<name>/cohort.csv  (study_id, study_iuid, report_mod_study, date, existing_path, study_path, tier, kind, tier_ab)
tier = InfrequentAccess/- or Standard/-  -> can download now
       Archive/Archived                  -> needs restore.py (5C unarchive) first; studies before 2023-11-15 never restore
       Archive/Restored                  -> restored, can download now
       no_path / no_objects              -> not in OCI
       existing                          -> already on disk (skipped)
"""
import argparse, collections, json, os, sys
import concurrent.futures as futures
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import JOBS, api_path, log, oci_list, oci_state, postgres_paths, read_csv, write_csv
from check_existing import build_index, lookup, where

NO_RESTORE_BEFORE = '2023-11-15'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('name')
    ap.add_argument('--source', default='latest', help='latest | missed_overcalled | <csv path>')
    ap.add_argument('--label', default='', help='latest.csv label filter, e.g. POS or POS,NEG')
    ap.add_argument('--kind', default='', help='missed_overcalled kind filter, e.g. MISSED,OVERCALLED')
    ap.add_argument('--tier', default='', help='A or B (missed_overcalled)')
    ap.add_argument('--since', default='', help='report date >= YYYY-MM-DD')
    ap.add_argument('--until', default='', help='report date <= YYYY-MM-DD')
    ap.add_argument('--types', default='', help='keep only these study types (";"-separated)')
    ap.add_argument('--limit', type=int, default=0, help='newest N studies only')
    a = ap.parse_args()
    d = os.path.join(JOBS, a.name)
    os.makedirs(d, exist_ok=True)

    src = os.path.join(d, a.source + '.csv') if a.source in ('latest', 'missed_overcalled') else a.source
    rows = read_csv(src)
    date_of = lambda r: (r.get('report_date') or r.get('last_date') or r.get('first_date') or r.get('date') or '')[:10]
    if a.label:
        rows = [r for r in rows if r.get('label') in a.label.split(',')]
    if a.kind:
        rows = [r for r in rows if r.get('kind') in a.kind.split(',')]
    if a.tier:
        rows = [r for r in rows if (r.get('tier') or '').startswith(a.tier)]
    if a.since:
        rows = [r for r in rows if date_of(r) >= a.since]
    if a.until:
        rows = [r for r in rows if date_of(r) <= a.until]
    if a.types:
        rows = [r for r in rows if r.get('report_mod_study') in a.types.split(';')]
    rows.sort(key=date_of, reverse=True)
    if a.limit:
        rows = rows[:a.limit]
    seen, jobs = set(), []
    for r in rows:
        if r['study_id'] in seen:
            continue
        seen.add(r['study_id'])
        jobs.append(dict(study_id=r['study_id'], study_iuid=r.get('study_iuid', ''), report_mod_study=r.get('report_mod_study', ''),
                         date=date_of(r), label=r.get('label', ''), kind=r.get('kind', ''), tier_ab=r.get('tier', ''),
                         existing_path='', study_path='', tier=''))
    log(f'{len(jobs)} studies selected from {src}')

    idx = lookup(build_index())
    for j in jobs:
        j['existing_path'] = where(idx, j['study_id'], j['study_iuid'])
        if j['existing_path']:
            j['tier'] = 'existing'
    todo = [j for j in jobs if not j['existing_path']]
    log(f'{len(jobs) - len(todo)} already on disk (/raid/data or MRI_BRAIN) -> skipped; {len(todo)} to locate in OCI')

    try:
        pg = postgres_paths([j['study_id'] for j in todo])
    except Exception as e:
        log(f'postgres lookup failed ({e}); using the 5C path API only')
        pg = {}
    for j in todo:
        p, iuid = pg.get(j['study_id'], ('', None))
        j['study_path'] = p
        j['study_iuid'] = j['study_iuid'] or (iuid or '')

    def path_api(j):
        try:
            j['study_path'] = api_path(j['study_iuid'])
        except Exception:
            pass
    need = [j for j in todo if not j['study_path'] and j['study_iuid']]
    with futures.ThreadPoolExecutor(32) as ex:
        list(ex.map(path_api, need))

    def probe(j):
        if not j['study_path']:
            j['tier'] = 'no_path'
            return
        try:
            objs = oci_list(j['study_path'], limit=1)
            if not objs:
                j['tier'] = 'no_objects'
                return
            t, s = oci_state(objs[0][0])
            j['tier'] = f'{t}/{s or "-"}'
        except Exception as e:
            j['tier'] = 'error:' + str(e)[:60]
    with futures.ThreadPoolExecutor(64) as ex:
        list(ex.map(probe, todo))

    write_csv(os.path.join(d, 'cohort.csv'), jobs)
    c = collections.Counter(j['tier'] for j in jobs)
    old = collections.Counter(j['tier'] for j in jobs if j['date'] and j['date'] < NO_RESTORE_BEFORE)
    log(f'-> {d}/cohort.csv')
    for t, n in c.most_common():
        print(f'   {t:28s} {n:6d}' + (f'   (before {NO_RESTORE_BEFORE}: {old[t]})' if old[t] else ''))
    arch = [j for j in jobs if j['tier'] == 'Archive/Archived' and j['date'] >= NO_RESTORE_BEFORE]
    print(f'\n   downloadable now: {sum(1 for j in jobs if is_ready(j["tier"]))}'
          f' | restorable (archived, >= {NO_RESTORE_BEFORE}): {len(arch)}  -> python3 -I restore.py {a.name} --send  (ask first for big batches)')


def is_ready(tier):
    return bool(tier) and tier not in ('existing', 'no_path', 'no_objects') and not tier.startswith('error') \
        and not tier.endswith('/Archived') and not tier.endswith('/Restoring')


if __name__ == '__main__':
    main()
