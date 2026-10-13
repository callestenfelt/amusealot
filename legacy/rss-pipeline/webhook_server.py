#!/usr/bin/env python3
"""Simple webhook server to trigger RSS validation and content ingestion."""

from http.server import HTTPServer, BaseHTTPRequestHandler
import subprocess
import json
import threading
import os
from datetime import datetime

LOG_DIR = '/opt/musemaniac/logs'

class WebhookHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/validate':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            
            # Run validation in background
            def run_validation():
                subprocess.run(['/opt/musemaniac/scripts/run_validation.sh'])
            
            thread = threading.Thread(target=run_validation)
            thread.start()
            
            response = {'status': 'started', 'message': 'RSS validation started in background'}
            self.wfile.write(json.dumps(response).encode())
            
        elif self.path == '/ingest':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            
            # Run ingestion in background
            def run_ingestion():
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                log_file = f'{LOG_DIR}/ingestion_{timestamp}.log'
                with open(log_file, 'w') as f:
                    subprocess.run(
                        ['python3', '/opt/musemaniac/scripts/ingest_rss_content.py', '--apply'],
                        stdout=f,
                        stderr=subprocess.STDOUT,
                        cwd='/opt/musemaniac/scripts'
                    )
            
            thread = threading.Thread(target=run_ingestion)
            thread.start()
            
            response = {'status': 'started', 'message': 'RSS content ingestion started in background'}
            self.wfile.write(json.dumps(response).encode())
            
        elif self.path == '/status':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            response = {'status': 'ok', 'service': 'musemaniac-webhook', 'endpoints': ['/status', '/validate', '/ingest']}
            self.wfile.write(json.dumps(response).encode())
            
        else:
            self.send_response(404)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            response = {'error': 'Not found', 'endpoints': ['/status', '/validate', '/ingest']}
            self.wfile.write(json.dumps(response).encode())
    
    def log_message(self, format, *args):
        pass  # Suppress default logging

if __name__ == '__main__':
    os.makedirs(LOG_DIR, exist_ok=True)
    server = HTTPServer(('0.0.0.0', 5679), WebhookHandler)
    print('Webhook server running on port 5679')
    server.serve_forever()
