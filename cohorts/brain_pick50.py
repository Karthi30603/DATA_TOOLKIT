"""Pick >= 50 studies per requested brain pathology from VARADHI report extractions (CT/MRI Brain/Head, 2026-10-18..).
Codes exist from 2026-11-30; older findings mapped name -> code by majority vote. Rare names matched by regex.
Greedy: rarest pathology first, take most recent studies; each picked study counts for all its labels."""
import json, glob, re, csv, collections
D = '/raid/karthika/GEN_ANNO/results/brain_pathologies/'
N = 50
TARGETS = [  # (group, requested name, code prefix | regex on pathology_name)
 ('Infarct/ischaemia', 'Periventricular white-matter changes', 'code:Periventricular white-matter'),
 ('Infarct/ischaemia', 'Deep / subcortical white-matter hyperintensities', 'code:Deep / subcortical white-matter'),
 ('Infarct/ischaemia', 'Chronic lacunar infarct', 'code:Chronic lacunar infarct'),
 ('Infarct/ischaemia', 'Chronic territorial infarct / encephalomalacia', 'code:Chronic territorial infarct'),
 ('Infarct/ischaemia', 'Early ischaemic change on CT', 'code:Early ischaemic change'),
 ('Infarct/ischaemia', 'Acute infarct on MRI (diffusion restriction)', 'code:Acute infarct on MRI'),
 ('Infarct/ischaemia', 'Acute lacunar / small deep infarct', 'code:Lacunar / small deep infarct'),
 ('Infarct/ischaemia', 'Gliosis', 'code:Gliosis'),
 ('Haemorrhage', 'Intraparenchymal haemorrhage', 'code:Intraparenchymal haemorrhage'),
 ('Haemorrhage', 'Subdural haemorrhage', 'code:Subdural haemorrhage'),
 ('Haemorrhage', 'Subarachnoid haemorrhage', 'code:Subarachnoid haemorrhage'),
 ('Haemorrhage', 'Intraventricular haemorrhage', 'code:Intraventricular haemorrhage'),
 ('Haemorrhage', 'Epidural haemorrhage', 'code:Epidural haemorrhage'),
 ('Haemorrhage', 'Subdural hygroma', 'code:Subdural hygroma'),
 ('Trauma', 'Pneumocephalus', 'code:Pneumocephalus'),
 ('Trauma', 'Skull vault / base fracture', 'code:Skull vault / skull base fracture'),
 ('Trauma', 'Facial bone fracture', 'code:Facial bone fracture'),
 ('Trauma', 'Scalp / extracalvarial swelling', 'code:Scalp / extracalvarial'),
 ('Trauma', 'Soft-tissue haematoma', 'code:Soft-tissue haematoma'),
 ('Trauma', 'Facial soft-tissue swelling', 'code:Facial soft-tissue swelling'),
 ('Trauma', 'Subcutaneous emphysema', 'code:Subcutaneous / surgical emphysema'),
 ('Mass effect/CSF', 'Cerebral atrophy', 'code:Generalised cerebral atrophy'),
 ('Mass effect/CSF', 'Cerebellar atrophy', 'code:Cerebellar atrophy'),
 ('Mass effect/CSF', 'Hippocampal / mesial temporal atrophy', 'code:Hippocampal / mesial temporal atrophy||re:hippocamp\w* (atrophy|volume loss|asymmetry)|mesial temporal sclerosis|thin hippocamp'),
 ('Mass effect/CSF', 'Ventriculomegaly (mild)', 'code:Ventriculomegaly'),
 ('Mass effect/CSF', 'Hydrocephalus', 'code:Hydrocephalus'),
 ('Mass effect/CSF', 'Mass effect (effacement)', 'code:Mass effect'),
 ('Mass effect/CSF', 'Midline shift', 'code:Midline shift'),
 ('Mass effect/CSF', 'Brain herniation', 'code:Brain herniation'),
 ('Mass effect/CSF', 'Diffuse cerebral oedema', 'code:Diffuse cerebral oedema'),
 ('Mass effect/CSF', 'Vasogenic oedema', 'code:Vasogenic / perilesional oedema'),
 ('Masses/infection', 'Intracranial mass / space-occupying lesion', 'code:Intracranial mass / SOL'),
 ('Masses/infection', 'Brain metastases', 'code:Brain metastases||re:^(?!.*(nodal|lymph|bone|skeletal|osseous|vertebra|drop)).*metasta'),
 ('Masses/infection', 'Pituitary adenoma / sellar mass', 'code:Pituitary adenoma||re:pituitary (macro|micro)?adenoma|(macro|micro)adenoma|pituitary (lesion|mass)|sellar.*(mass|lesion|tumou?r)'),
 ('Masses/infection', 'Empty sella', 'code:Empty sella'),
 ('Masses/infection', 'Arachnoid cyst', 'code:Arachnoid cyst'),
 ('Masses/infection', 'Pineal cyst', 'code:Pineal cyst||re:pineal cyst'),
 ('Masses/infection', 'Meningitis / meningeal enhancement', 'code:Meningitis'),
 ('Masses/infection', 'CNS tuberculosis', 'code:CNS tuberculosis'),
 ('Masses/infection', 'Neurocysticercosis', 'code:Neurocysticercosis'),
 ('Masses/infection', 'Encephalitis', 'code:Encephalitis||re:encephalitis'),
 ('Masses/infection', 'Chiari / tonsillar ectopia', 'code:Chiari||re:chiari|tonsillar (ectopia|descent|crowding)'),
 ('Vessels', 'Carotid / intracranial arterial calcification', 'code:Carotid / intracranial arterial calcification'),
 ('Vessels', 'Arterial stenosis', 'code:Intracranial / extracranial arterial stenosis'),
 ('Vessels', 'Neurovascular loop / vascular variant', 'code:Neurovascular loop'),
 ('Vessels', 'Cerebral venous sinus thrombosis', 'code:Cerebral venous sinus thrombosis||re:venous (sinus )?thrombosis|sinus thrombosis|cortical vein\w* thrombosis|\bcvst?\b'),
 ('Vessels', 'Intracranial aneurysm', 'code:Intracranial aneurysm||re:^(?!.*(clip|coil|occult|dilatation)).*aneurysm'),
 ('Vessels', 'Arterial thrombus / embolus', 'code:Arterial thrombus / embolus||re:^(?!.*(venous|vein|sinus)).*(thrombus|thrombosed .*arter|thrombotic occlusion|thrombosis/occlusion|embolus|embolism)'),
 ('Calcification/variants/post-op', 'Intracranial calcification', 'code:Intracranial calcification'),
 ('Calcification/variants/post-op', 'Post-craniotomy changes', 'code:Post-craniotomy changes'),
 ('Calcification/variants/post-op', 'Cavum septum pellucidum / vergae', 'code:Cavum septum pellucidum'),
 ('Calcification/variants/post-op', 'Scalp / extra-axial collection', 'code:Scalp / extra-axial collection'),
 ('Calcification/variants/post-op', 'Lipoma', 'code:Lipoma'),
 ('Calcification/variants/post-op', 'Sclerotic bone lesion (skull)', 'code:Sclerotic bone lesion'),
 ('Calcification/variants/post-op', 'Lytic bone lesion (skull)', 'code:Lytic bone lesion'),
 ('Outside brain', 'Sinusitis / mucosal thickening', 'code:Sinusitis / mucosal thickening'),
 ('Outside brain', 'Deviated nasal septum', 'code:Deviated nasal septum'),
 ('Outside brain', 'Concha bullosa', 'code:Concha bullosa'),
 ('Outside brain', 'Turbinate hypertrophy', 'code:Turbinate hypertrophy'),
 ('Outside brain', 'Sinonasal polyp', 'code:Sinonasal polyp'),
 ('Outside brain', 'Retention cyst / mucocele', 'code:Retention cyst / mucocele'),
 ('Outside brain', 'Mastoiditis / mastoid opacification', 'code:Mastoiditis'),
 ('Outside brain', 'Middle-ear effusion', 'code:Middle-ear effusion'),
 ('Outside brain', 'Adenoid hypertrophy', 'code:Adenoid hypertrophy'),
 ('Outside brain', 'Globe / lens abnormality', 'code:Globe / lens abnormality'),
 ('Rare', 'Occipital spur', r're:occipital (bony )?(spur|protuberance)'),
 ('Rare', 'Haemosinus', r're:ha?emo-?sinus'),
 ('Rare', 'Mastoid sclerosis', r're:sclero(sis|tic).*mastoid|mastoid.*sclero'),
 ('Rare', 'Hyperostosis frontalis interna', r're:hyperostosis frontalis'),
 ('Rare', 'Prominent cisterna magna', r're:(prominent|mega).*cisterna magna|cisterna magna.*(prominent|mega)'),
 ('Rare', 'Arachnoid granulation', r're:arachnoid granulation'),
 ('Rare', 'Pneumo-orbit / orbital emphysema', r're:pneumo-?orbit|orbital (emphysema|air)|intraorbital air'),
 ('Rare', 'Prominent perivascular spaces', r're:perivascular space|virchow'),
 ('Rare', 'Hypoplastic vertebral artery', r're:hypoplas.*vertebral|vertebral.*hypoplas'),
]
def ok_type(t):   # CT only: no MRI (incl. CT+MRI combos), no contrast-only CT
    u = (t or '').upper()
    return u.startswith('CT') and not re.search(r'\bMRI?\b|\bDWI\b', u) and not ('CONTRAST' in u and 'PLAIN' not in u) and 'ANGIO' not in u
