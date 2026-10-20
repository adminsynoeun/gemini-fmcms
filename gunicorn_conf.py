"""Production Gunicorn + Uvicorn worker configuration for Gemini FMCMS."""

import multiprocessing
import os

# Server socket
bind = os.getenv("GUNICORN_BIND", "0.0.0.0:8090")
backlog = 2048

# Worker processes
# For CPU-bound/I-O tasks on 4 cores, 2-4 workers provides high throughput without overloading memory
workers = int(os.getenv("GUNICORN_WORKERS", "4"))
worker_class = "uvicorn.workers.UvicornWorker"
worker_connections = 1000
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
keepalive = 5

# Restart workers periodically to prevent memory leaks
max_requests = 2000
max_requests_jitter = 200

# Logging
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info")
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" (%(L)ss)'

# Process naming
proc_name = "gemini-fmcms"
