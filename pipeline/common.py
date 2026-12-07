"""Shared helpers: credentials, VARADHI (Typesense), study-path lookup, OCI client, report text + term matching."""
import csv, datetime, json, os, re, sys, threading, time, urllib.parse, urllib.request, warnings
warnings.filterwarnings('ignore')

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'pylib'))
JOBS = os.path.join(HERE, 'jobs')
INDEX = os.path.join(HERE, 'index')
DATA_ROOT = '/raid/data'                      # team data folder: ct/, mri/, ct_abdomen/, xray/
csv.field_size_limit(10 ** 9)


def log(msg):
    print(f"[{time.strftime('%F %T')}] {msg}", flush=True)


def load_env(path=os.path.join(HERE, 'config', '.env')):
    d = {}
    for line in open(path):
        m = re.match(r"\s*(?:export\s+)?(\w+)\s*=\s*['\"]?([^'\"\n]*)['\"]?", line)
        if m and not line.lstrip().startswith('#'):
            d[m.group(1)] = m.group(2).strip()
    return d


ENV = load_env()


def job_dir(name):
    d = os.path.join(JOBS, name)
    os.makedirs(d, exist_ok=True)
    return d


def write_csv(path, rows, cols=None):
    cols = cols or list(dict.fromkeys(k for r in rows for k in r))
    with open(path + '.part', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    os.replace(path + '.part', path)


def read_csv(path):
    return list(csv.DictReader(open(path, newline='')))


# ---------------------------------------------------------------- VARADHI
def _vhost():
    h = ENV['VARADHI_HOST'].rstrip('/')
    return h if h.startswith('http') else 'https://' + h


def varadhi(path, params=None, raw=False, timeout=600):
    url = _vhost() + path + ('?' + urllib.parse.urlencode(params) if params else '')
    for attempt in range(4):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={'X-TYPESENSE-API-KEY': ENV['VARADHI_API_KEY']}), timeout=timeout)
            return r if raw else json.loads(r.read())
        except urllib.error.HTTPError:
            raise
        except Exception:
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))


def study_type_values(prefix_query):
    """All report_mod_study values (with doc counts) whose facet matches prefix_query, e.g. 'MRI' or 'CT'."""
    r = varadhi('/collections/report_contents/documents/search',
                {'q': '*', 'query_by': 'observations', 'per_page': 0, 'facet_by': 'report_mod_study',
                 'facet_query': f'report_mod_study:{prefix_query}', 'max_facet_values': 50000})
    return {c['value']: c['count'] for c in r['facet_counts'][0]['counts']}


def export(filter_by, fields=None):
    p = {'filter_by': filter_by}
    if fields:
        p['include_fields'] = fields
    r = varadhi('/collections/report_contents/documents/export', p, raw=True)
    return [json.loads(l) for l in r.read().decode().splitlines() if l.strip()]


def export_by_types(types, fields=None):
    out = []
    names = [t for t in types if '`' not in t]
    for i in range(0, len(names), 40):
        out += export('report_mod_study:=[' + ','.join(f'`{v}`' for v in names[i:i + 40]) + ']', fields)
    want = set(types)
    return [d for d in out if d.get('report_mod_study') in want]      # export filter is fuzzy, keep exact types only


def export_by_ids(study_ids, fields=None):
    out = []
    ids = [str(s) for s in study_ids]
    for i in range(0, len(ids), 40):
        out += export(f"study_id:=[{','.join(ids[i:i + 40])}]", fields)
    return out


def ts_seconds(v):
    """VARADHI created_at: older docs in seconds, newer in milliseconds."""
    v = float(v or 0)
    return v / 1000 if v > 1e11 else v


def utc_str(v, fmt='%Y-%m-%d %H:%M'):
    s = ts_seconds(v)
    return datetime.datetime.utcfromtimestamp(s).strftime(fmt) if s else ''


# ---------------------------------------------------------------- report text + terms
def _walk(o, out):
    if isinstance(o, dict):
        if isinstance(o.get('text'), str):
            out.append(o['text'])
        for v in o.values():
            if isinstance(v, (dict, list)):
                _walk(v, out)
        if o.get('type') in ('p', 'li', 'lic', 'sectionTitle', 'h1', 'h2', 'h3'):
            out.append('\n')
    elif isinstance(o, list):
        for v in o:
            _walk(v, out)


def _flat(v):
    if not v:
        return ''
    if isinstance(v, str):
        s = v.strip()
        if s[:1] in '[{':
            try:
                v = json.loads(s)
            except Exception:
                return v
        else:
            return v
    out = []
    _walk(v, out)
    return ' '.join(out)


def report_text(d, parts=('observations', 'conclusion')):
    import html
    t = ' \n'.join(_flat(d.get(k)) for k in parts)
    t = html.unescape(re.sub(r'<[^>]+>', ' ', t))
    return re.sub(r'[ \t]+', ' ', t).strip()


