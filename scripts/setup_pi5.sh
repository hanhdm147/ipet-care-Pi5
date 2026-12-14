#!/usr/bin/env bash
set -e

echo "=== [1/5] Cap nhat he thong & cai dat FFmpeg + thu vien camera ==="
sudo apt update
sudo apt install -y ffmpeg python3-venv python3-picamera2 libopenblas-dev

echo "=== [2/5] Tao moi truong ao Python (bat buoc co --system-site-packages) ==="
python3 -m venv venv --system-site-packages
source venv/bin/activate

echo "=== [3/5] Cai dat thu vien Python tu requirements.txt ==="
pip install --upgrade pip
pip install -r requirements.txt

echo "=== [4/5] Tao file .env neu chua co ==="
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Da tao file .env. Hay mo .env va dien GEMINI_API_KEY cua ban!"
fi

echo "=== [5/5] Hoan tat! ==="
echo "De chay he thong:"
echo "  source venv/bin/activate"
echo "  python main.py"
echo "Sau do mo trinh duyet tai: http://$(hostname -I | awk '{print $1}'):8000"
