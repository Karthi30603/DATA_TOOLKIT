"""Live-annotation DNS / concha bullosa check: latest save per (study, annotator); a study counts if that latest save still has
the label with a non-empty mark. Adds study type from ClickHouse. -> live_annotations/dns_cb_live_studies.csv"""
import glob, json, collections, datetime, csv, sys, re
ARG = sys.argv[1]
sys.path.insert(0, '/raid/karthika/DATA_TOOLKIT/clickhouse'); sys.argv = ['x']
from fetch_day import ch
R = '/raid/karthika/GEN_ANNO/live_annotations/'
latest = {}
for p in glob.glob(R + 'annotations/*/*/*.json'):
    sid, user, fn = p.split('/')[-3:]; ts = int(fn.split('-')[0])
    if (sid, user) not in latest or ts > latest[(sid, user)][0]: latest[(sid, user)] = (ts, p)
files = set(l.strip() for l in open(ARG))          # files that mention DNS/CB at all (grep -l)
K = lambda n: 'DNS' if n.startswith('deviated nasal septum') else 'CB' if n.startswith('concha bullosa') else None
st = collections.defaultdict(lambda: dict(DNS=0, CB=0, DNS_empty=0, CB_empty=0, users=set(), saved=None, names=set()))
dropped = collections.Counter()
for (sid, user), (ts, p) in latest.items():
    rel = 'annotations/' + '/'.join(p.split('/')[-3:])
    if rel not in files: continue
    items = json.load(open(p)); items = items if isinstance(items, list) else items.get('annotations', [])
    d = datetime.datetime.utcfromtimestamp(ts / 1000).strftime('%Y-%m-%d')
    for a in items:
        n = (a.get('name') or '').strip(); k = K(n.lower())
        if not k: continue
        s = st[sid]; empty = not a.get('pixels')
        s[k + ('_empty' if empty else '')] += 1; s['users'].add(user); s['names'].add(n)
        s['saved'] = max(s['saved'] or d, d)
# older saves that had the label but the latest save dropped it
for f in files:
    sid, user, fn = f.split('/')[-3:]
    if latest[(sid, user)][1].split('/')[-1] != fn and sid not in st: dropped['study only in older saves'] += 1
ids = sorted(st, key=int)
meta = {}
for i in range(0, len(ids), 2000):
    for r in ch(f"""SELECT toString(s.id) AS sid, s.modalities AS mod, groupArray(r.name) AS types FROM transform.Studies s
                    LEFT JOIN transform.Reports r ON r.study_fk = s.id WHERE s.id IN ({','.join(ids[i:i+2000])}) GROUP BY s.id, s.modalities"""):
        meta[r['sid']] = (r['mod'], '; '.join(sorted(set(t for t in r['types'] if t))))
with open(R + 'dns_cb_live_studies.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['study_id', 'modality', 'study_types', 'dns', 'concha_bullosa', 'dns_marks', 'cb_marks',
                                    'empty_marks', 'n_annotators', 'last_saved', 'label_names'])
    for s in ids:
        v = st[s]; m = meta.get(s, ('', ''))
        w.writerow([s, m[0], m[1], v['DNS'] > 0, v['CB'] > 0, v['DNS'], v['CB'], v['DNS_empty'] + v['CB_empty'],
                    len(v['users']), v['saved'], ' | '.join(sorted(v['names']))])
dns = {s for s in ids if st[s]['DNS']}; cb = {s for s in ids if st[s]['CB']}
print(f'studies with DNS {len(dns)} | CB {len(cb)} | both {len(dns & cb)} | union {len(dns | cb)} | '
      f'empty-only {sum(1 for s in ids if not st[s]["DNS"] and not st[s]["CB"])} | {dict(dropped)}')
def grp(s):
    t = meta.get(s, ('', ''))[1].upper()
    return 'CT PNS' if 'PNS' in t or 'SINUS' in t else 'CT Brain' if 'BRAIN' in t or 'HEAD' in t else 'CT Face/Orbit' if 'FACE' in t or 'ORBIT' in t else (t[:30] or 'unknown')
for k, S in (('DNS', dns), ('CB', cb)):
    print(k, collections.Counter(grp(s) for s in S).most_common(8))
print('modality', collections.Counter(meta.get(s, ('?',))[0] for s in dns | cb).most_common(5))
wk = collections.Counter()
for s in dns | cb:
    d = datetime.date.fromisoformat(st[s]['saved']); w = d - datetime.timedelta(days=d.weekday())
    wk[(w, 'DNS')] += s in dns; wk[(w, 'CB')] += s in cb
for w in sorted({w for w, _ in wk}): print(f'  week of {w}: DNS {wk[(w,"DNS")]:4d}  CB {wk[(w,"CB")]:4d}')
