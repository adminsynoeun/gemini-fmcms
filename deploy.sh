#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_NAME="gemini-fmcms"

echo "=========================================================="
echo " Deploying Gemini FMCMS Production Service ($SERVICE_NAME)"
echo "=========================================================="

cd "$SCRIPT_DIR"

# 1. Update Python dependencies
echo "[1/4] Installing / updating production dependencies..."
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt

# 2. Run automated test suite to ensure health before deploying
echo "[2/4] Running automated test verification..."
./venv/bin/pytest tests/ -q

# 3. Stop existing manual development processes if running on port 8090
echo "[3/5] Checking for existing development server on port 8090..."
if lsof -ti:8090 >/dev/null 2>&1; then
    echo "Stopping existing process on port 8090..."
    fuser -k 8090/tcp 2>/dev/null || true
    sleep 1
fi

# 4. Install or update systemd service unit
echo "[4/5] Installing systemd service unit to /etc/systemd/system/${SERVICE_NAME}.service..."
sudo cp "$SCRIPT_DIR/gemini-fmcms.service" "/etc/systemd/system/${SERVICE_NAME}.service"
sudo systemctl daemon-reload

# 5. Enable and restart systemd service
echo "[5/5] Enabling and restarting ${SERVICE_NAME}.service..."
sudo systemctl enable "${SERVICE_NAME}"
sudo systemctl restart "${SERVICE_NAME}"

echo ""
echo "=========================================================="
echo " Deployment successful!"
echo " Service Status:"
echo "=========================================================="
sudo systemctl status "${SERVICE_NAME}" --no-pager
