"""
scripts/test_camera.py - Test Camera Module 3 or an MP4 file before starting the system.
Run python scripts/test_camera.py from the project root.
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
        print("Error: Could not read any frames.")
        sys.exit(1)

    out_file = "test_snapshot.jpg"
    cv2.imwrite(out_file, frame)
    print(f"Success! Saved a {frame.shape[1]}x{frame.shape[0]} photo to {out_file}")


if __name__ == "__main__":
    main()
