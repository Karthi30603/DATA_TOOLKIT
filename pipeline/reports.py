#!/usr/bin/env python3
"""STEP 1 - reports from VARADHI for a modality/study type + pathology terms.

  # see which study-type names exist (facet counts)
  python3 -I reports.py --list-types "CT Abdomen"

  # pull every report version for the chosen types, match terms, build latest + missed/overcalled
  python3 -I reports.py --name ct_fatty_liver --types-regex "^CT (Abdomen|KUB)" --type-query CT \
         --terms "fatty liver;hepatic steatosis;fatty infiltration" --from 2025-01-01 --to 2026-11-15

  # or start from a list of study ids (one per line / CSV with study_id column)
  python3 -I reports.py --name my_fp_check --ids-file ids.txt --terms "fatty liver;steatosis"

Writes jobs/<name>/:
  job.json                 the parameters (later steps read this)
  versions.jsonl           every report version fetched
  latest.csv               one row per study: latest report, label POS/NEG/NEGATED, matched terms, evidence
  missed_overcalled.csv    studies whose label changed between first and last version (VARADHI report edits)
                           kind MISSED (NEG->POS) / OVERCALLED (POS->NEG); tier A = other rad or is_rework, B = same rad self-edit
"""
import argparse, collections, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (PLACEHOLDER, export_by_ids, export_by_types, job_dir, log, match_terms, read_csv, report_text,
                    study_type_values, ts_seconds, utc_str, write_csv)

FIELDS = ('study_id,study_iuid,report_id,created_at,is_rework,rad_id,rad_name,report_mod_study,client_id,'
          'patient_age_sex,observations,conclusion')


