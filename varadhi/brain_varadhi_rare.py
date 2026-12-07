"""Older-case top-up from VARADHI full text for brain pathologies short of 50 in the extraction window.
Phrase search over observations+conclusion, CT/MRI Brain/Head types, newest first; negation check with DATA_PIPELINE.match_terms."""
import sys, json, csv, re, collections
sys.path.insert(0, '/raid/karthika/DATA_TOOLKIT/pipeline')
from common import varadhi, match_terms, report_text, utc_str, ts_seconds
OUT = '/raid/karthika/GEN_ANNO/results/brain_pathologies/brain_ct_varadhi_hits.csv'
TERMS = {
 'Acute lacunar / small deep infarct': ['acute lacunar infarct', 'acute lacunar infarcts', 'acute lacune', 'acute small vessel infarct', 'acute capsular infarct', 'acute thalamic infarct', 'acute ganglionic infarct'],
 'Lytic bone lesion (skull)': ['lytic lesion', 'lytic lesions', 'osteolytic lesion', 'punched out lesions', 'lytic area'],
 'Neurovascular loop / vascular variant': ['vascular loop', 'neurovascular loop', 'neurovascular conflict', 'dolichoectasia', 'dolichoectatic', 'ectatic basilar', 'fetal pca', 'fetal type pca', 'persistent trigeminal artery', 'azygos aca'],
 'Brain metastases': ['brain metastases', 'brain metastasis', 'cerebral metastases', 'cerebral metastasis', 'intracranial metastases', 'metastatic deposits', 'metastatic deposit'],
 'Pituitary adenoma / sellar mass': ['pituitary adenoma', 'pituitary macroadenoma', 'macroadenoma', 'sellar mass', 'sellar-suprasellar mass', 'suprasellar mass', 'sellar lesion'],
 'Meningitis / meningeal enhancement': ['meningitis', 'meningeal enhancement', 'leptomeningeal enhancement', 'pachymeningeal enhancement'],
 'CNS tuberculosis': ['tuberculoma', 'tuberculomas', 'tubercular meningitis', 'tuberculous meningitis', 'cns tuberculosis', 'koch'],
 'Arterial stenosis': ['stenosis of the internal carotid', 'ica stenosis', 'arterial stenosis', 'mca stenosis', 'basilar stenosis'],
 'Intracranial aneurysm': ['aneurysm', 'saccular aneurysm', 'berry aneurysm'],
 'Arterial thrombus / embolus': ['hyperdense mca', 'dense mca sign', 'hyperdense middle cerebral artery', 'hyperdense basilar', 'dense basilar', 'mca dot sign', 'intraluminal thrombus'],
 'Retention cyst / mucocele': ['retention cyst', 'mucous retention cyst', 'mucocele'],
 'Hypoplastic vertebral artery': ['hypoplastic vertebral artery', 'hypoplastic right vertebral artery', 'hypoplastic left vertebral artery', 'vertebral artery hypoplasia'],
 'Hippocampal / mesial temporal atrophy': ['hippocampal atrophy', 'mesial temporal sclerosis', 'hippocampal sclerosis', 'hippocampal volume loss'],
 'Pineal cyst': ['pineal cyst', 'pineal gland cyst', 'cystic pineal gland'],
 'Encephalitis': ['encephalitis', 'meningoencephalitis', 'rhombencephalitis'],
 'Chiari / tonsillar ectopia': ['chiari', 'tonsillar ectopia', 'tonsillar descent', 'cerebellar tonsillar ectopia'],
}
TYPE = re.compile(r'^CT\b.*\b(brain|head)\b', re.I)
BAD = re.compile(r'\bMRI?\b|\bDWI\b|angio', re.I)
FIELDS = 'study_id,study_iuid,report_id,created_at,report_mod_study,observations,conclusion'
MAXN = int(sys.argv[1]) if len(sys.argv) > 1 else 300
import os
ONLY = [x for x in os.environ.get('ONLY', '').split('|') if x]
rows = []
if ONLY:
    rows = [r for r in csv.DictReader(open(OUT)) if r['pathology'] not in ONLY]
for patho, terms in TERMS.items():
    if ONLY and patho not in ONLY: continue
    seen = {}
    for t in terms:
        page = 1
        while page <= 40:
            r = varadhi('/collections/report_contents/documents/search',
                        {'q': f'"{t}"', 'query_by': 'observations,conclusion', 'per_page': 250, 'page': page,
                         'sort_by': 'created_at:desc', 'include_fields': FIELDS, 'num_typos': 0, 'prefix': 'false'})
            hits = r.get('hits', [])
            for h in hits:
                d = h['document']
                st = d.get('report_mod_study', '')
                if not TYPE.search(st) or BAD.search(st) or ('contrast' in st.lower() and 'plain' not in st.lower()): continue
                pos, neg, ev = match_terms(report_text(d), terms)
                if not pos: continue
                sid = str(d['study_id'])
                if sid not in seen or ts_seconds(d['created_at']) > ts_seconds(seen[sid]['created_at']):
                    seen[sid] = dict(d, ev=' | '.join(ev)[:400])
            if len(hits) < 250 or len(seen) >= MAXN: break
            page += 1
        print(patho, t, 'found so far', len(seen), 'total in index', r.get('found'), flush=True)
    for sid, d in seen.items():
        rows.append(dict(pathology=patho, study_id=sid, study_iuid=d.get('study_iuid', ''), study_type=d.get('report_mod_study', ''),
                         report_date=utc_str(d.get('created_at'), '%Y-%m-%d'), report_id=d.get('report_id', ''), evidence=d['ev']))
with open(OUT, 'w', newline='') as fh:
    w = csv.DictWriter(fh, list(rows[0])); w.writeheader(); w.writerows(rows)
print(collections.Counter(r['pathology'] for r in rows))
