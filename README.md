# iPET CARE
## Course information
- Course number: BA5077
- Course name: AIoT產品發展實作 AIoT Product Development
- Instructors: 劉書銘, 陳炫碩
- Group: Group 5
- Presentation: [docs/iPET_CARE_Presentation.pptx](docs/iPET_CARE_Presentation.pptx)

| Student ID | Name |
|---|---|
| 115481602 | Huynh Dang Minh Han 黃鄧明欣 |
| 115481603 | Le Thi Thuy Duong 黎氏垂楊 |
| 115481605 | Nguyen Hoang Linh 阮皇伶 |
| 115481601 | Arjun 安亞駿 |
| 113401504 | Melissa 孫翊馨 |

iPET CARE is an AIoT pet-care camera built on a Raspberry Pi 5 with Camera Module 3. The Pi detects cats with YOLO, tells individual cats apart (multi-cat re-identification with MobileNetV3 + colour histograms), watches "no-go" danger zones and litter-box zones that the owner draws on the live image, raises a full-screen alarm on the owner's phone, and saves short 10–15 s highlight clips chosen by Gemini Vision. The owner uses a mobile-first web app (Today, Pets, Live, Forum, Alerts, Account) served directly by the Pi.

## Architecture

```mermaid
flowchart LR
    CAM["Pi Camera Module 3<br/>or MP4 file"] --> SRC["camera_source.py"]
    SRC --> REID["cat_reid.py<br/>YOLO + Re-ID"]
    REID --> ZONE["zone_monitor.py<br/>danger / litter zones"]
    REID --> HL["highlight_recorder.py<br/>Gemini + ffmpeg clips"]
    ZONE --> DB[("SQLite<br/>data/ipet_care.db")]
    HL --> DB
    DB --> API["main.py<br/>FastAPI :8000"]
    ZONE -- "WebSocket /ws alarms" --> API
    API -- "static/index.html, /api/*, /video_feed (MJPEG)" --> UI["Web app on phone / laptop"]
```

## Quick demo (no hardware)

### A. Browser-only demo (simulated camera)

`docs/index.html` is a stand-alone version of the app with a simulated camera and sample pets. It does not talk to the Pi.

- Double-click `docs/index.html`, or serve it:
  - Windows PowerShell: `python -m http.server 8000 --directory docs`
  - Linux/macOS: `python3 -m http.server 8000 --directory docs`
  - then open http://localhost:8000
- GitHub Pages: Settings > Pages > Build and deployment > Deploy from a branch > `main` / `/docs`.

This page uses `window.claude` (the Claude runtime) to save pets and forum posts. Outside the Claude environment it runs in demo mode: the simulated camera works, data is not saved, and the forum shows a sign-in message.

### B. Real backend on a laptop, with a video file instead of the camera

Needs Python 3.11 (numpy is pinned below 2.0), internet on first run (model weights download), and `ffmpeg` on PATH for clip export.

Windows PowerShell:
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# In .env set VIDEO_SOURCE=video and copy a cat video to data/videos/sample_cat.mp4
python main.py
```

Linux/macOS:
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# In .env set VIDEO_SOURCE=video and copy a cat video to data/videos/sample_cat.mp4
python main.py
```

Open http://localhost:8000. The live camera, Re-ID and zone alarms need the Pi camera or a video file; the browser demo in A is simulated.

## Run on Raspberry Pi 5

