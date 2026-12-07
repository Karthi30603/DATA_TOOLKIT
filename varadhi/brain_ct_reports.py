"""Attach full VARADHI report text (latest CT brain version per study) to brain_ct_pick50 lists."""
import sys, csv, json, collections
sys.path.insert(0, '/raid/karthika/DATA_TOOLKIT/pipeline')
from common import export_by_ids, report_text, ts_seconds, utc_str
D = '/raid/karthika/GEN_ANNO/results/brain_pathologies/'
cases = list(csv.DictReader(open(D + 'brain_ct_pick50_cases.csv')))
docs = export_by_ids([c['study_id'] for c in cases],
    'study_id,report_id,created_at,report_mod_study,patient_age_sex,observations,conclusion')
by = collections.defaultdict(list)
for d in docs: by[str(d['study_id'])].append(d)
rep, miss = {}, 0
for c in cases:
    vs = sorted(by.get(c['study_id'], []), key=lambda d: ts_seconds(d.get('created_at')))
    ct = [d for d in vs if (d.get('report_mod_study') or '').upper().startswith('CT')] or vs
    if not ct: miss += 1; rep[c['study_id']] = {}; continue
    b = ct[-1]
    rep[c['study_id']] = dict(varadhi_report_id=b.get('report_id', ''), varadhi_report_date=utc_str(b.get('created_at')),
        n_versions=len(ct), patient_age_sex=b.get('patient_age_sex', ''),
        observations=report_text(b, ('observations',)), conclusion=report_text(b, ('conclusion',)))
cols = ['varadhi_report_id', 'varadhi_report_date', 'n_versions', 'patient_age_sex', 'observations', 'conclusion']
for name in ('brain_ct_pick50_cases', 'brain_ct_pick50_per_pathology'):
    rows = list(csv.DictReader(open(D + name + '.csv')))
    with open(D + name + '_with_reports.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, list(rows[0]) + cols); w.writeheader()
        for r in rows: w.writerow({**r, **{k: rep[r['study_id']].get(k, '') for k in cols}})
print(len(cases), 'studies |', len(docs), 'versions | missing report', miss,
      '| empty text', sum(1 for v in rep.values() if v and len(v['observations'] + v['conclusion']) < 30))
