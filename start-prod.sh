#!/usr/bin/env bash
set -e

# Change directory to script directory
cd "$(dirname "$0")"

# Activate virtual environment
if [ -d "venv" ]; then
    source venv/bin/activate
else
    echo "Virtual environment 'venv' not found. Please create one with: python3 -m venv venv"
    exit 1
fi

echo "Starting Gemini FMCMS in Production Mode (Gunicorn + 4 Uvicorn Workers)..."
exec gunicorn -c gunicorn_conf.py app.main:app