norm = lambda s: re.sub(r'\s+', ' ', (s or '').lower()).strip()
import os
CUTOFF = '2026-12-03'   # VARADHI text index ends 2026-12-03 18:29 UTC -> only pick reports that have text
NOREP = set(open(D + 'no_varadhi_report.txt').read().split()) if os.path.exists(D + 'no_varadhi_report.txt') else set()
rows = [r for f in sorted(glob.glob(D + 'cache/*.json')) for r in json.load(open(f))
        if ok_type(r['study_type']) and r['report_created'][:10] <= CUTOFF and str(r['study_id']) not in NOREP]
votes = collections.defaultdict(collections.Counter)
for r in rows:
    r['f'] = [f for f in (json.loads(r['findings']) or []) if f.get('certainty') not in ('negated', 'absent')]
    if r['report_created'] >= '2026-11-30':
        for f in r['f']: votes[norm(f.get('pathology_name'))][f.get('code')] += 1
name2code = {n: c.most_common(1)[0][0] for n, c in votes.items()
             if c.most_common(1)[0][0] and c.most_common(1)[0][1] >= 0.5 * sum(c.values())}
def labels(r):
    out = set()
    for f in r['f']:
        n = norm(f.get('pathology_name')); c = f.get('code') or name2code.get(n) or ''
        for g, t, rules in TARGETS:
            for rule in rules.split('||'):
                k, v = rule.split(':', 1)
                if (k == 'code' and c.startswith(v)) or (k == 're' and re.search(v, n)):
                    out.add(t)
    return out
