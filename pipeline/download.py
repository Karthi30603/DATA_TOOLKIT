#!/usr/bin/env python3
"""STEP 5 - download a job's studies straight from OCI secure-dcm (never the 5C download API, never YOTTA).

  python3 -I download.py <name>            # one pass (guard.sh / cron re-runs it until DONE)

Destination: jobs/<name>/job.json "dest", else /raid/data/<modality>/<name>/<study_id>/<series>/<instance>.dcm
Before every pass the /raid/data index is rebuilt, so a study someone else already downloaded is skipped.
Per study: written as .part then renamed; .complete marker + .series_meta.json when every object is on disk.
Archived studies: if restore.py sent a restore, one HEAD per pass checks whether it is back; the restore is
re-sent once after 3 h; after 48 h the study is marked restore_failed. Never-restored archived = needs_restore.
Outputs: jobs/<name>/status.csv, jobs/<name>/series_meta.csv, jobs/<name>/DONE when nothing is pending.
"""
import json, os, subprocess, sys, threading, time
import concurrent.futures as futures
import multiprocessing as mp
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ENV, HERE, JOBS, dest_dir, log, oci_client, oci_list, oci_ns, read_csv, write_csv
from check_existing import build_index, lookup, where
from prep import is_ready

THREADS = int(os.environ.get('DP_THREADS', '8'))   # per-study parallel GETs (override for urgent jobs)
RENUDGE_H, RESTORE_GIVEUP_H = 3, 48
MAX_MISSING_RUNS = 5
META_FIELDS = ['SeriesNumber', 'SeriesDescription', 'ProtocolName', 'SequenceName', 'ScanningSequence', 'Modality',
               'Manufacturer', 'ManufacturerModelName', 'MagneticFieldStrength', 'SliceThickness', 'SpacingBetweenSlices',
               'PixelSpacing', 'Rows', 'Columns', 'RepetitionTime', 'EchoTime', 'KVP', 'ConvolutionKernel',
               'ContrastBolusAgent', 'ImageType', 'StudyDate', 'BodyPartExamined', 'PatientAge', 'PatientSex',
               'NumberOfFrames', 'SeriesInstanceUID']
OUT = None


def init(out):
    global OUT
    OUT = out


