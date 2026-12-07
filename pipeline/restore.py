#!/usr/bin/env python3
"""STEP 4 - un-archive (restore) archived studies of a job through the 5C unarchive API.
This only rehydrates the objects in OCI; the download itself is still a direct OCI GET (download.py).

  python3 -I restore.py <name>                 # dry run: how many would be sent
  python3 -I restore.py <name> --send          # send (batches of 100, 30 s apart); studies before 2023-11-15 are skipped
  python3 -I restore.py <name> --send --max 500
  python3 -I restore.py <name> --renudge       # re-send for studies still not downloaded (download.py does this once after 3 h)

Records every send in jobs/<name>/restore.json (download.py uses it to wait for restores / give up after 48 h).
"""
import argparse, json, os, sys, time, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ENV, JOBS, dest_dir, log, read_csv

BATCH, PAUSE = 100, 30
NO_RESTORE_BEFORE = '2023-11-15'


def post(iuids):
    req = urllib.request.Request(ENV['UNARCHIVE_URL'], data=json.dumps({'study_iuids': iuids}).encode(), method='POST',
                                 headers={'Authorization': ENV['UNARCHIVE_TOKEN'], 'Content-Type': 'application/json'})
    try:
        r = urllib.request.urlopen(req, timeout=120)
        return r.status, r.read()[:300].decode(errors='replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300].decode(errors='replace')
    except Exception as e:
        return -1, str(e)[:300]


def send(name, rows, tag):
    rec_path = os.path.join(JOBS, name, 'restore.json')
    rec = json.load(open(rec_path)) if os.path.exists(rec_path) else {'sends': [], 'study_ids': []}
    res = []
    for i in range(0, len(rows), BATCH):
        b = rows[i:i + BATCH]
        code, body = post([r['study_iuid'] for r in b])
        res.append({'batch': i // BATCH + 1, 'n': len(b), 'http': code, 'body': body})
        log(f'{name} {tag} batch {i // BATCH + 1}: {len(b)} studies -> HTTP {code} {body[:160]}')
        if 200 <= code < 300:
            rec['study_ids'] = sorted(set(rec['study_ids']) | {r['study_id'] for r in b})
        if i + BATCH < len(rows):
            time.sleep(PAUSE)
    rec['sends'].append({'tag': tag, 'at': time.time(), 'when': time.strftime('%F %T'), 'n': len(rows), 'batches': res})
    rec.setdefault('first_at', time.time())
    with open(rec_path + '.part', 'w') as fh:
        json.dump(rec, fh, indent=1)
    os.replace(rec_path + '.part', rec_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('name')
    ap.add_argument('--send', action='store_true')
    ap.add_argument('--renudge', action='store_true')
    ap.add_argument('--max', type=int, default=0)
    a = ap.parse_args()
    d = os.path.join(JOBS, a.name)
    rows = read_csv(os.path.join(d, 'cohort.csv'))
    out_dir = dest_dir(a.name)
    done = lambda r: os.path.exists(os.path.join(out_dir, r['study_id'], '.complete'))

    if a.renudge:
        rec = json.load(open(os.path.join(d, 'restore.json')))
        sent = set(rec.get('study_ids', []))
        left = [r for r in rows if r['study_id'] in sent and r['study_iuid'] and not done(r)]
        log(f'{a.name} renudge: {len(left)} studies not downloaded yet')
        if left:
            send(a.name, left, 'renudge')
        return

    arch = [r for r in rows if r['tier'] == 'Archive/Archived' and r['study_iuid']]
    ok = [r for r in arch if r['date'] >= NO_RESTORE_BEFORE]
    if a.max:
        ok = ok[:a.max]
    log(f'{a.name}: {len(arch)} archived; {len(arch) - len([r for r in arch if r["date"] >= NO_RESTORE_BEFORE])} '
        f'are before {NO_RESTORE_BEFORE} (never restore); {len(ok)} to send')
    if not a.send:
        log('dry run - add --send to request the restores')
        return
    send(a.name, ok, 'initial')


if __name__ == '__main__':
    main()
