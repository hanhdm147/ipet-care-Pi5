"""
main.py - Backend FastAPI + WebSocket + AI Camera Pipeline cho iPET CARE (Raspberry Pi 5).
Phuc vu truc tiep giao dien mobile-first iPET CARE App (static/index.html) tai http://<IP_PI>:8000
"""
import asyncio
import json
import threading
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from camera_source import CameraSource
from cat_reid import CatReIDEngine
from config import BASE_DIR, FORUM_DIR, HIGHLIGHTS_DIR, PETS_DIR, settings
import database as db
from highlight_recorder import HighlightRecorder
from zone_monitor import ZoneMonitor


class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, payload: Dict[str, Any]) -> None:
        dead = []
        for ws in list(self.active_connections):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    def broadcast_threadsafe(self, payload: Dict[str, Any]) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(payload), self._loop)


ws_manager = ConnectionManager()


class PetCareEngine:
    def __init__(self):
        self.camera = CameraSource()
        self.reid = CatReIDEngine()
        self.zone_monitor = ZoneMonitor()
        self.highlight_recorder = HighlightRecorder(
            on_highlight_saved=lambda rec: ws_manager.broadcast_threadsafe(
                {"type": "highlight_ready", "data": rec}
            )
        )
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._frame_lock = threading.Lock()
        self._latest_jpeg: Optional[bytes] = None
        self._fps: float = 0.0
        self._last_detections: List[Dict[str, Any]] = []
        self._last_seen_map: Dict[str, float] = {}
        self._error_message: Optional[str] = None

    def start(self) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=3)
        self.camera.stop()

    def get_latest_jpeg(self) -> Optional[bytes]:
        with self._frame_lock:
            return self._latest_jpeg

    def get_status(self) -> Dict[str, Any]:
        now = time.time()
        in_view = [d["pet_name"] for d in self._last_detections]
        return {
            "fps": round(self._fps, 1),
            "demo_mode": settings.DEMO_MODE,
            "video_source": settings.VIDEO_SOURCE,
            "frame_width": settings.FRAME_WIDTH,
            "frame_height": settings.FRAME_HEIGHT,
            "active_cats": in_view,
            "active_zones_by_pet": self.zone_monitor.get_active_zone_status(),
            "last_seen_sec_ago": {
                k: round(now - ts, 1) for k, ts in self._last_seen_map.items()
            },
            "gemini_configured": bool(
                settings.GEMINI_API_KEY and settings.GEMINI_API_KEY != "YOUR_GEMINI_API_KEY_HERE"
            ),
            "error": self._error_message,
        }

    def _run_loop(self) -> None:
        try:
            self.camera.start()
        except Exception as exc:
            self._error_message = str(exc)
            print(f"[Engine] LOI khoi dong camera: {exc}")
            return

        frame_idx = 0
        fps_t0 = time.time()
        fps_counter = 0

        while not self._stop_event.is_set():
            frame = self.camera.read()
            if frame is None:
                time.sleep(0.05)
                continue

            h, w = frame.shape[:2]
            frame_idx += 1

            if frame_idx % settings.DETECT_EVERY_N_FRAMES == 0 or not self._last_detections:
                self._last_detections = self.reid.detect_and_identify(frame)
                now_ts = time.time()
                for d in self._last_detections:
                    self._last_seen_map[d["pet_name"]] = now_ts

            self.highlight_recorder.push_frame(frame, self._last_detections)

            new_alerts, new_events = self.zone_monitor.update(self._last_detections, w, h)
            for alert in new_alerts:
                ws_manager.broadcast_threadsafe({"type": "alarm", "data": alert})
            for evt in new_events:
                ws_manager.broadcast_threadsafe({"type": "zone_event", "data": evt})

            vis = self.zone_monitor.draw_zones(frame.copy())
            for det in self._last_detections:
                x1, y1, x2, y2 = det["bbox"]
                pet_name = det["pet_name"]
                score = det["reid_score"]
                box_color = (80, 154, 63) if pet_name != "Unknown Cat" else (51, 130, 221)
                cv2.rectangle(vis, (x1, y1), (x2, y2), box_color, 3)

                foot = (int((x1 + x2) / 2), int(y2))
                cv2.circle(vis, foot, 5, (0, 255, 255), -1)

                label = f"{pet_name} ({score:.2f})" if score > 0 else f"{pet_name}"
                (tw, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
                cv2.rectangle(vis, (x1, max(0, y1 - 26)), (min(w, x1 + tw + 12), y1), box_color, -1)
                cv2.putText(
                    vis,
                    label,
                    (x1 + 6, max(18, y1 - 7)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (255, 255, 255),
                    2,
                    cv2.LINE_AA,
                )

            fps_counter += 1
            dt = time.time() - fps_t0
            if dt >= 1.0:
                self._fps = fps_counter / dt
                fps_counter = 0
                fps_t0 = time.time()

            mode_tag = "DEMO" if settings.DEMO_MODE else "REAL"
            cv2.rectangle(vis, (0, 0), (w, 28), (0, 0, 0), -1)
            cv2.putText(
                vis,
                f"iPET CARE Pi5 | {mode_tag} | {self._fps:.1f} FPS | {len(self._last_detections)} cat(s)",
                (10, 19),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.50,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )

            ok, jpeg = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
            if ok:
                with self._frame_lock:
                    self._latest_jpeg = jpeg.tobytes()


engine: Optional[PetCareEngine] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global engine
    db.init_db()
    ws_manager.set_loop(asyncio.get_running_loop())
    engine = PetCareEngine()
    engine.start()
    yield
    if engine:
        engine.stop()


app = FastAPI(title="iPET CARE Pi5 Camera + App API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/media/pets", StaticFiles(directory=str(PETS_DIR)), name="pets_media")
app.mount("/media/highlights", StaticFiles(directory=str(HIGHLIGHTS_DIR)), name="highlights_media")
app.mount("/media/forum", StaticFiles(directory=str(FORUM_DIR)), name="forum_media")


# ---------------- PYDANTIC SCHEMAS ----------------

class ZoneCreate(BaseModel):
    name: str
    zone_type: str
    points: List[List[float]]


class DemoToggle(BaseModel):
    demo_mode: bool


class PetUpdate(BaseModel):
    name: Optional[str] = None
    info: Optional[Dict[str, Any]] = None
    health: Optional[List[Dict[str, Any]]] = None
    reminders: Optional[List[Dict[str, Any]]] = None


class OwnerProfile(BaseModel):
    name: str = "Pet Owner"
    city: str = ""
    ename: str = ""
    ephone: str = ""
    vet: str = ""


class AppSettings(BaseModel):
    delivery: Dict[str, str]
    quiet: bool = True


class ForumReplyCreate(BaseModel):
    author: str = "Pet Owner"
    text: str


# ---------------- WEB UI & LIVE STREAM ----------------

@app.get("/")
async def index():
    return FileResponse(str(BASE_DIR / "static" / "index.html"))


@app.get("/video_feed")
async def video_feed():
    def _mjpeg_generator():
        while True:
            jpg = engine.get_latest_jpeg() if engine else None
            if jpg:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                )
            time.sleep(1.0 / max(1, settings.TARGET_FPS))

    return StreamingResponse(_mjpeg_generator(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


# ---------------- STATUS, DASHBOARD & CONFIG ----------------

@app.get("/api/status")
async def api_status():
    if not engine:
        raise HTTPException(status_code=503, detail="Engine not ready")
    return engine.get_status()


@app.get("/api/dashboard/today")
async def api_dashboard_today():
    return {
        "status": engine.get_status() if engine else {},
        "summary_by_pet": db.get_today_summary_by_pet(),
        "litter_stats": db.get_litter_stats_today(),
    }


@app.post("/api/config/demo")
async def api_toggle_demo(body: DemoToggle):
    settings.DEMO_MODE = body.demo_mode
    return {"demo_mode": settings.DEMO_MODE}


# ---------------- OWNER PROFILE & NOTIFICATION SETTINGS ----------------

DEFAULT_SETTINGS = {
    "delivery": {
        "danger": "alarm",
        "stranger": "popup",
        "litter": "app",
        "health": "popup",
        "highlight": "app",
    },
    "quiet": True,
}


@app.get("/api/owner")
async def api_get_owner():
    return db.get_kv("owner_profile", OwnerProfile().model_dump())


@app.put("/api/owner")
async def api_set_owner(body: OwnerProfile):
    return db.set_kv("owner_profile", body.model_dump())


@app.get("/api/settings")
async def api_get_settings():
    return db.get_kv("app_settings", DEFAULT_SETTINGS)


@app.put("/api/settings")
async def api_set_settings(body: AppSettings):
    return db.set_kv("app_settings", body.model_dump())


# ---------------- PETS (PASSPORT + MULTI-CAT RE-ID) ----------------

@app.get("/api/pets")
async def api_list_pets():
    return db.list_pets()


@app.post("/api/pets")
async def api_create_pet(
    name: str = Form(...),
    info_json: str = Form("{}"),
    files: List[UploadFile] = File(default=[]),
):
    if not name.strip():
        raise HTTPException(status_code=400, detail="Tên thú cưng không được để trống.")
    try:
        info = json.loads(info_json) if info_json else {"species": "cat"}
    except Exception:
        info = {"species": "cat"}

    pet_id = db.upsert_pet(name.strip(), info=info)
    saved_count = 0
    detected_count = 0

    for up in files or []:
        raw = await up.read()
        if not raw:
            continue
        arr = np.frombuffer(raw, np.uint8)
        img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img_bgr is None:
            continue

        filename = f"pet_{pet_id}_{uuid.uuid4().hex[:8]}.jpg"
        cv2.imwrite(str(PETS_DIR / filename), img_bgr)

        embedding, detected_cat = engine.reid.extract_embedding_from_uploaded_photo(img_bgr)
        db.add_pet_image(pet_id, filename, embedding)
        saved_count += 1
        if detected_cat:
            detected_count += 1

    if saved_count > 0:
        engine.reid.reload_gallery()

    pet = db.get_pet(pet_id)
    return {
        "pet": pet,
        "saved_images": saved_count,
        "auto_cropped_cats": detected_count,
    }


@app.post("/api/pets/{pet_id}/photos")
async def api_add_pet_photos(
    pet_id: int,
    files: List[UploadFile] = File(...),
):
    pet = db.get_pet(pet_id)
    if not pet:
        raise HTTPException(status_code=404, detail="Không tìm thấy thú cưng.")

    saved_count = 0
    detected_count = 0
    for up in files:
        raw = await up.read()
        if not raw:
            continue
        arr = np.frombuffer(raw, np.uint8)
        img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img_bgr is None:
            continue
        filename = f"pet_{pet_id}_{uuid.uuid4().hex[:8]}.jpg"
        cv2.imwrite(str(PETS_DIR / filename), img_bgr)
        embedding, detected_cat = engine.reid.extract_embedding_from_uploaded_photo(img_bgr)
        db.add_pet_image(pet_id, filename, embedding)
        saved_count += 1
        if detected_cat:
            detected_count += 1

    if saved_count == 0:
        raise HTTPException(status_code=400, detail="Không đọc được ảnh hợp lệ.")

    engine.reid.reload_gallery()
    return {
        "pet": db.get_pet(pet_id),
        "saved_images": saved_count,
        "auto_cropped_cats": detected_count,
    }


@app.put("/api/pets/{pet_id}")
async def api_update_pet(pet_id: int, body: PetUpdate):
    updated = db.update_pet(
        pet_id=pet_id,
        name=body.name,
        info=body.info,
        health=body.health,
        reminders=body.reminders,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy thú cưng.")
    engine.reid.reload_gallery()
    return updated


@app.delete("/api/pets/{pet_id}")
async def api_delete_pet(pet_id: int):
    paths = db.delete_pet(pet_id)
    for p in paths:
        full = PETS_DIR / p
        if full.exists():
            full.unlink()
    engine.reid.reload_gallery()
    return {"deleted": True}


# ---------------- ZONES (DANGER & LITTER) ----------------

@app.get("/api/zones")
async def api_list_zones():
    return db.list_zones()


@app.post("/api/zones")
async def api_create_zone(body: ZoneCreate):
    if body.zone_type not in ("danger", "litter"):
        raise HTTPException(status_code=400, detail="zone_type phải là 'danger' hoặc 'litter'.")
    if len(body.points) < 3:
        raise HTTPException(status_code=400, detail="Đa giác cần tối thiểu 3 điểm.")

    zone = db.create_zone(body.name, body.zone_type, body.points)
    engine.zone_monitor.reload_zones()
    return zone


@app.delete("/api/zones/{zone_id}")
async def api_delete_zone(zone_id: int):
    db.delete_zone(zone_id)
    engine.zone_monitor.reload_zones()
    return {"deleted": True}


# ---------------- LOGS, LITTER STATS & ALERTS ----------------

@app.get("/api/events")
async def api_list_events(zone_type: Optional[str] = None, limit: int = 50):
    return db.list_zone_events(zone_type=zone_type, limit=limit)


@app.get("/api/stats/litter")
async def api_litter_stats():
    return db.get_litter_stats_today()


@app.get("/api/alerts")
async def api_list_alerts():
    return db.list_alerts()


@app.post("/api/alerts/{alert_id}/ack")
async def api_ack_alert(alert_id: int):
    db.acknowledge_alert(alert_id)
    return {"acknowledged": True}


@app.post("/api/alerts/ack-all")
async def api_ack_all_alerts():
    db.acknowledge_all_alerts()
    return {"acknowledged_all": True}


# ---------------- HIGHLIGHTS (VLOG 10-15S) ----------------

@app.get("/api/highlights")
async def api_list_highlights():
    return db.list_highlights()


@app.post("/api/highlights/analyze-now")
async def api_trigger_highlight(force_offline: bool = False):
    return engine.highlight_recorder.trigger_analysis(force_save_if_no_key=force_offline)


@app.delete("/api/highlights/{highlight_id}")
async def api_delete_highlight(highlight_id: int):
    deleted = db.delete_highlight(highlight_id)
    if deleted:
        for key in ("video_path", "thumbnail_path"):
            fn = deleted.get(key)
            if fn:
                fp = HIGHLIGHTS_DIR / fn
                if fp.exists():
                    fp.unlink()
    return {"deleted": True}


# ---------------- LOCAL FORUM (NO CLOUD LOGIN NEEDED) ----------------

@app.get("/api/forum/posts")
async def api_list_forum_posts():
    return db.list_forum_posts()


@app.post("/api/forum/posts")
async def api_create_forum_post(
    author: str = Form("Pet Owner"),
    cat: str = Form("share"),
    pet_name: str = Form(""),
    text: str = Form(""),
    highlight_url: str = Form(""),
    files: List[UploadFile] = File(default=[]),
):
    media: List[Dict[str, Any]] = []
    if highlight_url.strip():
        media.append({"url": highlight_url.strip(), "type": "video"})

    for up in (files or [])[:4]:
        raw = await up.read()
        if not raw:
            continue
        ext = (up.filename or "file.jpg").rsplit(".", 1)[-1].lower()
        if ext not in ("jpg", "jpeg", "png", "webp", "gif", "mp4", "webm"):
            ext = "jpg"
        fn = f"post_{uuid.uuid4().hex[:10]}.{ext}"
        with open(FORUM_DIR / fn, "wb") as f:
            f.write(raw)
        mtype = "video" if (up.content_type or "").startswith("video") or ext in ("mp4", "webm") else "image"
        media.append({"url": f"/media/forum/{fn}", "type": mtype})

    if not text.strip() and not media:
        raise HTTPException(status_code=400, detail="Bài viết cần có nội dung hoặc ảnh/video.")

    return db.create_forum_post(
        author=author.strip() or "Pet Owner",
        cat=cat,
        pet_name=pet_name.strip(),
        text=text.strip(),
        media=media,
    )


@app.post("/api/forum/posts/{post_id}/like")
async def api_like_forum_post(post_id: int):
    return {"likes_count": db.like_forum_post(post_id)}


@app.post("/api/forum/posts/{post_id}/replies")
async def api_reply_forum_post(post_id: int, body: ForumReplyCreate):
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="Nội dung phản hồi không được trống.")
    return db.add_forum_reply(post_id, body.author.strip() or "Pet Owner", body.text.strip())


@app.delete("/api/forum/posts/{post_id}")
async def api_delete_forum_post(post_id: int):
    db.delete_forum_post(post_id)
    return {"deleted": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host=settings.SERVER_HOST, port=settings.SERVER_PORT, reload=False)
