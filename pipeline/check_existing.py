#!/usr/bin/env python3
"""STEP 2 - which studies do we already have on disk?  (run automatically by prep.py; also usable alone)

Scans the team data folder /raid/data (ct/, mri/, ct_abdomen/, ...) plus EXTRA_ROOTS and records every
study it can recognise:
  * a directory or file named by study_id (e.g. ct/thorax/10000008/, ct_abdomen/ct/8948681.nii.gz)
  * a directory named by study_iuid (e.g. ct/kidney_cysts_tumor/1.2.156...)
  * manifest*.csv rows with a study_id/study_iuid column AND a status meaning downloaded (ok/done/downloaded/uploaded)
It stops descending once it hits a study folder, so it does not walk millions of DICOMs.
xray/ is skipped (files are named by hashes, not study ids).

  python3 -I check_existing.py                    # rebuild index/existing_index.csv and print counts
  python3 -I check_existing.py ids.csv            # also report which of these study_ids / iuids are already present
"""
import csv, os, re, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA_ROOT, INDEX, log, read_csv, write_csv

EXTRA_ROOTS = ['/raid/karthika/MRI_BRAIN/MRI_DATA']        # older downloads outside /raid/data
SKIP_TOP = {'xray'}
SID = re.compile(r'^(\d{5,9})(?:\.nii\.gz|\.nii|\.zip|\.npz|\.npy|\.h5|__.*)?$')
IUID = re.compile(r'^(\d+(?:\.\d+){4,})(?:\.zip|\.nii\.gz)?$')
OK_STATUS = re.compile(r'^(ok|done|downloaded|uploaded|complete|success|already)', re.I)
MAX_DEPTH = 5


def scan():
    rows = []

    def add(kind, key, path):
        rows.append({'kind': kind, 'key': key, 'path': path})

    def walk(path, depth):
        try:
            entries = list(os.scandir(path))
        except OSError:
            return
        for e in entries:
            m = SID.match(e.name)
            if m:
                if e.is_dir() and not any(True for _ in os.scandir(e.path)):
                    continue                                   # empty folder = nothing downloaded
                add('study_id', m.group(1), e.path)
                continue
            m = IUID.match(e.name)
            if m:
                add('study_iuid', m.group(1), e.path)
                continue
            if e.is_file() and e.name.startswith('manifest') and e.name.endswith('.csv') and 'bak' not in e.name:
                if os.environ.get('DP_IGNORE_MANIFEST') != '1':   # 2026-11-26: opt-out when a manifest lists studies whose folders were deleted
                    manifest(e.path, add)
            elif e.is_dir() and depth < MAX_DEPTH and not e.name.startswith('.'):
                walk(e.path, depth + 1)

    for top in sorted(os.listdir(DATA_ROOT)):
        if top in SKIP_TOP or not os.path.isdir(os.path.join(DATA_ROOT, top)):
            continue
        walk(os.path.join(DATA_ROOT, top), 1)
    for root in EXTRA_ROOTS:
        if os.path.isdir(root):
            for e in os.scandir(root):
                if SID.match(e.name) and os.path.exists(os.path.join(e.path, '.complete')):
                    add('study_id', e.name, e.path)
    return rows


def manifest(path, add):
    try:
        with open(path, newline='') as fh:
            r = csv.DictReader(fh)
            cols = r.fieldnames or []
            if 'study_id' not in cols and 'study_iuid' not in cols:
                return
            has_status = 'status' in cols
            seen = set()
            for row in r:
                if has_status and not OK_STATUS.match(row.get('status') or ''):
                    continue
                k = row.get('study_id') or row.get('study_iuid')
                if k in seen:
                    continue
                seen.add(k)
                if row.get('study_id'):
                    add('study_id', row['study_id'].strip(), path + ' (manifest)')
                if row.get('study_iuid'):
                    add('study_iuid', row['study_iuid'].strip(), path + ' (manifest)')
    except Exception:
        pass


def build_index():
    os.makedirs(INDEX, exist_ok=True)
    rows = scan()
    write_csv(os.path.join(INDEX, 'existing_index.csv'), rows, ['kind', 'key', 'path'])
    return rows


def lookup(rows=None):
    """-> {'study_id': {id: path}, 'study_iuid': {iuid: path}} (folders win over manifest rows)."""
    rows = rows if rows is not None else build_index()
    idx = {'study_id': {}, 'study_iuid': {}}
    for r in sorted(rows, key=lambda r: '(manifest)' in r['path']):
        idx[r['kind']].setdefault(r['key'], r['path'])
    return idx


def where(idx, study_id, iuid):
    return idx['study_id'].get(str(study_id)) or (idx['study_iuid'].get(iuid) if iuid else None) or ''


if __name__ == '__main__':
    rows = build_index()
    idx = lookup(rows)
    by_top = collections.Counter(r['path'].replace(DATA_ROOT + '/', '').split('/')[0] if r['path'].startswith(DATA_ROOT)
                                 else r['path'].split('/')[3] for r in rows)
    log(f"index: {len(idx['study_id'])} study_ids, {len(idx['study_iuid'])} iuids  -> {INDEX}/existing_index.csv")
    for k, v in by_top.most_common():
        print(f'   {v:7d}  {k}')
    if len(sys.argv) > 1:
        src = read_csv(sys.argv[1])
        hit = [(r.get('study_id'), where(idx, r.get('study_id'), r.get('study_iuid'))) for r in src]
        have = [h for h in hit if h[1]]
        log(f'{sys.argv[1]}: {len(have)}/{len(src)} already on disk')
        for sid, p in have[:20]:
            print(f'   {sid}  {p}')