SPELL = [(r'ischaem', 'ischem'), (r'infract', 'infarct'), (r'haemorrh', 'hemorrh'), (r'oedema', 'edema'),
         (r'restricted diffusion', 'diffusion restriction'), (r'steatotic', 'steatosis'), (r'infiltratrion|infilteration|infilitration', 'infiltration')]
NEG_CUE = re.compile(r"\b(no|not|without|negative for|absence of|absent|free of|rule[sd]? out|r/o|unlikely|"
                     r"no evidence of|no obvious|no e/o|resolved|nil)\b", re.I)
NEG_AFTER = re.compile(r"^[^.;]{0,25}\b(is|are|was|were)\s+(not|absent|unlikely|ruled out)\b", re.I)
PLACEHOLDER = re.compile(r'call client|images? (?:are )?incomplete|check study details|wrong (?:study|patient|report)|'
                         r'sequences? (?:not|missing)', re.I)


def normalise(t):
    t = t.lower()
    for a, b in SPELL:
        t = re.sub(a, b, t)
    return t


def sentences(t):
    return [s.strip() for s in re.split(r'(?<=[.;])\s+|\n+|\s{2,}', t) if s.strip()]


def match_terms(text, terms, exclude_near=None):
    """-> (affirmed set, negated set, evidence sentences). Whole-phrase match; negated if a cue precedes it in the
    same sentence, or 'X is not ...' follows it."""
    t = normalise(text)
    pats = {k: re.compile(r'\b' + re.escape(normalise(k)) + r'\b') for k in terms}
    ex = re.compile(exclude_near, re.I) if exclude_near else None
    pos, neg, ev = set(), set(), []
    for s in sentences(t):
        if ex and ex.search(s):          # e.g. "fatty infiltration of the pancreas" when looking for liver
            continue
        for k, p in pats.items():
            for m in p.finditer(s):
                if NEG_CUE.search(s[:m.start()]) or NEG_AFTER.search(s[m.end():]):
                    neg.add(k)
                else:
                    pos.add(k)
                    ev.append(s[:250])
    return pos, neg - pos, list(dict.fromkeys(ev))


# ---------------------------------------------------------------- study path + OCI
def postgres_paths(study_ids):
    import psycopg2
    out = {}
    c = psycopg2.connect(host=ENV['DB_HOST'], port=ENV['DB_PORT'], dbname=ENV['DB_NAME'], user=ENV['DB_USER'],
                         password=ENV['DB_PASSWORD'], connect_timeout=15)
    cur = c.cursor()
    ids = [int(s) for s in study_ids if str(s).isdigit()]
    for i in range(0, len(ids), 20000):
        cur.execute('select study_id, study_iuid, study_path from studypath.path where study_id = any(%s)', (ids[i:i + 20000],))
        for sid, iuid, p in cur.fetchall():
            out[str(sid)] = ((p or '').strip().strip('/'), iuid)
    c.close()
    return out


def api_path(iuid):
    req = urllib.request.Request(ENV['STORAGE_PATH_URL'] + iuid, headers={'Authorization': ENV['STORAGE_PATH_TOKEN']})
    return (json.loads(urllib.request.urlopen(req, timeout=30).read()).get('path') or '').strip().strip('/')


_tls = threading.local()


def oci_client():
    c = getattr(_tls, 'c', None)
    if c is None:
        import oci
        c = _tls.c = oci.object_storage.ObjectStorageClient(oci.config.from_file(ENV['OCI_CONFIG']),
                                                             retry_strategy=oci.retry.DEFAULT_RETRY_STRATEGY)
    return c


_NS = []


def oci_ns():
    if not _NS:
        _NS.append(oci_client().get_namespace().data)
    return _NS[0]


def oci_list(prefix, limit=None):
    objs, start = [], None
    while True:
        r = oci_client().list_objects(oci_ns(), ENV['OCI_BUCKET'], prefix=prefix.strip('/') + '/', start=start,
                                      limit=limit or 1000, fields='name,size')
        objs += [(o.name, o.size) for o in r.data.objects]
        start = r.data.next_start_with
        if not start or limit:
            return objs


def oci_state(name):
    h = oci_client().head_object(oci_ns(), ENV['OCI_BUCKET'], name).headers
    return h.get('storage-tier'), h.get('archival-state')


def job_conf(name):
    p = os.path.join(JOBS, name, 'job.json')
    return json.load(open(p)) if os.path.exists(p) else {}


def dest_dir(name):
    """Where a job's DICOMs go: job.json 'dest', else /raid/data/<modality>/<name> (modality ct / mri)."""
    c = job_conf(name)
    return c.get('dest') or os.path.join(DATA_ROOT, c.get('modality') or 'other', name)