You need: Raspberry Pi 5 with Raspberry Pi OS (Bookworm, 64-bit), Camera Module 3, internet, and a Gemini API key (free at https://aistudio.google.com/apikey).

**Step 1. Connect the camera.** Turn off the Pi, connect Camera Module 3 to the CAM port, then turn the Pi on. Check it with:
```bash
rpicam-hello --list-cameras
```

**Step 2. Download the code.**
```bash
git clone https://github.com/hanhdm147/ipet-care-Pi5.git ipet-care
cd ipet-care
```

**Step 3. Install everything.** The script installs ffmpeg, picamera2 and the Python packages, creates `venv` and copies `.env.example` to `.env`. It takes about 10–20 minutes.
```bash
chmod +x scripts/setup_pi5.sh
./scripts/setup_pi5.sh
```

**Step 4. Add your Gemini key.** Open `.env`, replace `YOUR_GEMINI_API_KEY_HERE` with your key, keep `VIDEO_SOURCE=picamera`, then save (Ctrl+O, Enter, Ctrl+X).
```bash
nano .env
```

**Step 5. Test (optional).**
```bash
source venv/bin/activate
python scripts/test_camera.py   # saves test_snapshot.jpg
python scripts/test_gemini.py   # checks the Gemini key
```

**Step 6. Start the app.** The first run downloads the YOLO and MobileNetV3 models.
```bash
source venv/bin/activate
python main.py
```

**Step 7. Open the app.** Find the Pi's IP with `hostname -I`. On a phone or laptop on the same Wi-Fi, open `http://<pi-ip>:8000`. Tap "Alarm sound" once so the browser can play the alarm.

Notes: the setup script creates the virtual environment with `--system-site-packages` so `python3-picamera2` works. No autostart service is included yet.

## Configuration (`.env`)

Copy `.env.example` to `.env`. Never commit `.env`.

| Variable | Default | Meaning |
|---|---|---|
| `VIDEO_SOURCE` | `picamera` | `picamera` (Camera Module 3) or `video` (MP4 file) |
| `VIDEO_PATH` | `data/videos/sample_cat.mp4` | MP4 used when `VIDEO_SOURCE=video` |
| `DEMO_MODE` | `True` | Short thresholds for class demos (3 visits in 2 min, still for 10 s) instead of real ones (3 visits in 8 h, still for 5 min) |
| `GEMINI_API_KEY` | placeholder | Google Gemini key for highlight clips |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model name |
| `FRAME_WIDTH` / `FRAME_HEIGHT` | `640` / `480` | Processing resolution |
| `TARGET_FPS` | `12` | Frame rate limit |
| `YOLO_MODEL` | `yolo11n.pt` | YOLO weights (downloaded automatically) |
| `YOLO_CONF` | `0.40` | Detection confidence |
| `REID_THRESHOLD` | `0.62` | Similarity needed to name a cat |
| `DETECT_EVERY_N_FRAMES` | `2` | Run detection every N frames |
| `SERVER_HOST` / `SERVER_PORT` | `0.0.0.0` / `8000` | Web server address |

## Folder structure

```
ipet-care/
  main.py                FastAPI server: web app, REST API, MJPEG stream, WebSocket alarms
  config.py              Settings loaded from .env, data folder paths
  camera_source.py       Camera Module 3 (picamera2) or MP4 file input
  cat_reid.py            YOLO cat detection and per-cat re-identification
  zone_monitor.py        Danger and litter zone logic, alarm thresholds
  highlight_recorder.py  Rolling buffer, Gemini classification, MP4 export with ffmpeg
  database.py            SQLite storage (pets, zones, events, alerts, clips, forum)
  static/index.html      Web app served by the Pi (talks to /api, /video_feed, /ws)
  data/                  Runtime data (database, photos, clips); only empty folders are committed
  scripts/               setup_pi5.sh, test_camera.py, test_gemini.py
  docs/                  Browser-only demo (index.html), change log, original Vietnamese README
  requirements.txt       Python packages
  .env.example           Configuration template
  .gitattributes         Keeps shell scripts with LF line endings
```

## Large files

None are stored in the repository. `yolo11n.pt` (YOLO) and the MobileNetV3-Small weights are downloaded automatically on the first run. Uploaded pet photos, clips and the database are created in `data/` on the device and are ignored by Git.

## Known limitations

- The live camera, Re-ID and alarms need the Pi (or a video file); the GitHub Pages demo is simulated.
- No sign-in: anyone on the same network who knows the address can open the app.
- Browsers only play the alarm sound after a tap ("Alarm sound" button); phone vibration depends on the browser.
- Highlight clips need a Gemini API key; "Save test clip" works without one.
- Fonts load from Google Fonts; without internet the app falls back to system fonts.

## Credits and licence

Course project for AIoT product development. Author: <Group 5 (see Course information)>. Uses Ultralytics YOLO, PyTorch/torchvision, OpenCV, FastAPI and Google Gemini. No licence file has been added yet.
