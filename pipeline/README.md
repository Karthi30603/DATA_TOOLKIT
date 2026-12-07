# DATA_PIPELINE: reports → missed/overcalled → existing check → unarchive → OCI download

`/raid/karthika/DATA_PIPELINE`, linked from `~/DATA_PIPELINE`. Everything this needs is in this folder: the code, `pylib/` (oci, psycopg2, pydicom) and `config/`.

## Credentials
Not part of this repository; kept privately on the machine.

## Rules this pipeline follows
- DICOM comes only from OCI `secure-dcm` by direct GET. It never uses the 5C download API or YOTTA.
- Before anything is downloaded, it checks `/raid/data` (ct/, mri/, ct_abdomen/, …) and `/raid/karthika/MRI_BRAIN/MRI_DATA`. A study already present, matched by study_id **or** study_iuid, is skipped.
- New data goes to `/raid/data/<ct|mri>/<job name>/<study_id>/<series>/<instance>.dcm`.
- Restores (unarchive) are only sent when you run `restore.py --send` yourself. Studies dated before 2023-11-15 never restore.

## Steps
```bash
cd ~/DATA_PIPELINE

# 0. find the study-type names
python3 -I reports.py --list-types "CT Abdomen"

# 1. reports: every VARADHI version for the chosen types + pathology text match
python3 -I reports.py --name ct_fatty_liver --types-regex "^CT (Abdomen|KUB)" --type-query CT \
       --terms "fatty liver;hepatic steatosis;fatty infiltration" --from 2025-01-01 --to 2026-11-15
#    or for a list of ids:  --ids-file ids.txt   (one id per line, or a CSV with study_id)
#  -> jobs/<name>/latest.csv             one row per study, label POS / NEG / NEGATED + evidence sentence
#  -> jobs/<name>/missed_overcalled.csv  first vs last report version: MISSED (NEG→POS) / OVERCALLED (POS→NEG),
#                                        tier A = other radiologist or rework, B = same radiologist self-edit

# 2. (optional) what is already on disk
python3 -I check_existing.py jobs/ct_fatty_liver/latest.csv

# 3. cohort: filter, skip existing, find the OCI path + storage tier (read-only)
python3 -I prep.py ct_fatty_liver --source latest --label POS --since 2024-01-01 --limit 500
python3 -I prep.py ct_fatty_mo --source /path/to/jobs/ct_fatty_liver/missed_overcalled.csv --kind MISSED,OVERCALLED --tier A
#  -> jobs/<name>/cohort.csv  (tier: InfrequentAccess = ready, Archive/Archived = needs restore, existing = skipped)

# 4. un-archive the archived ones (dry run first, then --send; ask before large batches)
python3 -I restore.py ct_fatty_liver
python3 -I restore.py ct_fatty_liver --send

# 5. download (cron every 5 min until DONE; restarts after crashes; the cron line removes itself when finished)
./cron.sh on ct_fatty_liver        # log: logs/ct_fatty_liver.log
./cron.sh list                     # running jobs
./cron.sh off ct_fatty_liver       # stop
#  -> jobs/<name>/status.csv       done / already_on_disk / restore_pending / restore_failed / needs_restore / not_in_oci / gave_up
#  -> jobs/<name>/series_meta.csv  one row per series (SeriesDescription, thickness, kernel, contrast, kVp, TR/TE, ...)
```

## How the steps work
- **VARADHI:** `created_at` is in seconds on old documents and milliseconds on new ones, so date filters are applied after export, never in `filter_by`. The export `filter_by` on `report_mod_study` is fuzzy, so results are post-filtered to the exact type names. Report text is JSON (Slate); `common.report_text` flattens it.
- **Term match:** whole phrase, after normalising spelling (ischaemic, haemorrhage, oedema, infract, restricted diffusion). A term counts as negated when a cue (no / not / without / no evidence of / rule out …) comes before it in the same sentence, or the sentence continues "… is not …".
- **Missed/overcalled:** placeholder and very short versions are dropped. Only the first and last remaining versions are compared.
- **Restore:** `restore.py` records each request in `jobs/<name>/restore.json`. `download.py` checks one object per study each pass, re-sends the restore once after 3 h, and marks the study `restore_failed` after 48 h. In the 2026-11-06 MRI test, 934/938 came back within about 1 h.
- **Existing check:** `check_existing.py` treats as "already have" any folder or file named by study_id or iuid (empty folders are ignored), plus `manifest*.csv` rows whose status is ok/done/downloaded. `xray/` is skipped because its files are named by hash. The index is rebuilt before every download pass and takes about 6 s.

Old single-purpose version: `/raid/karthika/MRI_BRAIN/pipeline` (MRI brain week + missed/overcalled cohorts).