study = {}
for r in sorted(rows, key=lambda r: r['report_created']):
    L = labels(r)
    prev = study.get(r['study_id'])
    study[r['study_id']] = dict(study_id=r['study_id'], study_iuid=r['study_iuid'], study_type=r['study_type'],
        modality='CT',
        date=r['report_created'][:10], report_id=r['report_id'], labels=L | (prev['labels'] if prev else set()))
avail = collections.Counter(p for v in study.values() for p in v['labels'])
pool = sorted(study.values(), key=lambda v: v['date'], reverse=True)
chosen, cnt = {}, collections.Counter()
for g, t, _ in sorted(TARGETS, key=lambda x: avail[x[1]]):           # rarest first
    for v in pool:
        if cnt[t] >= N: break
        if t in v['labels'] and v['study_id'] not in chosen:
            chosen[v['study_id']] = v
            for p in v['labels']: cnt[p] += 1
# top-up from VARADHI full text (brain_varadhi_rare.py) for pathologies still short; hedged / differential mentions dropped
HEDGE = re.compile(r'differential|possibilit|sequela|consideration|can be seen|may be seen|\bdd\b|rule out|r/o|\?|remote|without|'
                   r'considered|cannot be|could be|to exclude|vs\.?|versus|or (autoimmune|infective)|known case|post ?op|decompression|clip|coil|exclud|diagnosis|\bold\b|concern for \w+ or', re.I)
