"""
camera_source.py - Lop truu tuong nguon video (Dual Input):
- "picamera": Raspberry Pi Camera Module 3 qua thu vien picamera2 (ho tro Continuous Autofocus).
- "video": Doc file .mp4 co san (tu dong lap lai khi het video) phuc vu test & demo.
"""
import os
import time
from typing import Optional

import cv2
import numpy as np

from config import settings


class CameraSource:
    def __init__(self):
        self.mode = settings.VIDEO_SOURCE
        self.width = settings.FRAME_WIDTH
        self.height = settings.FRAME_HEIGHT
        self.target_fps = settings.TARGET_FPS
        self._picam2 = None
        self._cap = None
        self._last_frame_time = 0.0
        self._opened = False

    def start(self) -> None:
        if self.mode == "picamera":
            self._start_picamera()
        else:
            self._start_video_file()
        self._opened = True

    def _start_picamera(self) -> None:
        try:
            from picamera2 import Picamera2
            from libcamera import controls
        except ImportError as exc:
            raise RuntimeError(
                "Khong tim thay 'picamera2'. Hay chac chan ban da tao venv voi co "
                "'--system-site-packages' tren Raspberry Pi OS, hoac doi VIDEO_SOURCE=video trong .env."
            ) from exc

        self._picam2 = Picamera2()
        config = self._picam2.create_video_configuration(
            main={"size": (self.width, self.height), "format": "RGB888"}
        )
        self._picam2.configure(config)
        self._picam2.start()

        # Kich hoat lay net tu dong lien tuc cho Camera Module 3 (neu ho tro)
        try:
            self._picam2.set_controls({"AfMode": controls.AfModeEnum.Continuous})
        except Exception:
            pass

        time.sleep(0.5)
        print(f"[CameraSource] Da khoi dong Pi Camera Module 3 ({self.width}x{self.height})")

    def _start_video_file(self) -> None:
        path = settings.VIDEO_PATH
        if not os.path.exists(path):
            raise FileNotFoundError(
                f"Khong tim thay file video demo tai: {path}. "
                "Hay chep 1 file .mp4 vao thu muc data/videos/ va cap nhat VIDEO_PATH trong .env."
            )
        self._cap = cv2.VideoCapture(path)
        if not self._cap.isOpened():
            raise RuntimeError(f"Khong the mo file video: {path}")
        print(f"[CameraSource] Da mo nguon video MP4: {path}")

    def read(self) -> Optional[np.ndarray]:
        if not self._opened:
            self.start()

        # Gioi han FPS on dinh de khong qua tai CPU Pi 5
        min_interval = 1.0 / max(1, self.target_fps)
        elapsed = time.time() - self._last_frame_time
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        self._last_frame_time = time.time()

        if self.mode == "picamera" and self._picam2 is not None:
            frame = self._picam2.capture_array()
            if frame is None:
                return None
            return frame

        if self._cap is not None:
            ok, frame = self._cap.read()
            if not ok:
                # Tu dong tua ve dau khi het video demo
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self._cap.read()
                if not ok:
                    return None
            if frame.shape[1] != self.width or frame.shape[0] != self.height:
                frame = cv2.resize(frame, (self.width, self.height))
            return frame

        return None

    def stop(self) -> None:
        if self._picam2 is not None:
            try:
                self._picam2.stop()
                self._picam2.close()
            except Exception:
                pass
            self._picam2 = None

        if self._cap is not None:
            self._cap.release()
            self._cap = None

        self._opened = False
