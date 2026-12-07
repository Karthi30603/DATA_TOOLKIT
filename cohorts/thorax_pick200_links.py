"""One folder with exactly the 200 picked studies (symlinks to wherever each is on disk) + full pathology counts.
Re-run after the restored studies arrive."""
import csv, os, collections
J = '/raid/karthika/DATA_PIPELINE/jobs/ct_thorax_pick200/'
DST = '/raid/data/ct/ct_thorax_pick200'
R = '/raid/karthika/GEN_ANNO/results/ct_thorax_pathologies/'
os.makedirs(DST, exist_ok=True)
st = {r['study_id']: r for r in csv.DictReader(open(J + 'status.csv'))}
cases = list(csv.DictReader(open(R + 'ct_thorax_pick200_cases.csv')))
have = 0
for c in cases:
    s = st.get(c['study_id'], {})
    own = f"/raid/data/ct/ct_thorax_2026_12_01/{c['study_id']}"
    src = own if os.path.exists(own + '/.complete') else (s.get('local_path') or s.get('existing_path') or '')
    src = src.split(' (manifest)')[0]
    c['on_disk'] = bool(src and os.path.exists(src))
    c['path'] = src if c['on_disk'] else ''
    link = os.path.join(DST, c['study_id'])
    if c['on_disk'] and not os.path.lexists(link):
        os.symlink(src, link)
    have += c['on_disk']
cnt = collections.Counter(p.strip() for c in cases for p in c['pathologies'].split(';') if p.strip())
with open(R + 'ct_thorax_pick200_all_pathology_counts.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['pathology', 'n_studies', 'study_ids'])
    for p, n in cnt.most_common():
        w.writerow([p, n, ' '.join(c['study_id'] for c in cases if p in [x.strip() for x in c['pathologies'].split(';')])])
with open(R + 'ct_thorax_pick200_cases.csv', 'w', newline='') as fh:
    w = csv.DictWriter(fh, list(cases[0])); w.writeheader(); w.writerows(cases)
print(f'{have}/{len(cases)} on disk, linked in {DST} | {len(cnt)} distinct pathologies')
