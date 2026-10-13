#!/bin/bash
# RSS Feed Validation Script
# Runs weekly via cron

LOG_FILE=/opt/musemaniac/logs/validation_$(date +%Y%m%d_%H%M%S).log
mkdir -p /opt/musemaniac/logs

echo "Starting RSS validation at $(date)" | tee $LOG_FILE
cd /opt/musemaniac/scripts
python3 validate_rss_feeds.py --country Sweden --apply 2>&1 | tee -a $LOG_FILE
echo "Finished at $(date)" | tee -a $LOG_FILE

# Keep only last 10 log files
ls -t /opt/musemaniac/logs/*.log | tail -n +11 | xargs -r rm
