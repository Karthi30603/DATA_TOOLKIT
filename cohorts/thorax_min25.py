"""Build a CT thorax cohort where every listed pathology has >= MIN studies.
Base = all 2026-12-01 CT thorax studies; top up per pathology with the most recent other studies.
Codes exist only from 2026-11-30; older extractions are mapped name -> code using the coded reports."""
import sys, json, csv, collections, re
sys.path.insert(0, '/raid/karthika/DATA_TOOLKIT/clickhouse'); sys.argv = ['x']
from fetch_day import ch
MIN = 25
OUT = '/raid/karthika/GEN_ANNO/results/ct_thorax_pathologies/'
import time
SQL = """
 SELECT r.id AS report_id, s.id AS study_id, s.study_iuid AS study_iuid, r.name AS study_type, toString(r.created_at) AS report_created, p.f_js AS findings
 FROM transform.Reports r JOIN transform.Studies s ON s.id=r.study_fk
 JOIN (SELECT report_id, argMax(findings, extracted_at) AS f_js FROM metrics.report_pathologies GROUP BY report_id) p ON p.report_id=r.id
 WHERE r.status='SUBMITTED' AND s.modalities LIKE '%CT%' AND (r.name ILIKE 'CT Thorax%' OR r.name ILIKE 'CT Chest%' OR r.name ILIKE 'HRCT%')
   AND toYYYYMM(r.created_at) = {m}"""
rows = []
for m in (202602, 202603, 202604, 202605, 202606, 202607, 202608, 202609, 202610, 202611, 202612):
    for attempt in range(4):
        try:
            rows += ch(SQL.format(m=m)); break
        except Exception as e:
            print('retry', m, e.__class__.__name__); time.sleep(5)
    else:
        raise SystemExit(f'ClickHouse failed for {m}')
print(len(rows), 'reports')
norm = lambda s: re.sub(r'\s+', ' ', (s or '').lower()).strip()
MEAS = re.compile(r'\b(size|length|span|dimension|diameter|measurement|volume|normal)\b')
# name -> code map learned from coded findings
votes = collections.defaultdict(collections.Counter)
for r in rows:
    r['f'] = [f for f in (json.loads(r['findings']) or []) if f.get('certainty') not in ('negated', 'absent')]
    for f in r['f']:
        if r['report_created'] >= '2026-11-30':                     # coded era: count null codes too
            votes[norm(f.get('pathology_name'))][f.get('code')] += 1
name2code = {}
for n, c in votes.items():                                          # map only when most occurrences carry that code
    top, k = c.most_common(1)[0]
    if top and k >= 0.5 * sum(c.values()):
        name2code[n] = top
def labels(r):
    out = set()
    for f in r['f']:
        c = f.get('code') or name2code.get(norm(f.get('pathology_name')))
        if not c:
            n = norm(f.get('pathology_name'))
            if not n or MEAS.search(n): continue
            c = n.capitalize()
        if c == 'Soft-tissue / organ calcification (generic)': continue
        out.add(c)
    return out
study = {}
for r in sorted(rows, key=lambda r: r['report_created']):      # latest report per study wins
    study[r['study_id']] = dict(study_id=r['study_id'], study_iuid=r['study_iuid'], study_type=r['study_type'],
                                date=r['report_created'][:10], labels=labels(r))
# target list = pathologies in the 2026-12-01 distribution with >= 4 studies, plus pleural effusion etc. already inside
base = {s for s, v in study.items() if v['date'] == '2026-12-01'}
targets = sorted({p for s in base for p in study[s]['labels']})
chosen = set(base)
cnt = lambda p: sum(1 for s in chosen if p in study[s]['labels'])
pool = sorted((v for s, v in study.items() if s not in base), key=lambda v: v['date'], reverse=True)
for p in sorted(targets, key=lambda p: sum(p in v['labels'] for v in study.values())):   # rarest first
    need = MIN - cnt(p)
    for v in pool:
        if need <= 0: break
        if v['study_id'] not in chosen and p in v['labels']:
            chosen.add(v['study_id']); need -= 1
rep = []
for p in targets:
    avail = sum(p in v['labels'] for v in study.values())
    rep.append(dict(pathology=p, n_selected=cnt(p), available_all_dates=avail, reached_25=cnt(p) >= MIN))
rep.sort(key=lambda x: -x['n_selected'])
with open(OUT + 'ct_thorax_min25_pathology_counts.csv', 'w', newline='') as fh:
    w = csv.DictWriter(fh, list(rep[0])); w.writeheader(); w.writerows(rep)
with open(OUT + 'ct_thorax_min25_cohort.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['study_id', 'study_iuid', 'study_type', 'date', 'source', 'pathologies'])
    for s in sorted(chosen, key=lambda s: study[s]['date']):
        v = study[s]; w.writerow([s, v['study_iuid'], v['study_type'], v['date'], 'dec01' if s in base else 'topup', '; '.join(sorted(v['labels']))])
print(f'targets {len(targets)} | base {len(base)} + topup {len(chosen) - len(base)} = {len(chosen)} studies')
print('dates of topups:', min(study[s]['date'] for s in chosen - base), '..', max(study[s]['date'] for s in chosen - base))
short = [r for r in rep if not r['reached_25']]
print('below 25 even with all dates:', [(r['pathology'], r['n_selected']) for r in short])
for r in rep: print(f"{r['n_selected']:4d}  {r['pathology']}")
