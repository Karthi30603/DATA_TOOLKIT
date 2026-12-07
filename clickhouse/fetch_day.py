"""Pull one day's CT reports: LLM extraction (ClickHouse metrics.report_pathologies) + report text (VARADHI).

  python3 -I scripts/fetch_day.py --date 2026-12-01 --modality CT
writes data/<modality>_<date>.jsonl : one row per SUBMITTED report that has an extraction
"""
import argparse, base64, json, os, sys, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, '/raid/karthika/DATA_TOOLKIT/pipeline')
from common import export_by_ids, report_text  # noqa: E402


def env(path='/raid/karthika/DATA_TOOLKIT/creds/clickhouse.env'):
    return dict(l.strip().split('=', 1) for l in open(path) if '=' in l)


def ch(sql):
    e = env()
    req = urllib.request.Request(f"http://{e['CLICKHOUSE_HOST']}:{e['CLICKHOUSE_PORT']}/",
                                 data=(sql + ' FORMAT JSONEachRow').encode())
    tok = base64.b64encode(f"{e['CLICKHOUSE_USER']}:{e['CLICKHOUSE_PASSWORD']}".encode()).decode()
    req.add_header('Authorization', 'Basic ' + tok)
    with urllib.request.urlopen(req, timeout=600) as r:
        return [json.loads(l) for l in r.read().decode().splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', required=True)
    ap.add_argument('--modality', default='CT')
    a = ap.parse_args()
    rows = ch(f"""
        SELECT r.id AS report_id, s.id AS study_id, s.study_iuid AS study_iuid, r.name AS study_type, toString(r.created_at) AS report_created,
               p.f_js AS findings, p.m_js AS metadata, toString(p.ext_at) AS extracted_at
        FROM transform.Reports r
        JOIN transform.Studies s ON s.id = r.study_fk
        JOIN (SELECT report_id, argMax(findings, extracted_at) AS f_js, argMax(metadata, extracted_at) AS m_js,
                     max(extracted_at) AS ext_at FROM metrics.report_pathologies GROUP BY report_id) p ON p.report_id = r.id
        WHERE toDate(r.created_at) = '{a.date}' AND r.status = 'SUBMITTED' AND s.modalities LIKE '%{a.modality}%'""")
    print(f'{len(rows)} extracted reports from ClickHouse', flush=True)
    docs = export_by_ids(sorted({r['study_id'] for r in rows}))
    by_rep = {d.get('report_id'): d for d in docs}
    out, miss = [], 0
    for r in rows:
        d = by_rep.get(r['report_id'])
        if not d:
            miss += 1
            continue
        r['observations'] = report_text(d, ('observations',))
        r['conclusion'] = report_text(d, ('conclusion',))
        r['findings'] = json.loads(r['findings'])
        r['metadata'] = json.loads(r['metadata'])
        out.append(r)
    os.makedirs('/raid/karthika/GEN_ANNO/data', exist_ok=True)
    p = os.path.join('/raid/karthika/GEN_ANNO/data', f'{a.modality.lower()}_{a.date}.jsonl')
    with open(p, 'w') as f:
        for r in out:
            f.write(json.dumps(r) + '\n')
    print(f'{len(out)} with VARADHI text, {miss} report_id not found in VARADHI -> {p}')


if __name__ == '__main__':
    main()
