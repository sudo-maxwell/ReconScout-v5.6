#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -d "venv" ]; then
  ./install.sh
fi
source venv/bin/activate
python3 server_gui.py
