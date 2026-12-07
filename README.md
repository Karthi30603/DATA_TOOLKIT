# DATA_TOOLKIT

Code to fetch reports, report labels, live annotations and DICOM, and to push to GCS, in one folder.
Built 2026-12-07 from DATA_PIPELINE and GEN_ANNO.

- Location: `/raid/karthika/DATA_TOOLKIT`, linked from `~/DATA_TOOLKIT`.
- These are **copies**. The originals (`~/DATA_PIPELINE`, `~/GEN_ANNO/scripts`) and their running crons are untouched.
- Scripts here import only from this folder: `pipeline/` and `clickhouse/`. Credentials are read at run time from a private local folder that is not in this repository.
- Outputs still go to the project folders: `/raid/karthika/GEN_ANNO/results/...`, `/raid/data/<ct|mri>/<job>`, and `GEN_ANNO/live_annotations`.

## Rules

- Credentials are not part of this repository. They are kept privately on the machine and are never committed.
- Postgres and the annotation DBs are **read-only** use, even though the login has write rights.
- **Never use YOTTA.** DICOM comes only from OCI `secure-dcm`. Archived studies need a 5C restore (`restore.py`): **ask before bulk restores.**
- All data goes to `/raid`, never the 1.8 TB OS disk.


## pipeline/: VARADHI reports → existing check → unarchive → OCI download

This is a copy of DATA_PIPELINE (code, `pylib/` with oci/psycopg2/pydicom, `index/` of studies already in `/raid/data`). Full usage is in `pipeline/README.md`.

```bash
cd ~/DATA_TOOLKIT/pipeline
python3 -I reports.py --list-types "CT Brain"                     # study-type names
python3 -I reports.py --name my_job --types-regex "^CT Brain" --terms "pineal cyst;arachnoid cyst" --from 2026-11-01
python3 -I prep.py my_job          # cohort.csv: already on disk / OCI ready / needs restore
python3 -I restore.py my_job --send   # 5C unarchive (ASK first if many)
bash cron.sh on my_job             # download every 5 min until done (cron tag "# TOOLKIT_PIPELINE my_job")
bash cron.sh off my_job | bash cron.sh list
```

- **Report input:** you can also start from `--ids-file ids.txt`. For a ready-made study list, write `jobs/<name>/job.json` with a `"dest"` folder.
- **Downloads:** go to `/raid/data/<modality>/<job>`. A study already found anywhere in `/raid/data` is not downloaded again.
- **Direct use from Python:** `sys.path.insert(0, '~/DATA_TOOLKIT/pipeline')`, then use `common.varadhi()`, `export_by_ids()`, `export_by_types()`, `report_text()`, `match_terms()`, `api_path(iuid)` and `oci_list()`.

## clickhouse/: report-pathology extraction (LLM labels)

```python
import sys; sys.path.insert(0, '/raid/karthika/DATA_TOOLKIT/clickhouse'); _a = sys.argv; sys.argv = ['x']
from fetch_day import ch; sys.argv = _a          # (fetch_day resets argv on import: save yours first)
ch("SELECT count() FROM transform.Studies")
```

- `python3 -I clickhouse/fetch_day.py --date 2026-12-01 --modality CT` writes one day's extractions plus VARADHI text to `GEN_ANNO/data/`.
- **Extraction dates:** `metrics.report_pathologies` starts 2026-10-18. Normalised `code`s exist only from **2026-11-30**; before that, map `pathology_name` → code by majority vote (see `cohorts/thorax_min25.py`).
- **Negated findings:** drop findings with certainty negated/absent.
- **Large pulls:** pull **month by month** with retries, because responses sometimes truncate (`IncompleteRead`).
- **Not in ClickHouse:** the transform DB has only AIModelResults, AIModels, Reports and Studies. There is no ReportPathologies table, and `Reports` has no observations text, so get report text from VARADHI.

## varadhi/: full-text report search

