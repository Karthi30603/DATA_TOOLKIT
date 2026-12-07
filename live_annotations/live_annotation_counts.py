"""Pathology-wise counts of live annotations in gs://core-annotation-data/annotations/<study_id>/<user>/<ts>-<uuid>.json
(local copy in GEN_ANNO/live_annotations/annotations). Per (study, user) only the LATEST file is used (earlier = older saves)."""
import json, os, glob, collections, csv, datetime
R = '/raid/karthika/GEN_ANNO/live_annotations/'
latest = {}
for p in glob.glob(R + 'annotations/*/*/*.json'):
    sid, user, fn = p.split('/')[-3:]
    ts = int(fn.split('-')[0])
    if (sid, user) not in latest or ts > latest[(sid, user)][0]:
        latest[(sid, user)] = (ts, p)
ann, studies, users, tools, files, bad = collections.Counter(), collections.defaultdict(set), collections.defaultdict(set), collections.defaultdict(collections.Counter), collections.Counter(), 0
first, last = {}, {}
for (sid, user), (ts, p) in latest.items():
    try:
        data = json.load(open(p))
    except Exception:
        bad += 1; continue
    items = data if isinstance(data, list) else data.get('annotations', [])
    seen = set()
    for a in items:
        n = (a.get('name') or '').strip() or '(no name)'
        ann[n] += 1; studies[n].add(sid); users[n].add(user); tools[n][a.get('tool')] += 1
        if n not in seen: files[n] += 1; seen.add(n)
        d = datetime.datetime.utcfromtimestamp(ts / 1000).strftime('%Y-%m-%d')
        first[n] = min(first.get(n, d), d); last[n] = max(last.get(n, d), d)
rows = sorted(ann, key=lambda n: (-len(studies[n]), -ann[n]))
with open(R + 'live_annotation_pathology_counts.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['pathology', 'n_studies', 'n_annotations', 'n_annotators', 'tools', 'first_saved', 'last_saved'])
    for n in rows:
        w.writerow([n, len(studies[n]), ann[n], len(users[n]), '; '.join(f'{t}:{c}' for t, c in tools[n].most_common()), first[n], last[n]])
allst = {s for s, _ in latest}
print(f'{len(latest)} study x annotator files (latest of {sum(1 for _ in glob.glob(R + "annotations/*/*/*.json"))}), {len(allst)} studies, '
      f'{len(rows)} pathology names, {sum(ann.values())} annotations, unreadable {bad}')
for n in rows: print(f'{len(studies[n]):6d} {ann[n]:7d}  {n}')

# ---- merged by base name: drop "(side, location)" suffix and trailing " 2"
import re
def base(n):
    b = re.sub(r'\s+\d+$', '', n.split(' (')[0]).strip()
    if len(b.split()) >= 2 or '/' in b: return b
    m = re.match(r'^([^()]*\([^)]*\)[^()]*?)(\s*\(.*)?$', n)            # one-word head, e.g. "Cerebral (haemorrhagic) contusion"
    return re.sub(r'\s+\d+$', '', m.group(1)).strip() if m else n
bst, bann, busr = collections.defaultdict(set), collections.Counter(), collections.defaultdict(set)
for n in rows:
    b = base(n); bst[b] |= studies[n]; bann[b] += ann[n]; busr[b] |= users[n]
brows = sorted(bst, key=lambda b: (-len(bst[b]), -bann[b]))
with open(R + 'live_annotation_pathology_counts_merged.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['pathology', 'n_studies', 'n_annotations', 'n_annotators', 'study_ids'])
    for b in brows: w.writerow([b, len(bst[b]), bann[b], len(busr[b]), ' '.join(sorted(bst[b]))])
print('\n=== MERGED', len(brows), 'pathologies')
for b in brows: print(f'{len(bst[b]):6d} {bann[b]:7d} {len(busr[b]):4d}  {b}')
