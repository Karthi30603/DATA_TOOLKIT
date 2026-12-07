#!/bin/bash
# Fetch live annotations from gs://core-annotation-data/annotations/<study_id>/<user_id>/<ms_ts>-<uuid>.json
# into GEN_ANNO/live_annotations/annotations (incremental: rsync only copies new/changed files), then count per pathology.
# gcloud account: ai-labelstudio@c-network-2026 (read-only use).
set -e
R=/raid/karthika/GEN_ANNO/live_annotations
mkdir -p $R && cd $R
gcloud storage ls -l -r 'gs://core-annotation-data/annotations/**' > listing.txt 2> listing.err || true
echo "files in bucket: $(grep -c '\.json$' listing.txt)"
gcloud storage rsync -r gs://core-annotation-data/annotations ./annotations > cp.log 2>&1
echo "local json: $(find annotations -name '*.json' | wc -l)  size: $(du -sh annotations | cut -f1)"
python3 /raid/karthika/DATA_TOOLKIT/live_annotations/live_annotation_counts.py | tail -3