- **`brain_varadhi_rare.py`:** phrase search over observations and conclusion (`sort_by created_at:desc`), filtered to CT brain types. It uses `match_terms` to check for negation. Restrict to some pathologies with `ONLY='Pineal cyst|Encephalitis'`.
- **`brain_ct_reports.py`:** attaches the latest full report (observations, conclusion, age/sex, number of versions) to a study list.
- **Index lag:** the VARADHI index runs a few days behind (on 12-07 it ended 12-03 18:29 UTC). Recent studies may have no text yet.
- **`created_at`:** stored in ms for new docs and seconds for old ones. Don't `filter_by` dates: sort and page instead.

## live_annotations/: annotation-tool exports (`gs://core-annotation-data/annotations/<study_id>/<user_id>/<ms_ts>-<uuid>.json`)

```bash
bash ~/DATA_TOOLKIT/live_annotations/fetch_live_annotations.sh   # incremental rsync + pathology counts
grep -rlE '"name": ?"(Deviated nasal septum|Concha bullosa)' ~/GEN_ANNO/live_annotations/annotations > /tmp/f.txt
python3 ~/DATA_TOOLKIT/live_annotations/dns_cb_live.py /tmp/f.txt  # per-study DNS/CB + study type
```

- **Which saves count:** only the latest save per (study, annotator) is used.
- **Fields:** each file is a list of `{label, name, tool, studyInstanceUID, seriesInstanceUID, sopInstanceUID, instanceNumber, frame, pixels}`.
- **Counts output:** `live_annotation_pathology_counts.csv` holds raw names; `_merged.csv` drops the "(side, location)" suffix and lists study IDs.
- **Snapshot:** on 2026-12-07 there were 16,297 files (9.9 GB) in `GEN_ANNO/live_annotations/annotations`.

## gcs/: upload to `gs://dicom5c-annotation-gcp`

- **`push_pick200.sh`:** `gcloud storage rsync` per study, 12 in parallel. Dot-files and `.part` files are skipped, and done markers are written to `GEN_ANNO/upload/done/`.
- **`guard_push.sh`:** the cron wrapper. It re-links new downloads and pushes the rest, and removes its own cron line at 200. Copy and edit `SRC`/`DST` for a new cohort.


## cohorts/: case-selection scripts from this work

| Script | What it does | Outputs (in `GEN_ANNO/results/`) |
|---|---|---|
| `thorax_min25.py` | CT thorax pool, every pathology at least 25 (name→code mapping) | `ct_thorax_pathologies/ct_thorax_min25_*` |
| `thorax_pick200.py N [--write]` | Greedy ~200 studies covering most pathologies at 23–25 | `ct_thorax_pick200_cases.csv`, `_pathology_counts.csv` |
| `thorax_pick200_links.py` | Links the 200 into `/raid/data/ct/ct_thorax_pick200/` from wherever the full DICOM is | links + `on_disk` column |
| `thorax_standard.py` | Messy names → 52-item CT thorax standard list (regex rules) | `ct_thorax_STANDARD_LIST_final.csv` etc. |
| `brain_pull.py` | Caches CT/MRI brain extractions month by month | `brain_pathologies/cache/*.json` |
| `brain_pick50.py` | 50 CT cases per brain pathology (CT plain or plain+contrast only, no MRI/CTA/contrast-only) + 50 completely normal, newest first, text top-ups from `varadhi/` | `brain_pathologies/brain_ct_pick50_*` |

Order for the brain list: `brain_pull.py` → `varadhi/brain_varadhi_rare.py` → `brain_pick50.py` → `varadhi/brain_ct_reports.py`. Repeat the last two until no study is missing a report: `no_varadhi_report.txt` and `not_normal.txt` collect the exclusions.

## misc/

- `pns_rate.py`: CT PNS Plain cases per day from VARADHI.
- `crani_fp.py`: pulls reports for a list of cranial-surgery FP study IDs.
