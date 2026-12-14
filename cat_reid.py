"""
cat_reid.py - Phat hien meo (YOLO11n/YOLOv8n) & Nhan dien dung tung con meo (Multi-Cat Re-ID).
Ket hop vector dac trung MobileNetV3-Small + Bieu do mau HSV de phan biet ro tung con meo
tren CPU Raspberry Pi 5 ma khong can huan luyen lai mo hinh.
"""
import threading
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from config import settings
import database as db


class CatReIDEngine:
    def __init__(self):
        self._lock = threading.Lock()
        self._yolo = None
        self._embedder = None
        self._embedder_preprocess = None
        self._gallery: List[Dict[str, Any]] = []
        self._load_models()
        self.reload_gallery()

    def _load_models(self) -> None:
        # 1. Tai YOLO de loc rieng class 'cat' (COCO class 15)
        from ultralytics import YOLO

        print(f"[CatReID] Dang tai mo hinh YOLO: {settings.YOLO_MODEL} ...")
        self._yolo = YOLO(settings.YOLO_MODEL)

        # 2. Tai MobileNetV3-Small nhe cho trich xuat dac trung Re-ID
        try:
            import torch
            import torchvision.models as models

            torch.set_num_threads(2)  # Giu CPU Pi 5 mat me, khong gianh luong voi Web Server
            weights = models.MobileNet_V3_Small_Weights.DEFAULT
            backbone = models.mobilenet_v3_small(weights=weights)
            backbone.classifier = torch.nn.Identity()
            backbone.eval()
            self._embedder = backbone
            self._embedder_preprocess = weights.transforms()
            print("[CatReID] Da tai xong MobileNetV3-Small cho Re-ID.")
        except Exception as exc:
            print(f"[CatReID] Canh bao: Khong tai duoc MobileNetV3 ({exc}). Chuyen sang che do HSV Histogram.")
            self._embedder = None

    def reload_gallery(self) -> None:
        rows = db.get_all_pet_embeddings()
        gallery = []
        for r in rows:
            vec = np.asarray(r["embedding"], dtype=np.float32)
            norm = np.linalg.norm(vec)
            if norm > 0:
                vec = vec / norm
            gallery.append({"pet_id": r["pet_id"], "pet_name": r["pet_name"], "vec": vec})
        with self._lock:
            self._gallery = gallery
        print(f"[CatReID] Da nap {len(gallery)} mau anh thu cung tu SQLite.")

    def _hsv_descriptor(self, crop_bgr: np.ndarray) -> np.ndarray:
        """Trich xuat dac trung mau long meo bang bieu do HSV."""
        resized = cv2.resize(crop_bgr, (128, 128))
        hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 6, 4], [0, 180, 0, 256, 0, 256])
        vec = hist.flatten().astype(np.float32)
        norm = np.linalg.norm(vec)
        return vec / norm if norm > 0 else vec

    def compute_embedding(self, crop_bgr: np.ndarray) -> List[float]:
        """Ket hop embedding hinh thai (MobileNetV3) + mau long (HSV) thanh 1 vector chuan hoa."""
        hsv_vec = self._hsv_descriptor(crop_bgr)

        if self._embedder is not None and self._embedder_preprocess is not None:
            import torch
            from PIL import Image

            rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)
            pil_img = Image.fromarray(rgb)
            tensor = self._embedder_preprocess(pil_img).unsqueeze(0)
            with torch.inference_mode():
                deep_vec = self._embedder(tensor).squeeze(0).cpu().numpy().astype(np.float32)
            deep_norm = np.linalg.norm(deep_vec)
            if deep_norm > 0:
                deep_vec = deep_vec / deep_norm

            # Ghep trong so: 75% dac trung sau + 25% mau sac long
            combined = np.concatenate([deep_vec * 0.75, hsv_vec * 0.25])
        else:
            combined = hsv_vec

        total_norm = np.linalg.norm(combined)
        if total_norm > 0:
            combined = combined / total_norm
        return combined.tolist()

    def extract_embedding_from_uploaded_photo(self, img_bgr: np.ndarray) -> Tuple[List[float], bool]:
        """
        Dung khi chu tai anh meo len Web App:
        Tu dong cat vung chua con meo (neu YOLO phat hien) de loai bo nen phong,
        sau do tinh vector embedding.
        """
        h, w = img_bgr.shape[:2]
        crop = img_bgr
        detected_cat = False

        results = self._yolo.predict(
            source=img_bgr,
            classes=[settings.CAT_CLASS_ID],
            conf=0.25,
            imgsz=320,
            verbose=False,
        )
        if results and len(results[0].boxes) > 0:
            boxes = results[0].boxes.xyxy.cpu().numpy()
            areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
            best_box = boxes[int(np.argmax(areas))]
            x1, y1, x2, y2 = [int(v) for v in best_box]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            if (x2 - x1) > 20 and (y2 - y1) > 20:
                crop = img_bgr[y1:y2, x1:x2]
                detected_cat = True

        return self.compute_embedding(crop), detected_cat

    def match_pet(self, crop_bgr: np.ndarray) -> Tuple[str, float]:
        """So khop Cosine Similarity voi thu vien anh mau."""
        with self._lock:
            gallery = list(self._gallery)

        if not gallery:
            return "Unknown Cat", 0.0

        query = np.asarray(self.compute_embedding(crop_bgr), dtype=np.float32)

        best_per_pet: Dict[str, float] = {}
        for item in gallery:
            if item["vec"].shape != query.shape:
                continue
            sim = float(np.dot(query, item["vec"]))
            name = item["pet_name"]
            if name not in best_per_pet or sim > best_per_pet[name]:
                best_per_pet[name] = sim

        if not best_per_pet:
            return "Unknown Cat", 0.0

        best_name, best_score = max(best_per_pet.items(), key=lambda kv: kv[1])
        if best_score >= settings.REID_THRESHOLD:
            return best_name, best_score
        return "Unknown Cat", best_score

    def detect_and_identify(self, frame_bgr: np.ndarray) -> List[Dict[str, Any]]:
        """
        Phat hien tat ca meo trong frame va gan ten tung con.
        Tra ve: [{"bbox": [x1,y1,x2,y2], "conf": float, "pet_name": str, "reid_score": float}]
        """
        h, w = frame_bgr.shape[:2]
        results = self._yolo.predict(
            source=frame_bgr,
            classes=[settings.CAT_CLASS_ID],
            conf=settings.YOLO_CONF,
            imgsz=320,
            verbose=False,
        )

        detections: List[Dict[str, Any]] = []
        if not results or len(results[0].boxes) == 0:
            return detections

        boxes = results[0].boxes.xyxy.cpu().numpy()
        confs = results[0].boxes.conf.cpu().numpy()

        for box, conf in zip(boxes, confs):
            x1, y1, x2, y2 = [int(v) for v in box]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            if (x2 - x1) < 20 or (y2 - y1) < 20:
                continue

            crop = frame_bgr[y1:y2, x1:x2]
            pet_name, reid_score = self.match_pet(crop)
            detections.append(
                {
                    "bbox": [x1, y1, x2, y2],
                    "conf": float(conf),
                    "pet_name": pet_name,
                    "reid_score": round(reid_score, 3),
                }
            )

        return detections
