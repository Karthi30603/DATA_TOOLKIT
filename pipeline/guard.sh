#!/bin/bash
# Cron guard for one job:  */5 * * * * /bin/bash /raid/karthika/DATA_TOOLKIT/pipeline/guard.sh <name>  # TOOLKIT_PIPELINE <name>
# Starts download.py <name> if it is not running; kills it if the log is silent for STALL_MIN minutes;
# when jobs/<name>/DONE exists it removes its own cron line.
P=/raid/karthika/DATA_TOOLKIT/pipeline; N="$1"; [ -z "$N" ] && exit 1
J=$P/jobs/$N; LOG=$P/logs/$N.log; STALL_MIN=45
mkdir -p $P/logs
exec 9>$J/.guard.lock; flock -n 9 || exit 0
if [ -f $J/DONE ]; then
  crontab -l 2>/dev/null | grep -v "# TOOLKIT_PIPELINE $N\$" | crontab -
  echo "[$(date '+%F %T')] guard: DONE, cron line removed" >> $LOG; exit 0
fi
pid=$(pgrep -f "download.py $N\$" | head -1)
if [ -n "$pid" ]; then
  age=$(( ( $(date +%s) - $(stat -c %Y $LOG) ) / 60 ))
  if [ $age -ge $STALL_MIN ]; then
    echo "[$(date '+%F %T')] guard: log silent ${age} min, killing $pid" >> $LOG
    pkill -9 -g $(ps -o pgid= $pid | tr -d ' ') ; pkill -9 -f "download.py $N\$"
  fi
  exit 0
fi
echo "[$(date '+%F %T')] guard: starting run" >> $LOG
cd $P && setsid nohup /usr/bin/python3 -I $P/download.py $N >> $LOG 2>&1 < /dev/null &
