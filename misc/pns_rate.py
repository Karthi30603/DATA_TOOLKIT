import sys, collections, datetime as dt
sys.path.insert(0, '/raid/karthika/DATA_TOOLKIT/pipeline')
from common import export_by_types, ts_seconds
docs = export_by_types(['CT PNS Plain'], 'study_id,created_at,report_mod_study')
first = {}
for x in docs:
    s, t = x.get('study_id'), ts_seconds(x.get('created_at'))
    if s is None or not t: continue
    first[s] = min(first.get(s, t), t)
print('versions', len(docs), 'unique studies', len(first))
days = collections.Counter(dt.datetime.utcfromtimestamp(t).date() for t in first.values())
mon = collections.Counter(d.strftime('%Y-%m') for d in days.elements())
for m in sorted(mon)[-14:]: print(m, mon[m])
last = max(days); 
for n in (7, 30, 90, 365):
    c = sum(v for d, v in days.items() if (last - d).days < n)
    print(f'last {n}d: {c} studies, {c/n:.1f}/day')
print('range', min(days), last)