def modality_of(types):
    t = ' '.join(types).upper()
    return 'mri' if re.search(r'\bMRI?\b', t) else ('ct' if re.search(r'\bCT\b', t) else 'other')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--list-types', help='print report_mod_study values matching this facet query and exit')
    ap.add_argument('--name')
    ap.add_argument('--types', help='exact study types, ";"-separated')
    ap.add_argument('--types-regex', help='regex over study-type names (case-insensitive)')
    ap.add_argument('--type-query', default=None, help='facet query used to list candidate types (default: first word of regex)')
    ap.add_argument('--ids-file', help='study ids instead of study types')
    ap.add_argument('--terms', required=False, help='pathology phrases, ";"-separated')
    ap.add_argument('--exclude-near', default='', help='skip sentences matching this regex, e.g. "pancrea|kidney|renal"')
    ap.add_argument('--from', dest='dfrom', default='', help='YYYY-MM-DD (by report date, UTC)')
    ap.add_argument('--to', dest='dto', default='', help='YYYY-MM-DD inclusive')
    ap.add_argument('--modality', help='ct / mri (default: guessed from the study types)')
    a = ap.parse_args()

    if a.list_types:
        vals = study_type_values(a.list_types)
        for k, v in sorted(vals.items(), key=lambda x: -x[1]):
            print(f'{v:9d}  {k}')
        print(f'{len(vals)} values')
        return
    if not (a.name and a.terms and (a.types or a.types_regex or a.ids_file)):
        ap.error('--name, --terms and one of --types / --types-regex / --ids-file are required')

    terms = [t.strip() for t in a.terms.split(';') if t.strip()]
    d = job_dir(a.name)
    types = [t.strip() for t in (a.types or '').split(';') if t.strip()]
    if a.types_regex:
        q = a.type_query or re.sub(r'[^A-Za-z ].*', '', a.types_regex.lstrip('^')).split()[0]
        cand = study_type_values(q)
        types += [k for k in cand if re.search(a.types_regex, k, re.I)]
        types = sorted(set(types))
        log(f'{len(types)} study types match /{a.types_regex}/: {types[:12]}{" ..." if len(types) > 12 else ""}')

    if a.ids_file:
        ids = re.findall(r'\b\d{5,9}\b', open(a.ids_file).read()) if not a.ids_file.endswith('.csv') else \
            [r['study_id'] for r in read_csv(a.ids_file)]
        ids = list(dict.fromkeys(ids))
        log(f'fetching versions for {len(ids)} study ids')
        docs = export_by_ids(ids, FIELDS)
    else:
        log(f'exporting every report version for {len(types)} study types (can take a few minutes)')
        docs = export_by_types(types, FIELDS)
    log(f'{len(docs)} report versions')

    if a.dfrom or a.dto:
        keep_sids = set()
        for x in docs:
            day = utc_str(x.get('created_at'), '%Y-%m-%d')
            if (not a.dfrom or day >= a.dfrom) and (not a.dto or day <= a.dto):
                keep_sids.add(x.get('study_id'))
        docs = [x for x in docs if x.get('study_id') in keep_sids]   # keep all versions of studies reported in window
        log(f'{len(keep_sids)} studies with a report in {a.dfrom or "..."} .. {a.dto or "..."}')

    with open(os.path.join(d, 'versions.jsonl'), 'w') as fh:
        for x in docs:
            fh.write(json.dumps(x) + '\n')

    by = collections.defaultdict(list)
    for x in docs:
        if x.get('study_id') is not None:
            by[str(x['study_id'])].append(x)

    latest, mo, cnt = [], [], collections.Counter()
    for sid, vs in by.items():
        vs.sort(key=lambda x: ts_seconds(x.get('created_at')))
        if types:                                    # same study may also carry other report types (e.g. spine + brain)
            vs = [x for x in vs if x.get('report_mod_study') in types] or vs
        b = vs[-1]
        tb = report_text(b)
        pos, neg, ev = match_terms(tb, terms, a.exclude_near)
        label = 'POS' if pos else ('NEGATED' if neg else 'NEG')
        cnt[label] += 1
        latest.append(dict(study_id=sid, study_iuid=b.get('study_iuid', ''), report_mod_study=b.get('report_mod_study', ''),
                           report_date=utc_str(b.get('created_at')), n_versions=len(vs), label=label,
                           terms_affirmed=';'.join(sorted(pos)), terms_negated=';'.join(sorted(neg)),
                           evidence=' | '.join(ev)[:1500], patient_age_sex=b.get('patient_age_sex', ''),
                           client_id=b.get('client_id', ''), rad_id=b.get('rad_id', ''), report_id=b.get('report_id', ''),
                           conclusion=report_text(b, ('conclusion',))[:2000]))

        good = [x for x in vs if len(report_text(x)) >= 30 and not PLACEHOLDER.search(report_text(x))]
        if len(good) < 2:
            continue
        f, l = good[0], good[-1]
        pf, _, evf = match_terms(report_text(f), terms, a.exclude_near)
        pl, _, evl = match_terms(report_text(l), terms, a.exclude_near)
        if bool(pf) == bool(pl):
            continue
        kind = 'MISSED' if pl else 'OVERCALLED'
        rad_changed = str(f.get('rad_id') or f.get('rad_name')) != str(l.get('rad_id') or l.get('rad_name'))
        tier = 'A_other_rad_or_rework' if (rad_changed or str(l.get('is_rework')) == 'True') else 'B_same_rad_self_edit'
        cnt[f'{kind} {tier}'] += 1
        mo.append(dict(study_id=sid, study_iuid=l.get('study_iuid', ''), report_mod_study=l.get('report_mod_study', ''),
                       kind=kind, tier=tier, first_date=utc_str(f.get('created_at')), last_date=utc_str(l.get('created_at')),
                       n_versions=len(good), rad_changed=rad_changed, last_is_rework=l.get('is_rework'),
                       first_rad=f.get('rad_id') or f.get('rad_name'), last_rad=l.get('rad_id') or l.get('rad_name'),
                       terms_added=';'.join(sorted(pl - pf)), terms_removed=';'.join(sorted(pf - pl)),
                       evidence_first=' | '.join(evf)[:1000], evidence_last=' | '.join(evl)[:1000],
                       first_conclusion=report_text(f, ('conclusion',))[:1500], last_conclusion=report_text(l, ('conclusion',))[:1500]))

    write_csv(os.path.join(d, 'latest.csv'), latest)
    if mo:
        write_csv(os.path.join(d, 'missed_overcalled.csv'), mo)
    job = dict(name=a.name, terms=terms, exclude_near=a.exclude_near, types=types, ids_file=a.ids_file, dfrom=a.dfrom, dto=a.dto,
               modality=a.modality or modality_of(types or [x.get('report_mod_study', '') for x in docs[:200]]),
               n_studies=len(by), counts=dict(cnt))
    json.dump(job, open(os.path.join(d, 'job.json'), 'w'), indent=1)
    log(f'studies {len(by)} | latest label {dict((k, cnt[k]) for k in ("POS", "NEG", "NEGATED"))}')
    log('missed/overcalled: ' + ', '.join(f'{k}={v}' for k, v in sorted(cnt.items()) if ' ' in k))
    log(f'-> {d}/latest.csv, missed_overcalled.csv, job.json  (modality {job["modality"]})')


if __name__ == '__main__':
    main()