def series_meta(sdir, job):
    import pydicom
    rows = []
    for ser in sorted(os.listdir(sdir)):
        sd = os.path.join(sdir, ser)
        if not os.path.isdir(sd):
            continue
        files = sorted(f for f in os.listdir(sd) if f.endswith('.dcm'))
        if not files:
            continue
        row = {'study_id': job['study_id'], 'study_iuid': job['study_iuid'], 'report_mod_study': job['report_mod_study'],
               'date': job['date'], 'series_dir': ser, 'n_files': len(files)}
        try:
            ds = pydicom.dcmread(os.path.join(sd, files[len(files) // 2]), stop_before_pixels=True, force=True)
            for k in META_FIELDS:
                v = getattr(ds.get(k), 'value', ds.get(k))
                row[k] = '\\'.join(map(str, v)) if isinstance(v, (list, tuple, pydicom.multival.MultiValue)) else ('' if v is None else str(v))
        except Exception as e:
            row['meta_error'] = str(e)[:150]
        rows.append(row)
    return rows


def do_study(job):
    """-> (study_id, status, bytes)"""
    import oci
    sid, prefix = job['study_id'], job['study_path']
    sdir = os.path.join(OUT, sid)
    if os.path.exists(os.path.join(sdir, '.complete')):
        return sid, 'done', 0
    if not prefix:
        return sid, 'no_path', 0
    try:
        objs = oci_list(prefix)
    except Exception as e:
        return sid, 'list_error', 0
    if not objs:
        return sid, 'no_objects', 0
    try:
        st = oci_client().head_object(oci_ns(), ENV['OCI_BUCKET'], objs[0][0]).headers.get('archival-state')
        if st in ('Archived', 'Restoring'):
            return sid, 'archived', 0
    except Exception:
        pass
    plen = len(prefix.strip('/').split('/'))
    dst_of = lambda n: os.path.join(sdir, *n.split('/')[plen:]) + '.dcm'
    got, bad, lock = [0], [0], threading.Lock()

    def one(item):
        name, size = item
        dst = dst_of(name)
        if os.path.exists(dst) and (size is None or os.path.getsize(dst) == size):
            return
        for attempt in range(5):
            try:
                resp = oci_client().get_object(oci_ns(), ENV['OCI_BUCKET'], name)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst + '.part', 'wb') as fh:
                    for chunk in resp.data.raw.stream(1 << 20, decode_content=False):
                        fh.write(chunk)
                if size is not None and os.path.getsize(dst + '.part') != size:
                    raise IOError('size mismatch')
                os.replace(dst + '.part', dst)
                with lock:
                    got[0] += size or 0
                return
            except oci.exceptions.ServiceError as e:
                if e.status == 409:
                    break
                time.sleep(1 + 2 * attempt)
            except Exception:
                time.sleep(1 + 2 * attempt)
        with lock:
            bad[0] += 1

    os.makedirs(sdir, exist_ok=True)
    with futures.ThreadPoolExecutor(THREADS) as ex:
        list(ex.map(one, objs))
    if not all(os.path.exists(dst_of(n)) and (s is None or os.path.getsize(dst_of(n)) == s) for n, s in objs):
        return sid, 'incomplete', got[0]
    with open(os.path.join(sdir, '.series_meta.json.part'), 'w') as fh:
        json.dump(series_meta(sdir, job), fh)
    os.replace(os.path.join(sdir, '.series_meta.json.part'), os.path.join(sdir, '.series_meta.json'))
    with open(os.path.join(sdir, '.complete'), 'w') as fh:
        fh.write(f'{len(objs)} objects {sum(s or 0 for _, s in objs)} bytes {time.strftime("%F %T")}\n')
    return sid, 'done', got[0]


def main():
    name = sys.argv[1]
    d = os.path.join(JOBS, name)
    out = dest_dir(name)
    os.makedirs(out, exist_ok=True)
    rows = read_csv(os.path.join(d, 'cohort.csv'))
    rec_p = os.path.join(d, 'restore.json')
    rec = json.load(open(rec_p)) if os.path.exists(rec_p) else None
    restore_ids = set(rec.get('study_ids', [])) if rec else set()
    age_h = (time.time() - rec['first_at']) / 3600 if rec and 'first_at' in rec else None
    mr_p = os.path.join(d, 'missing_runs.json')
    missing = json.load(open(mr_p)) if os.path.exists(mr_p) else {}

    # someone may have downloaded it into /raid/data since prep.py ran
    idx = lookup(build_index())
    for r in rows:
        own = os.path.join(out, r['study_id'])
        p = where(idx, r['study_id'], r['study_iuid'])
        if p and not p.startswith(own) and not os.path.exists(os.path.join(own, '.complete')):
            r['existing_path'] = p

    if rec and age_h and age_h > RENUDGE_H and not any(s['tag'] == 'renudge' for s in rec['sends']):
        log(f'{age_h:.1f} h since restore request -> re-sending once for studies not downloaded yet')
        subprocess.run([sys.executable, '-I', os.path.join(HERE, 'restore.py'), name, '--renudge'])

    def wanted(r):
        if r.get('existing_path') or os.path.exists(os.path.join(out, r['study_id'], '.complete')):
            return False
        if missing.get(r['study_id'], 0) >= MAX_MISSING_RUNS:
            return False
        if r['study_id'] in restore_ids:
            return age_h is not None and age_h <= RESTORE_GIVEUP_H
        return is_ready(r['tier'])
    todo = [r for r in rows if wanted(r)]
    procs = max(4, min(96, (os.cpu_count() - int(os.getloadavg()[0])) // 2))
    log(f'{name}: {len(rows)} studies, {len(todo)} to fetch now -> {out} ({procs} processes x {THREADS} threads)')
    res, nbytes, t0 = {}, 0, time.time()
    if todo:
        with mp.Pool(procs, initializer=init, initargs=(out,)) as pool:
            for i, (sid, st, b) in enumerate(pool.imap_unordered(do_study, todo), 1):
                res[sid] = st
                nbytes += b
                if st not in ('done', 'archived'):
                    log(f'  {sid}: {st}')
                if i % 25 == 0 or i == len(todo):
                    log(f'  {i}/{len(todo)} studies, {nbytes / 1e9:.1f} GB, {nbytes / 1e6 / max(time.time() - t0, 1):.0f} MB/s')
    for sid, st in res.items():
        if st in ('no_path', 'no_objects') or (st == 'archived' and sid not in restore_ids):
            missing[sid] = missing.get(sid, 0) + 1
    json.dump(missing, open(mr_p, 'w'))

    status, meta = [], []
    for r in rows:
        sdir = os.path.join(out, r['study_id'])
        if os.path.exists(os.path.join(sdir, '.complete')):
            s = 'done'
            if os.path.exists(os.path.join(sdir, '.series_meta.json')):
                meta += json.load(open(os.path.join(sdir, '.series_meta.json')))
        elif r.get('existing_path'):
            s = 'already_on_disk'
        elif r['study_id'] in restore_ids:
            s = 'restore_failed' if age_h is not None and age_h > RESTORE_GIVEUP_H else 'restore_pending'
        elif r['tier'] in ('no_path', 'no_objects'):
            s = 'not_in_oci'
        elif r['tier'].endswith('/Archived'):
            s = 'needs_restore'
        elif missing.get(r['study_id'], 0) >= MAX_MISSING_RUNS:
            s = 'gave_up'
        else:
            s = 'pending'
        status.append({**r, 'status': s, 'local_path': sdir if s == 'done' else r.get('existing_path', '')})
    write_csv(os.path.join(d, 'status.csv'), status)
    if meta:
        write_csv(os.path.join(d, 'series_meta.csv'), meta)
    import collections
    c = collections.Counter(s['status'] for s in status)
    log(f'{name} summary: ' + ', '.join(f'{k}={v}' for k, v in c.most_common()))
    if not c['pending'] and not c['restore_pending']:
        open(os.path.join(d, 'DONE'), 'w').write(time.strftime('%F %T\n'))
        log(f'{name}: DONE')


if __name__ == '__main__':
    main()
