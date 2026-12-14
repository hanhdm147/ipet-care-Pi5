"""
database.py - Co so du lieu SQLite cho toan bo iPET CARE (Camera + App UX/UI).
Bang du lieu:
- pets (kem ho so passport: info_json, health_json, reminders_json, avatar_path)
- pet_images (cac anh mau + vector embedding Re-ID)
- zones (vung nguy hiem 'danger' & khu vuc di ve sinh 'litter')
- zone_events (log vao/ra vung, dem so lan di ve sinh & so lan vao vung cam)
- alerts (bao dong nguy hiem + trang thai da xac nhan)
- highlights (clip Vlog 10-15s hanh dong de thuong)
- kv_store (thong tin chu nuoi owner_profile & cai dat thong bao app_settings)
- forum_posts, forum_replies, forum_likes (dien dan cuc bo tren Pi)
"""
import json
import sqlite3
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from config import DB_PATH

_db_lock = threading.Lock()


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def init_db() -> None:
    with _db_lock:
        conn = _get_conn()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS pets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    avatar_path TEXT,
                    info_json TEXT NOT NULL DEFAULT '{}',
                    health_json TEXT NOT NULL DEFAULT '[]',
                    reminders_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pet_images (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pet_id INTEGER NOT NULL,
                    image_path TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (pet_id) REFERENCES pets(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS zones (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    zone_type TEXT NOT NULL CHECK(zone_type IN ('danger', 'litter')),
                    points_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS zone_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pet_name TEXT NOT NULL,
                    zone_id INTEGER,
                    zone_name TEXT NOT NULL,
                    zone_type TEXT NOT NULL,
                    enter_time TEXT NOT NULL,
                    exit_time TEXT,
                    duration_sec REAL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pet_name TEXT NOT NULL,
                    zone_name TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    acknowledged INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS highlights (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pet_name TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    caption TEXT NOT NULL,
                    video_path TEXT NOT NULL,
                    thumbnail_path TEXT,
                    duration_sec REAL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS kv_store (
                    k TEXT PRIMARY KEY,
                    v_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS forum_posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    author TEXT NOT NULL,
                    cat TEXT NOT NULL DEFAULT 'share',
                    pet_name TEXT DEFAULT '',
                    text TEXT NOT NULL DEFAULT '',
                    media_json TEXT NOT NULL DEFAULT '[]',
                    likes_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS forum_replies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    post_id INTEGER NOT NULL,
                    author TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (post_id) REFERENCES forum_posts(id) ON DELETE CASCADE
                );
                """
            )
            # Migration an toan neu nang cap tu file db cu
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(pets)").fetchall()}
            if "avatar_path" not in cols:
                conn.execute("ALTER TABLE pets ADD COLUMN avatar_path TEXT")
            if "info_json" not in cols:
                conn.execute("ALTER TABLE pets ADD COLUMN info_json TEXT NOT NULL DEFAULT '{}'")
            if "health_json" not in cols:
                conn.execute("ALTER TABLE pets ADD COLUMN health_json TEXT NOT NULL DEFAULT '[]'")
            if "reminders_json" not in cols:
                conn.execute("ALTER TABLE pets ADD COLUMN reminders_json TEXT NOT NULL DEFAULT '[]'")
            conn.commit()
        finally:
            conn.close()


# ---------------- KV STORE (OWNER PROFILE & APP SETTINGS) ----------------

def get_kv(key: str, default: Any) -> Any:
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT v_json FROM kv_store WHERE k=?", (key,)).fetchone()
            if not row:
                return default
            return json.loads(row["v_json"])
        finally:
            conn.close()


def set_kv(key: str, value: Any) -> Any:
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute(
                """
                INSERT INTO kv_store (k, v_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(k) DO UPDATE SET v_json=excluded.v_json, updated_at=excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), _now_iso()),
            )
            conn.commit()
            return value
        finally:
            conn.close()


# ---------------- PETS & EMBEDDINGS ----------------

def upsert_pet(
    name: str,
    info: Optional[Dict[str, Any]] = None,
    health: Optional[List[Dict[str, Any]]] = None,
    reminders: Optional[List[Dict[str, Any]]] = None,
    avatar_path: Optional[str] = None,
) -> int:
    clean_name = name.strip()
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT id, avatar_path FROM pets WHERE LOWER(name)=LOWER(?)", (clean_name,)).fetchone()
            if row:
                pid = int(row["id"])
                if info is not None:
                    conn.execute("UPDATE pets SET info_json=? WHERE id=?", (json.dumps(info, ensure_ascii=False), pid))
                if health is not None:
                    conn.execute("UPDATE pets SET health_json=? WHERE id=?", (json.dumps(health, ensure_ascii=False), pid))
                if reminders is not None:
                    conn.execute("UPDATE pets SET reminders_json=? WHERE id=?", (json.dumps(reminders, ensure_ascii=False), pid))
                if avatar_path is not None:
                    conn.execute("UPDATE pets SET avatar_path=? WHERE id=?", (avatar_path, pid))
                conn.commit()
                return pid

            cur = conn.execute(
                """
                INSERT INTO pets (name, avatar_path, info_json, health_json, reminders_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_name,
                    avatar_path,
                    json.dumps(info or {"species": "cat"}, ensure_ascii=False),
                    json.dumps(health or [], ensure_ascii=False),
                    json.dumps(reminders or [], ensure_ascii=False),
                    _now_iso(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def update_pet(
    pet_id: int,
    name: Optional[str] = None,
    info: Optional[Dict[str, Any]] = None,
    health: Optional[List[Dict[str, Any]]] = None,
    reminders: Optional[List[Dict[str, Any]]] = None,
    avatar_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT * FROM pets WHERE id=?", (pet_id,)).fetchone()
            if not row:
                return None
            new_name = name.strip() if name is not None and name.strip() else row["name"]
            new_info = json.dumps(info, ensure_ascii=False) if info is not None else row["info_json"]
            new_health = json.dumps(health, ensure_ascii=False) if health is not None else row["health_json"]
            new_rem = json.dumps(reminders, ensure_ascii=False) if reminders is not None else row["reminders_json"]
            new_av = avatar_path if avatar_path is not None else row["avatar_path"]
            conn.execute(
                """
                UPDATE pets SET name=?, avatar_path=?, info_json=?, health_json=?, reminders_json=?
                WHERE id=?
                """,
                (new_name, new_av, new_info, new_health, new_rem, pet_id),
            )
            conn.commit()
        finally:
            conn.close()
    return get_pet(pet_id)


def add_pet_image(pet_id: int, image_path: str, embedding: List[float]) -> int:
    with _db_lock:
        conn = _get_conn()
        try:
            cur = conn.execute(
                "INSERT INTO pet_images (pet_id, image_path, embedding_json, created_at) VALUES (?, ?, ?, ?)",
                (pet_id, image_path, json.dumps(embedding), _now_iso()),
            )
            # Neu pet chua co avatar, tu dong dung anh dau tien lam avatar
            conn.execute(
                "UPDATE pets SET avatar_path=? WHERE id=? AND (avatar_path IS NULL OR avatar_path='')",
                (image_path, pet_id),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def _format_pet_row(conn: sqlite3.Connection, p: sqlite3.Row) -> Dict[str, Any]:
    imgs = conn.execute(
        "SELECT id, image_path FROM pet_images WHERE pet_id=? ORDER BY id ASC",
        (p["id"],),
    ).fetchall()
    avatar_file = p["avatar_path"] or (imgs[0]["image_path"] if imgs else None)
    return {
        "id": p["id"],
        "name": p["name"],
        "avatar_url": f"/media/pets/{avatar_file}" if avatar_file else None,
        "info": json.loads(p["info_json"] or "{}"),
        "health": json.loads(p["health_json"] or "[]"),
        "reminders": json.loads(p["reminders_json"] or "[]"),
        "created_at": p["created_at"],
        "image_count": len(imgs),
        "images": [{"id": i["id"], "url": f"/media/pets/{i['image_path']}"} for i in imgs],
    }


def get_pet(pet_id: int) -> Optional[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            p = conn.execute("SELECT * FROM pets WHERE id=?", (pet_id,)).fetchone()
            if not p:
                return None
            return _format_pet_row(conn, p)
        finally:
            conn.close()


def list_pets() -> List[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            pets = conn.execute("SELECT * FROM pets ORDER BY id ASC").fetchall()
            return [_format_pet_row(conn, p) for p in pets]
        finally:
            conn.close()


def get_all_pet_embeddings() -> List[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            rows = conn.execute(
                """
                SELECT p.id AS pet_id, p.name AS pet_name, pi.embedding_json
                FROM pet_images pi
                JOIN pets p ON p.id = pi.pet_id
                """
            ).fetchall()
            return [
                {
                    "pet_id": r["pet_id"],
                    "pet_name": r["pet_name"],
                    "embedding": json.loads(r["embedding_json"]),
                }
                for r in rows
            ]
        finally:
            conn.close()


def delete_pet(pet_id: int) -> List[str]:
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT avatar_path FROM pets WHERE id=?", (pet_id,)).fetchone()
            imgs = conn.execute("SELECT image_path FROM pet_images WHERE pet_id=?", (pet_id,)).fetchall()
            paths = [i["image_path"] for i in imgs]
            if row and row["avatar_path"] and row["avatar_path"] not in paths:
                paths.append(row["avatar_path"])
            conn.execute("DELETE FROM pets WHERE id=?", (pet_id,))
            conn.commit()
            return paths
        finally:
            conn.close()


# ---------------- ZONES ----------------

def create_zone(name: str, zone_type: str, points: List[List[float]]) -> Dict[str, Any]:
    with _db_lock:
        conn = _get_conn()
        try:
            now = _now_iso()
            cur = conn.execute(
                "INSERT INTO zones (name, zone_type, points_json, created_at) VALUES (?, ?, ?, ?)",
                (name.strip(), zone_type, json.dumps(points), now),
            )
            conn.commit()
            return {
                "id": int(cur.lastrowid),
                "name": name.strip(),
                "zone_type": zone_type,
                "points": points,
                "created_at": now,
            }
        finally:
            conn.close()


def list_zones() -> List[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            rows = conn.execute("SELECT * FROM zones ORDER BY id ASC").fetchall()
            return [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "zone_type": r["zone_type"],
                    "points": json.loads(r["points_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
        finally:
            conn.close()


def delete_zone(zone_id: int) -> None:
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute("DELETE FROM zones WHERE id=?", (zone_id,))
            conn.commit()
        finally:
            conn.close()


# ---------------- ZONE EVENTS, STATS & TODAY DASHBOARD ----------------

def log_zone_enter(pet_name: str, zone_id: int, zone_name: str, zone_type: str) -> int:
    with _db_lock:
        conn = _get_conn()
        try:
            cur = conn.execute(
                """
                INSERT INTO zone_events (pet_name, zone_id, zone_name, zone_type, enter_time)
                VALUES (?, ?, ?, ?, ?)
                """,
                (pet_name, zone_id, zone_name, zone_type, _now_iso()),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def log_zone_exit(event_id: int, duration_sec: float) -> None:
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute(
                "UPDATE zone_events SET exit_time=?, duration_sec=? WHERE id=?",
                (_now_iso(), round(duration_sec, 1), event_id),
            )
            conn.commit()
        finally:
            conn.close()


def count_recent_zone_entries(pet_name: str, zone_id: int, window_sec: int) -> int:
    cutoff = (datetime.now() - timedelta(seconds=window_sec)).isoformat(timespec="seconds")
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM zone_events
                WHERE pet_name=? AND zone_id=? AND zone_type='danger' AND enter_time >= ?
                """,
                (pet_name, zone_id, cutoff),
            ).fetchone()
            return int(row["cnt"]) if row else 0
        finally:
            conn.close()


def list_zone_events(zone_type: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            if zone_type in ("danger", "litter"):
                rows = conn.execute(
                    "SELECT * FROM zone_events WHERE zone_type=? ORDER BY id DESC LIMIT ?",
                    (zone_type, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM zone_events ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def get_litter_stats_today() -> List[Dict[str, Any]]:
    today_prefix = datetime.now().strftime("%Y-%m-%d")
    with _db_lock:
        conn = _get_conn()
        try:
            rows = conn.execute(
                """
                SELECT
                    pet_name,
                    COUNT(*) AS visits_today,
                    ROUND(COALESCE(SUM(duration_sec), 0), 1) AS total_duration_sec,
                    MAX(enter_time) AS last_visit
                FROM zone_events
                WHERE zone_type='litter' AND enter_time LIKE ?
                GROUP BY pet_name
                ORDER BY visits_today DESC
                """,
                (f"{today_prefix}%",),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def get_today_summary_by_pet() -> Dict[str, Dict[str, Any]]:
    """Tong hop luot di ve sinh, luot vao vung nguy hiem, so clip vlog va canh bao chua doc hom nay theo tung ten meo."""
    today_prefix = datetime.now().strftime("%Y-%m-%d")
    summary: Dict[str, Dict[str, Any]] = {}

    def _slot(name: str) -> Dict[str, Any]:
        return summary.setdefault(
            name,
            {
                "litter_visits": 0,
                "litter_duration_sec": 0.0,
                "danger_visits": 0,
                "danger_duration_sec": 0.0,
                "highlights_today": 0,
                "unread_alerts": 0,
            },
        )

    with _db_lock:
        conn = _get_conn()
        try:
            ev_rows = conn.execute(
                """
                SELECT pet_name, zone_type, COUNT(*) AS cnt, ROUND(COALESCE(SUM(duration_sec), 0), 1) AS dur
                FROM zone_events
                WHERE enter_time LIKE ?
                GROUP BY pet_name, zone_type
                """,
                (f"{today_prefix}%",),
            ).fetchall()
            for r in ev_rows:
                s = _slot(r["pet_name"])
                if r["zone_type"] == "litter":
                    s["litter_visits"] = int(r["cnt"])
                    s["litter_duration_sec"] = float(r["dur"])
                elif r["zone_type"] == "danger":
                    s["danger_visits"] = int(r["cnt"])
                    s["danger_duration_sec"] = float(r["dur"])

            hl_rows = conn.execute(
                """
                SELECT pet_name, COUNT(*) AS cnt FROM highlights
                WHERE created_at LIKE ? GROUP BY pet_name
                """,
                (f"{today_prefix}%",),
            ).fetchall()
            for r in hl_rows:
                _slot(r["pet_name"])["highlights_today"] = int(r["cnt"])

            al_rows = conn.execute(
                """
                SELECT pet_name, COUNT(*) AS cnt FROM alerts
                WHERE acknowledged=0 GROUP BY pet_name
                """
            ).fetchall()
            for r in al_rows:
                _slot(r["pet_name"])["unread_alerts"] = int(r["cnt"])
        finally:
            conn.close()

    return summary


# ---------------- ALERTS ----------------

def create_alert(pet_name: str, zone_name: str, reason: str, message: str) -> Dict[str, Any]:
    with _db_lock:
        conn = _get_conn()
        try:
            now = _now_iso()
            cur = conn.execute(
                """
                INSERT INTO alerts (pet_name, zone_name, reason, message, created_at, acknowledged)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (pet_name, zone_name, reason, message, now),
            )
            conn.commit()
            return {
                "id": int(cur.lastrowid),
                "pet_name": pet_name,
                "zone_name": zone_name,
                "reason": reason,
                "message": message,
                "created_at": now,
                "acknowledged": 0,
            }
        finally:
            conn.close()


def list_alerts(limit: int = 40) -> List[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            rows = conn.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def acknowledge_alert(alert_id: int) -> None:
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute("UPDATE alerts SET acknowledged=1 WHERE id=?", (alert_id,))
            conn.commit()
        finally:
            conn.close()


def acknowledge_all_alerts() -> None:
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute("UPDATE alerts SET acknowledged=1 WHERE acknowledged=0")
            conn.commit()
        finally:
            conn.close()


# ---------------- HIGHLIGHTS ----------------

def create_highlight(
    pet_name: str,
    action_type: str,
    caption: str,
    video_filename: str,
    thumbnail_filename: Optional[str],
    duration_sec: float,
) -> Dict[str, Any]:
    with _db_lock:
        conn = _get_conn()
        try:
            now = _now_iso()
            cur = conn.execute(
                """
                INSERT INTO highlights (pet_name, action_type, caption, video_path, thumbnail_path, duration_sec, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (pet_name, action_type, caption, video_filename, thumbnail_filename, round(duration_sec, 1), now),
            )
            conn.commit()
            return {
                "id": int(cur.lastrowid),
                "pet_name": pet_name,
                "action_type": action_type,
                "caption": caption,
                "video_url": f"/media/highlights/{video_filename}",
                "thumbnail_url": f"/media/highlights/{thumbnail_filename}" if thumbnail_filename else None,
                "duration_sec": round(duration_sec, 1),
                "created_at": now,
            }
        finally:
            conn.close()


def list_highlights(limit: int = 30) -> List[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            rows = conn.execute("SELECT * FROM highlights ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [
                {
                    "id": r["id"],
                    "pet_name": r["pet_name"],
                    "action_type": r["action_type"],
                    "caption": r["caption"],
                    "video_url": f"/media/highlights/{r['video_path']}",
                    "thumbnail_url": f"/media/highlights/{r['thumbnail_path']}" if r["thumbnail_path"] else None,
                    "duration_sec": r["duration_sec"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
        finally:
            conn.close()


def delete_highlight(highlight_id: int) -> Optional[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute(
                "SELECT video_path, thumbnail_path FROM highlights WHERE id=?",
                (highlight_id,),
            ).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM highlights WHERE id=?", (highlight_id,))
            conn.commit()
            return {"video_path": row["video_path"], "thumbnail_path": row["thumbnail_path"]}
        finally:
            conn.close()


# ---------------- LOCAL FORUM ----------------

def list_forum_posts(limit: int = 50) -> List[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            posts = conn.execute("SELECT * FROM forum_posts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            out = []
            for p in posts:
                reps = conn.execute(
                    "SELECT * FROM forum_replies WHERE post_id=? ORDER BY id ASC",
                    (p["id"],),
                ).fetchall()
                out.append(
                    {
                        "id": p["id"],
                        "author": p["author"],
                        "cat": p["cat"],
                        "pet_name": p["pet_name"],
                        "text": p["text"],
                        "media": json.loads(p["media_json"] or "[]"),
                        "likes_count": p["likes_count"],
                        "created_at": p["created_at"],
                        "replies": [dict(r) for r in reps],
                    }
                )
            return out
        finally:
            conn.close()


def create_forum_post(
    author: str,
    cat: str,
    pet_name: str,
    text: str,
    media: List[Dict[str, Any]],
) -> Dict[str, Any]:
    with _db_lock:
        conn = _get_conn()
        try:
            now = _now_iso()
            cur = conn.execute(
                """
                INSERT INTO forum_posts (author, cat, pet_name, text, media_json, likes_count, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?)
                """,
                (author, cat, pet_name, text, json.dumps(media, ensure_ascii=False), now),
            )
            conn.commit()
            return {
                "id": int(cur.lastrowid),
                "author": author,
                "cat": cat,
                "pet_name": pet_name,
                "text": text,
                "media": media,
                "likes_count": 0,
                "created_at": now,
                "replies": [],
            }
        finally:
            conn.close()


def like_forum_post(post_id: int) -> int:
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute("UPDATE forum_posts SET likes_count = likes_count + 1 WHERE id=?", (post_id,))
            conn.commit()
            row = conn.execute("SELECT likes_count FROM forum_posts WHERE id=?", (post_id,)).fetchone()
            return int(row["likes_count"]) if row else 0
        finally:
            conn.close()


def add_forum_reply(post_id: int, author: str, text: str) -> Dict[str, Any]:
    with _db_lock:
        conn = _get_conn()
        try:
            now = _now_iso()
            cur = conn.execute(
                "INSERT INTO forum_replies (post_id, author, text, created_at) VALUES (?, ?, ?, ?)",
                (post_id, author, text, now),
            )
            conn.commit()
            return {
                "id": int(cur.lastrowid),
                "post_id": post_id,
                "author": author,
                "text": text,
                "created_at": now,
            }
        finally:
            conn.close()


def delete_forum_post(post_id: int) -> None:
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute("DELETE FROM forum_posts WHERE id=?", (post_id,))
            conn.commit()
        finally:
            conn.close()
