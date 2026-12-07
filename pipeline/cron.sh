#!/bin/bash
# python-free helper:  cron.sh on <name>  |  cron.sh off <name>  |  cron.sh list
P=/raid/karthika/DATA_TOOLKIT/pipeline; act=$1; N=$2
case $act in
  on)  [ -f $P/jobs/$N/cohort.csv ] || { echo "run prep.py $N first"; exit 1; }
       rm -f $P/jobs/$N/DONE
       (crontab -l 2>/dev/null | grep -v "# TOOLKIT_PIPELINE $N\$"; echo "*/5 * * * * /bin/bash $P/guard.sh $N >/dev/null 2>&1  # TOOLKIT_PIPELINE $N") | crontab -
       /bin/bash $P/guard.sh $N; echo "cron on for $N; log: $P/logs/$N.log" ;;
  off) crontab -l 2>/dev/null | grep -v "# TOOLKIT_PIPELINE $N\$" | crontab -; pkill -f "download.py $N\$"; echo "cron off for $N" ;;
  list) crontab -l 2>/dev/null | grep "TOOLKIT_PIPELINE" ;;
  *) echo "usage: cron.sh on|off <name> | cron.sh list" ;;
esac