src = {}
for h in sorted(csv.DictReader(open(D + 'brain_ct_varadhi_hits.csv')), key=lambda h: h['report_date'], reverse=True):
    t = h['pathology']
    if cnt[t] >= N or HEDGE.search(h['evidence']) or not ok_type(h['study_type']): continue
    sid = h['study_id']
    if sid in NOREP: continue
    if sid in chosen:
        if t not in chosen[sid]['labels']: chosen[sid]['labels'].add(t); cnt[t] += 1
        continue
    chosen[sid] = dict(study_id=sid, study_iuid=h['study_iuid'], study_type=h['study_type'],
                       modality='MRI' if h['study_type'].upper().startswith('MR') else 'CT',
                       date=h['report_date'] or '0000', report_id=h['report_id'], labels={t})
    src[sid] = 'varadhi_text'; cnt[t] += 1
print('varadhi text top-ups', len(src))
# 50 completely normal: CT Brain Plain, every report version of the study has zero non-negated findings; newest first.
# not_normal.txt = studies whose VARADHI conclusion turned out not normal (filled by the check after brain_ct_reports.py)
NOTN = set(open(D + 'not_normal.txt').read().split()) if os.path.exists(D + 'not_normal.txt') else set()
nonempty = collections.Counter(); seen_types = {}
for r in rows:
    nonempty[r['study_id']] += len(r['f']); seen_types.setdefault(r['study_id'], set()).add(r['study_type'])
normal = [v for v in pool if nonempty[v['study_id']] == 0 and seen_types[v['study_id']] == {'CT Brain Plain'}
          and v['study_id'] not in chosen and str(v['study_id']) not in NOTN]
TARGETS.append(('Normal', 'Normal (no findings)', 'normal'))
for v in normal[:N]:
    v['labels'] = {'Normal (no findings)'}; chosen[v['study_id']] = v; cnt['Normal (no findings)'] += 1
avail['Normal (no findings)'] = len(normal)
print('normal candidates', len(normal))
# per-pathology list: 50 designated cases = most recent chosen studies carrying it
with open(D + 'brain_ct_pick50_per_pathology.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['group', 'pathology', 'rank', 'study_id', 'study_iuid', 'modality', 'study_type', 'report_date', 'report_id'])
    for g, t, _ in TARGETS:
        vs = sorted((v for v in chosen.values() if t in v['labels']), key=lambda v: v['date'], reverse=True)[:N]
        for i, v in enumerate(vs, 1): w.writerow([g, t, i, v['study_id'], v['study_iuid'], v['modality'], v['study_type'], v['date'], v['report_id']])
with open(D + 'brain_ct_pick50_cases.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['study_id', 'study_iuid', 'modality', 'study_type', 'report_date', 'report_id', 'source', 'pathologies'])
    for v in sorted(chosen.values(), key=lambda v: v['date'], reverse=True):
        w.writerow([v['study_id'], v['study_iuid'], v['modality'], v['study_type'], v['date'], v['report_id'], src.get(v['study_id'], 'extraction'), '; '.join(sorted(v['labels']))])
with open(D + 'brain_ct_pick50_pathology_counts.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['group', 'pathology', 'n_in_selection', 'available_since_2026-10-18', 'short_of_50', 'oldest_used', 'ct', 'mri'])
    for g, t, _ in TARGETS:
        vs = [v for v in chosen.values() if t in v['labels']]
        w.writerow([g, t, cnt[t], avail[t], max(0, N - cnt[t]), min((v['date'] for v in vs), default=''),
                    sum(v['modality'] == 'CT' for v in vs), sum(v['modality'] == 'MRI' for v in vs)])
print(len(rows), 'reports', len(study), 'studies | chosen', len(chosen),
      '| CT', sum(v['modality'] == 'CT' for v in chosen.values()), 'MRI', sum(v['modality'] == 'MRI' for v in chosen.values()),
      '| dates', min(v['date'] for v in chosen.values()), '..', max(v['date'] for v in chosen.values()))
for g, t, _ in TARGETS: print(f'{cnt[t]:5d} {avail[t]:6d}  {t}')
