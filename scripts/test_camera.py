"""
scripts/test_camera.py - Kiem tra nhanh Camera Module 3 hoac file MP4 truoc khi chay he thong chinh.
Chay tu thu muc goc du an: python scripts/test_camera.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
from camera_source import CameraSource


def main():
    cam = CameraSource()
    cam.start()
    frame = cam.read()
    cam.stop()

    if frame is None:
        print("LOI: Khong doc duoc khung hinh nao!")
        sys.exit(1)

    out_file = "test_snapshot.jpg"
    cv2.imwrite(out_file, frame)
    print(f"THANH CONG! Da chup 1 anh kich thuoc {frame.shape[1]}x{frame.shape[0]} -> luu tai {out_file}")


if __name__ == "__main__":
    main()
