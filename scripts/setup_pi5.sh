#!/usr/bin/env bash
set -e

echo "=== [1/5] Update the system and install FFmpeg and camera libraries ==="
sudo apt update
sudo apt install -y ffmpeg python3-venv python3-picamera2 libopenblas-dev

echo "=== [2/5] Create a Python virtual environment (--system-site-packages is required) ==="
python3 -m venv venv --system-site-packages
source venv/bin/activate

echo "=== [3/5] Install Python packages from requirements.txt ==="
pip install --upgrade pip
pip install -r requirements.txt

echo "=== [4/5] Create .env if it does not exist ==="
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env. Open it and set GEMINI_API_KEY."
fi

echo "=== [5/5] Setup complete! ==="
echo "Run these commands to start the system:"
echo "  source venv/bin/activate"
echo "  python main.py"
echo "Then open this address in your browser: http://$(hostname -I | awk '{print $1}'):8000"
