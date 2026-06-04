#!/usr/bin/env bash
set -e
echo "[Recon Scout] Installing server dependencies..."
sudo apt update
sudo apt install -y python3 python3-pip python3-venv
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
mkdir -p uploads
echo "[Recon Scout] Install complete."
echo "Run with: ./run.sh"
