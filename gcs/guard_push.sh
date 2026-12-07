#!/bin/bash
# cron: link newly-downloaded studies, push any not yet uploaded; remove own cron line when all 200 uploaded
pgrep -f push_pick200.sh >/dev/null && exit 0
python3 -I /raid/karthika/DATA_TOOLKIT/cohorts/thorax_pick200_links.py >> /raid/karthika/GEN_ANNO/upload/push.log 2>&1
/raid/karthika/DATA_TOOLKIT/gcs/push_pick200.sh
if [ "$(ls /raid/karthika/GEN_ANNO/upload/done | wc -l)" -ge 200 ]; then
  crontab -l | grep -v '# GEN_ANNO_PUSH200' | crontab -
  echo "$(date +%T) ALL 200 UPLOADED - cron removed" >> /raid/karthika/GEN_ANNO/upload/push.log
fi
