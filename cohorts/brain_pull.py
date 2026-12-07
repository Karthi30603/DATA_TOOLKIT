"""Cache CT/MRI brain report extractions (metrics.report_pathologies) month by month."""
import sys, json, os, time
sys.path.insert(0, '/raid/karthika/DATA_TOOLKIT/clickhouse'); sys.argv = ['x']
from fetch_day import ch
C = '/raid/karthika/GEN_ANNO/results/brain_pathologies/cache/'
SQL = """
 SELECT r.id AS report_id, s.id AS study_id, s.study_iuid AS study_iuid, r.name AS study_type, s.modalities AS modalities,
        toString(r.created_at) AS report_created, p.f_js AS findings
 FROM transform.Reports r JOIN transform.Studies s ON s.id=r.study_fk
 JOIN (SELECT report_id, argMax(findings, extracted_at) AS f_js FROM metrics.report_pathologies GROUP BY report_id) p ON p.report_id=r.id
 WHERE r.status='SUBMITTED' AND (r.name ILIKE 'CT Brain%' OR r.name ILIKE 'MRI Brain%' OR r.name ILIKE 'CT Head%' OR r.name ILIKE 'MRI Head%')
   AND toYYYYMM(r.created_at) = {m}"""
for m in [202601+i for i in range(12)] + [202612]:
    f = C + f'{m}.json'
    if os.path.exists(f) and m != 202612: continue
    for a in range(5):
        try:
            rows = ch(SQL.format(m=m)); break
        except Exception as e:
            print('retry', m, e.__class__.__name__, flush=True); time.sleep(10)
    else:
        print('FAILED', m); continue
    json.dump(rows, open(f, 'w')); print(m, len(rows), flush=True)
