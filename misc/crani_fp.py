import sys, re, collections
sys.path.insert(0,'/raid/karthika/DATA_TOOLKIT/pipeline')
from common import export_by_ids, report_text, ts_seconds, utc_str
ids="10486880 10488148 10489281 10489883 10490259 10492025 10494554 10495443 10495996 10497627 10499608 10500064 10500220 10500572".split()
docs=export_by_ids(ids,'study_id,created_at,report_mod_study,rad_name,is_rework,observations,conclusion')
by=collections.defaultdict(list)
for d in docs: by[str(d['study_id'])].append(d)
KEY=re.compile(r'cr[ae]i?n[iy]?[aoi]?e?c?t+o?m|burr?\s*hole|bur hole|post[- ]?op|operated|surg|cranioplast|bone flap|skull defect|calvari|evacuat|drain|shunt|clip|coil|craniofacial|fixation|plate|screw',re.I)
for s in ids:
    vs=sorted(by.get(s,[]),key=lambda x:ts_seconds(x['created_at']))
    if not vs: print(f'\n### {s}: NO REPORT'); continue
    types=sorted({v['report_mod_study'] for v in vs})
    print(f'\n### {s} | {len(vs)} versions | types {types}')
    seen=set()
    for v in vs[::-1]:
        if v['report_mod_study'] in seen: continue
        seen.add(v['report_mod_study'])
        t=report_text(v)
        print(f"  [{v['report_mod_study']} {utc_str(v['created_at'])} {v.get('rad_name','')}]")
        hits=[x.strip() for x in re.split(r'(?<=[.\n])',t) if KEY.search(x)]
        for h in hits[:8]: print('    *',h[:230])
        if not hits: print('    (no surgical/cranial terms)')
        print('    CONCL:',report_text(v,('conclusion',))[:400].replace('\n',' '))
