"""Pick ~N CT thorax studies so that as many pathologies as possible reach >= 25 (23 ok).
Pool = ct_thorax_min25_cohort.csv (Dec-1 + most recent top-ups). Greedy: each step takes the study that adds most
to pathologies still under 25 (rarer pathologies weigh more); ties -> already downloaded, then Dec-1, then newest."""
import csv, os, sys, collections
D = '/raid/karthika/GEN_ANNO/results/ct_thorax_pathologies/'
N = int(sys.argv[1]) if len(sys.argv) > 1 else 200
TARGET, OK = 25, 23
pool = list(csv.DictReader(open(D + 'ct_thorax_min25_cohort.csv')))
for r in pool:
    r['L'] = set(p.strip() for p in r['pathologies'].split(';') if p.strip())
    r['have'] = os.path.exists(f"/raid/data/ct/ct_thorax_2026_12_01/{r['study_id']}/.complete")
avail = collections.Counter(p for r in pool for p in r['L'])
CODES = {r['code'] for r in csv.DictReader(open(D + 'ct_thorax_pathology_counts.csv'))} - {'Soft-tissue / organ calcification (generic)'} | {'Pleural effusion', 'Hepatomegaly', 'Nasogastric tube', 'Central venous catheter', 'Endotracheal tube', 'Oesophageal wall thickening', 'Splenomegaly'}
targets = {p for p, n in avail.items() if n >= OK and p in CODES}      # proper codes only (no loose uncoded names)
cnt, chosen, left = collections.Counter(), [], list(pool)
def gain(r):
    return sum(1 for p in r['L'] & targets if cnt[p] < TARGET)
# fill one pathology at a time, cheapest (most common) first; each study picked also counts for every other label it has
for t in sorted(targets, key=lambda p: -avail[p]):
    while cnt[t] < OK and len(chosen) < N:
        cand = [r for r in left if t in r['L']]
        if not cand: break
        best = max(cand, key=lambda r: (gain(r), r['have'], r['source'] == 'dec01', r['date']))
        chosen.append(best); left.remove(best)
        for p in best['L']: cnt[p] += 1
    if len(chosen) >= N: break
reached = sorted(p for p in targets if cnt[p] >= OK)
print(f'N={len(chosen)} | target pathologies (>= {OK} available) {len(targets)} | reached >= {OK}: {len(reached)} | '
      f'already downloaded {sum(r["have"] for r in chosen)}')
if N == 0 or '--write' in sys.argv:
    with open(D + f'ct_thorax_pick{len(chosen)}_cases.csv', 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['study_id', 'study_iuid', 'study_type', 'date', 'source', 'downloaded', 'pathologies'])
        for r in chosen: w.writerow([r['study_id'], r['study_iuid'], r['study_type'], r['date'], r['source'], r['have'], r['pathologies']])
    with open(D + f'ct_thorax_pick{len(chosen)}_pathology_counts.csv', 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['pathology', 'n_in_selection', 'available_in_pool', 'reached_23'])
        for p in sorted(targets, key=lambda p: -cnt[p]): w.writerow([p, cnt[p], avail[p], cnt[p] >= OK])
    for p in sorted(targets, key=lambda p: -cnt[p]): print(f'{cnt[p]:4d}  {p}')
