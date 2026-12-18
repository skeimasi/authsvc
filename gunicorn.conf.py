"""Gunicorn configuration (production). Everything tunable via environment variables."""

import multiprocessing
import os

bind = os.environ.get("GUNICORN_BIND", "0.0.0.0:8000")
workers = int(os.environ.get("WEB_CONCURRENCY", min(2 * multiprocessing.cpu_count() + 1, 9)))
threads = int(os.environ.get("GUNICORN_THREADS", 1))
timeout = int(os.environ.get("GUNICORN_TIMEOUT", 30))
graceful_timeout = 30
keepalive = 5
max_requests = 2000          # recycle workers to bound memory growth
max_requests_jitter = 200
worker_tmp_dir = "/dev/shm"  # heartbeat files in memory (avoids slow container overlay disks)
accesslog = None             # one request line is already logged (with request id) by the app
errorlog = "-"
loglevel = os.environ.get("GUNICORN_LOG_LEVEL", "info")
