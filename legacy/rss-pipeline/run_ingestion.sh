#!/bin/bash
# RSS Content Ingestion wrapper script
# Called by cron daily

LOG_DIR="/opt/musemaniac/logs"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
LOG_FILE="${LOG_DIR}/ingestion_${TIMESTAMP}.log"

cd /opt/musemaniac/scripts
python3 ingest_rss_content.py --apply > "$LOG_FILE" 2>&1

# Keep only last 14 days of ingestion logs
find "$LOG_DIR" -name 'ingestion_*.log' -mtime +14 -delete
