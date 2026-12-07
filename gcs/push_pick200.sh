#!/bin/bash
# Upload each linked study folder (DICOM only) to gs://dicom5c-annotation-gcp/MODEL_VALIDATION/CT/gen_annotations/<study_id>/
DST=gs://dicom5c-annotation-gcp/MODEL_VALIDATION/CT/gen_annotations
SRC=/raid/data/ct/ct_thorax_pick200
LOG=/raid/karthika/GEN_ANNO/upload/push.log
up() {
  s=$1; p=$(readlink -f $SRC/$s)
  [ -f /raid/karthika/GEN_ANNO/upload/done/$s ] && return
  if gcloud storage rsync -r -x '(^|.*/)\..*|.*\.part$' "$p" "$DST/$s" >/dev/null 2>>$LOG.err; then
    touch /raid/karthika/GEN_ANNO/upload/done/$s; echo "$(date +%T) ok $s" >> $LOG
  else echo "$(date +%T) FAIL $s" >> $LOG; fi
}
export -f up; export DST SRC LOG
mkdir -p /raid/karthika/GEN_ANNO/upload/done
ls $SRC | xargs -P 12 -I{} bash -c 'up {}'
gcloud storage cp /raid/karthika/GEN_ANNO/results/ct_thorax_pathologies/ct_thorax_pick200_cases.csv \
  /raid/karthika/GEN_ANNO/results/ct_thorax_pathologies/ct_thorax_pick200_standard_counts.csv \
  /raid/karthika/GEN_ANNO/results/ct_thorax_pathologies/ct_thorax_STANDARD_LIST_final.csv $DST/ >>$LOG 2>&1
echo "$(date +%T) PASS DONE $(ls /raid/karthika/GEN_ANNO/upload/done | wc -l) studies" >> $LOG
