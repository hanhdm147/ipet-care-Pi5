"""
highlight_recorder.py - Tu dong quay clip Vlog 10-15 giay (Hybrid AI):
- Duy tri Ring Buffer trong RAM luu 14 giay gan nhat duoi dang JPEG nen (cuc nhe RAM ~4-6MB).
- Khi meo xuat hien ro va het thoi gian cooldown, gui 4 khung hinh dai dien len Gemini Flash API
  de xac nhan hanh dong de thuong (cuon minh, duoi minh, liem tay, choi dua...).
- Xuat clip MP4 chuan H.264 (yuv420p + faststart) bang FFmpeg de phat muot tren moi trinh duyet.
"""
import collections
import json
import subprocess
import threading
import time
from datetime import datetime
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np

from config import HIGHLIGHTS_DIR, settings
import database as db


CUTE_ACTION_LABELS = {
    "curling_up": "Cuộn mình ngủ",
    "stretching": "Duỗi mình",
    "paw_licking": "Liếm tay / chân",
    "grooming": "Tự chải lông",
    "playing": "Chơi đùa đáng yêu",
}


class HighlightRecorder:
    def __init__(self, on_highlight_saved: Optional[Callable[[Dict[str, Any]], None]] = None):
        max_frames = int(settings.HIGHLIGHT_BUFFER_SEC * settings.TARGET_FPS)
        self._buffer: Deque[Tuple[float, bytes]] = collections.deque(maxlen=max_frames)
        self._buf_lock = threading.Lock()
        self._worker_busy = False
        self._last_analyze_ts = 0.0
        self._cat_visible_since: Optional[float] = None
        self._last_pet_name = "Unknown Cat"
        self._on_highlight_saved = on_highlight_saved

    def push_frame(self, frame_bgr: np.ndarray, detections: List[Dict[str, Any]]) -> None:
        """Nap khung hinh vao Ring Buffer va theo doi thoi gian meo xuat hien."""
        ok, enc = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ok:
            return

        now = time.time()
        with self._buf_lock:
            self._buffer.append((now, enc.tobytes()))

        if detections:
            best = max(
                detections,
                key=lambda d: (d["bbox"][2] - d["bbox"][0]) * (d["bbox"][3] - d["bbox"][1]),
            )
            self._last_pet_name = best["pet_name"]
            if self._cat_visible_since is None:
                self._cat_visible_since = now

            visible_sec = now - self._cat_visible_since
            since_last = now - self._last_analyze_ts

            if (
                visible_sec >= settings.highlight_min_cat_sec
                and since_last >= settings.highlight_cooldown_sec
                and not self._worker_busy
            ):
                self.trigger_analysis(pet_name=self._last_pet_name, force_save_if_no_key=False)
        else:
            self._cat_visible_since = None

    def trigger_analysis(
        self,
        pet_name: Optional[str] = None,
        force_save_if_no_key: bool = False,
    ) -> Dict[str, Any]:
        """Kich hoat luong nen phan tich Ring Buffer hien tai."""
        if self._worker_busy:
            return {"started": False, "message": "Đang phân tích clip trước đó, vui lòng chờ vài giây."}

        with self._buf_lock:
            snapshot = list(self._buffer)

        if len(snapshot) < max(15, settings.TARGET_FPS * 3):
            return {"started": False, "message": "Bộ đệm chưa đủ video (cần ít nhất 3 giây)."}

        self._worker_busy = True
        self._last_analyze_ts = time.time()
        chosen_pet = pet_name or self._last_pet_name or "Unknown Cat"

        t = threading.Thread(
            target=self._analyze_and_export_worker,
            args=(snapshot, chosen_pet, force_save_if_no_key),
            daemon=True,
        )
        t.start()
        return {"started": True, "message": f"Đang gửi {settings.HIGHLIGHT_KEYFRAMES} khung hình cho AI phân tích..."}

    def _call_gemini_vlm(self, keyframe_jpegs: List[bytes]) -> Dict[str, Any]:
        api_key = settings.GEMINI_API_KEY
        if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE":
            raise RuntimeError("Chua cau hinh GEMINI_API_KEY trong file .env")

        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        prompt = (
            "You are analyzing consecutive keyframes from a home pet camera watching a cat. "
            "Determine if the cat is performing a cute vlog-worthy behavior: "
            "'curling_up' (cuon minh), 'stretching' (duoi minh), 'paw_licking' (liem tay/chan), "
            "'grooming' (chai long), or 'playing' (choi dua). "
            "Respond ONLY with valid JSON in this exact format, no markdown:\n"
            '{"is_cute": true/false, "action": "curling_up|stretching|paw_licking|grooming|playing|none", '
            '"confidence": 0.0-1.0, "caption": "1 short cute Vietnamese vlog caption under 12 words"}'
        )

        contents: List[Any] = [prompt]
        for jpg in keyframe_jpegs:
            contents.append(types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))

        response = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
            ),
        )
        raw_text = (response.text or "").strip()
        if raw_text.startswith("```"):
            raw_text = raw_text.strip("`").replace("json", "", 1).strip()
        return json.loads(raw_text)

    def _export_mp4_ffmpeg(self, frames: List[Tuple[float, bytes]], out_path: str) -> float:
        """Xuat danh sach khung hinh JPEG thanh MP4 chuan H.264 de xem truc tiep tren Web/Mobile."""
        if len(frames) < 2:
            return 0.0

        duration = max(1.0, frames[-1][0] - frames[0][0])
        actual_fps = max(5.0, min(30.0, len(frames) / duration))

        cmd = [
            "ffmpeg",
            "-y",
            "-f", "image2pipe",
            "-vcodec", "mjpeg",
            "-r", f"{actual_fps:.2f}",
            "-i", "-",
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-crf", "26",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            out_path,
        ]
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            assert proc.stdin is not None
            for _, jpg_bytes in frames:
                proc.stdin.write(jpg_bytes)
            proc.stdin.close()
            _, stderr = proc.communicate(timeout=45)
            if proc.returncode != 0:
                raise RuntimeError(f"FFmpeg loi (code {proc.returncode}): {stderr.decode(errors='ignore')[-300:]}")
        finally:
            if proc.poll() is None:
                proc.kill()

        return duration

    def _analyze_and_export_worker(
        self,
        snapshot: List[Tuple[float, bytes]],
        pet_name: str,
        force_save_if_no_key: bool,
    ) -> None:
        try:
            n = len(snapshot)
            k = min(settings.HIGHLIGHT_KEYFRAMES, n)
            indices = [int(i * (n - 1) / max(1, k - 1)) for i in range(k)]
            keyframes = [snapshot[idx][1] for idx in indices]

            result: Dict[str, Any]
            if settings.GEMINI_API_KEY and settings.GEMINI_API_KEY != "YOUR_GEMINI_API_KEY_HERE":
                result = self._call_gemini_vlm(keyframes)
                print(f"[Highlight] Gemini VLM ket qua: {result}")
            elif force_save_if_no_key:
                result = {
                    "is_cute": True,
                    "action": "playing",
                    "confidence": 0.99,
                    "caption": f"Khoảnh khắc dễ thương của {pet_name} (Demo Offline)",
                }
            else:
                print("[Highlight] Bo qua phan tich vi chua dien GEMINI_API_KEY trong .env.")
                return

            is_cute = bool(result.get("is_cute", False))
            action = str(result.get("action", "none"))
            conf = float(result.get("confidence", 0.0))
            caption = str(result.get("caption", "")).strip()

            if not is_cute or action == "none" or conf < settings.HIGHLIGHT_MIN_CONF:
                return

            if not caption:
                caption = f"{pet_name} đang {CUTE_ACTION_LABELS.get(action, action).lower()}!"

            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_pet = "".join(c if c.isalnum() else "_" for c in pet_name)
            video_filename = f"{stamp}_{safe_pet}_{action}.mp4"
            thumb_filename = f"{stamp}_{safe_pet}_{action}.jpg"

            video_path = str(HIGHLIGHTS_DIR / video_filename)
            thumb_path = str(HIGHLIGHTS_DIR / thumb_filename)

            duration = self._export_mp4_ffmpeg(snapshot, video_path)
            with open(thumb_path, "wb") as f:
                f.write(snapshot[len(snapshot) // 2][1])

            record = db.create_highlight(
                pet_name=pet_name,
                action_type=action,
                caption=caption,
                video_filename=video_filename,
                thumbnail_filename=thumb_filename,
                duration_sec=duration,
            )
            print(f"[Highlight] Da luu clip Vlog: {video_filename} ({duration:.1f}s)")
            if self._on_highlight_saved:
                self._on_highlight_saved(record)

        except Exception as exc:
            print(f"[Highlight] Loi khi phan tich/xuat clip: {exc}")
        finally:
            self._worker_busy = False
