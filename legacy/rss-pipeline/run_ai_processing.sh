#!/bin/bash
cd /opt/musemaniac/scripts
python3 -u process_content_ai.py --apply > /opt/musemaniac/logs/ai_processing.log 2>&1
