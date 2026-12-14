"""
zone_monitor.py - Giam sat vung nguy hiem (No-Go Zone) & Khu vuc di ve sinh (Litter Box).
- Su dung cv2.pointPolygonTest voi diem chan meo (bottom-center).
- Chong nhieu (Debounce) khi vao/ra vung.
- Bao dong thong minh:
    1) Vao vung nguy hiem >= 3 lan trong 8 gio (Demo: 3 lan / 2 phut)
    2) O yen trong vung nguy hiem > 5 phut (Demo: > 10 giay)
- Tu dong ghi log so lan di ve sinh theo tung con meo.
"""
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from config import settings
import database as db


@dataclass
class _ZoneTrackState:
    in_zone_confirmed: bool = False
    candidate_enter_ts: Optional[float] = None
    candidate_exit_ts: Optional[float] = None
    confirmed_enter_ts: Optional[float] = None
    active_event_id: Optional[int] = None
    dwell_alarm_sent: bool = False


class ZoneMonitor:
    def __init__(self):
        self._lock = threading.Lock()
        self._zones: List[Dict[str, Any]] = []
        self._states: Dict[Tuple[str, int], _ZoneTrackState] = {}
        self.reload_zones()

    def reload_zones(self) -> None:
        zones = db.list_zones()
        with self._lock:
            self._zones = zones
            valid_ids = {z["id"] for z in zones}
            self._states = {k: v for k, v in self._states.items() if k[1] in valid_ids}
        print(f"[ZoneMonitor] Da nap {len(zones)} vung giam sat tu SQLite.")

    def get_zones(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._zones)

    @staticmethod
    def _point_in_zone(
        foot_x: float,
        foot_y: float,
        norm_points: List[List[float]],
        frame_w: int,
        frame_h: int,
    ) -> bool:
        if len(norm_points) < 3:
            return False
        pts = np.array(
            [[int(p[0] * frame_w), int(p[1] * frame_h)] for p in norm_points],
            dtype=np.int32,
        )
        return cv2.pointPolygonTest(pts, (float(foot_x), float(foot_y)), False) >= 0

    def update(
        self,
        detections: List[Dict[str, Any]],
        frame_w: int,
        frame_h: int,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Cap nhat trang thai tat ca vung dua tren danh sach meo phat hien duoc trong frame.
        Tra ve: (danh_sach_alerts_moi, danh_sach_zone_events_moi)
        """
        now = time.time()
        new_alerts: List[Dict[str, Any]] = []
        new_events: List[Dict[str, Any]] = []

        with self._lock:
            zones = list(self._zones)

        present_pairs = set()
        for det in detections:
            x1, y1, x2, y2 = det["bbox"]
            foot_x = (x1 + x2) / 2.0
            foot_y = float(y2)
            pet_name = det["pet_name"]

            for z in zones:
                if self._point_in_zone(foot_x, foot_y, z["points"], frame_w, frame_h):
                    present_pairs.add((pet_name, z["id"]))

        all_keys = set(self._states.keys()) | present_pairs
        zones_by_id = {z["id"]: z for z in zones}

        for key in all_keys:
            pet_name, zone_id = key
            zone = zones_by_id.get(zone_id)
            if not zone:
                continue

            state = self._states.setdefault(key, _ZoneTrackState())
            is_inside = key in present_pairs

            if is_inside:
                state.candidate_exit_ts = None

                if not state.in_zone_confirmed:
                    if state.candidate_enter_ts is None:
                        state.candidate_enter_ts = now
                    elif (now - state.candidate_enter_ts) >= settings.enter_debounce_sec:
                        state.in_zone_confirmed = True
                        state.confirmed_enter_ts = now
                        state.dwell_alarm_sent = False
                        event_id = db.log_zone_enter(
                            pet_name=pet_name,
                            zone_id=zone_id,
                            zone_name=zone["name"],
                            zone_type=zone["zone_type"],
                        )
                        state.active_event_id = event_id
                        new_events.append(
                            {
                                "event_id": event_id,
                                "pet_name": pet_name,
                                "zone_name": zone["name"],
                                "zone_type": zone["zone_type"],
                                "action": "enter",
                            }
                        )
                        print(f"[ZoneMonitor] {pet_name} VAO vung '{zone['name']}' ({zone['zone_type']})")

                        if zone["zone_type"] == "danger":
                            recent_cnt = db.count_recent_zone_entries(
                                pet_name=pet_name,
                                zone_id=zone_id,
                                window_sec=settings.danger_window_sec,
                            )
                            if recent_cnt >= settings.danger_visit_limit:
                                window_label = "2 minutes (demo)" if settings.DEMO_MODE else "8 hours"
                                msg = (
                                    f"DANGER ALERT: {pet_name} entered '{zone['name']}' "
                                    f"{recent_cnt} times in {window_label}!"
                                )
                                alert = db.create_alert(
                                    pet_name=pet_name,
                                    zone_name=zone["name"],
                                    reason="frequent_entry",
                                    message=msg,
                                )
                                new_alerts.append(alert)
                else:
                    if (
                        zone["zone_type"] == "danger"
                        and not state.dwell_alarm_sent
                        and state.confirmed_enter_ts is not None
                    ):
                        dwell_sec = now - state.confirmed_enter_ts
                        if dwell_sec >= settings.danger_dwell_limit_sec:
                            state.dwell_alarm_sent = True
                            limit_label = (
                                f"{settings.danger_dwell_limit_sec} seconds (demo)"
                                if settings.DEMO_MODE
                                else "5 minutes"
                            )
                            msg = (
                                f"URGENT ALERT: {pet_name} has stayed in the danger zone '{zone['name']}' "
                                f"for more than {limit_label}!"
                            )
                            alert = db.create_alert(
                                pet_name=pet_name,
                                zone_name=zone["name"],
                                reason="prolonged_stay",
                                message=msg,
                            )
                            new_alerts.append(alert)
            else:
                state.candidate_enter_ts = None
                if state.in_zone_confirmed:
                    if state.candidate_exit_ts is None:
                        state.candidate_exit_ts = now
                    elif (now - state.candidate_exit_ts) >= settings.exit_debounce_sec:
                        duration = (
                            (now - state.confirmed_enter_ts)
                            if state.confirmed_enter_ts is not None
                            else 0.0
                        )
                        if state.active_event_id is not None:
                            db.log_zone_exit(state.active_event_id, duration)
                            new_events.append(
                                {
                                    "event_id": state.active_event_id,
                                    "pet_name": pet_name,
                                    "zone_name": zone["name"],
                                    "zone_type": zone["zone_type"],
                                    "action": "exit",
                                    "duration_sec": round(duration, 1),
                                }
                            )
                        print(
                            f"[ZoneMonitor] {pet_name} RA khoi vung '{zone['name']}' "
                            f"(thoi luong: {duration:.1f}s)"
                        )
                        state.in_zone_confirmed = False
                        state.confirmed_enter_ts = None
                        state.candidate_exit_ts = None
                        state.active_event_id = None
                        state.dwell_alarm_sent = False

        return new_alerts, new_events

    def draw_zones(self, frame_bgr: np.ndarray) -> np.ndarray:
        """Ve cac da giac vung nguy hiem (Do) va vung ve sinh (Xanh duong) len khung hinh."""
        h, w = frame_bgr.shape[:2]
        overlay = frame_bgr.copy()
        zones = self.get_zones()

        for z in zones:
            if len(z["points"]) < 3:
                continue
            pts = np.array(
                [[int(p[0] * w), int(p[1] * h)] for p in z["points"]],
                dtype=np.int32,
            )
            color = (0, 50, 235) if z["zone_type"] == "danger" else (235, 140, 30)
            cv2.fillPoly(overlay, [pts], color)
            cv2.polylines(frame_bgr, [pts], isClosed=True, color=color, thickness=2)

            label = f"[{'CAM' if z['zone_type'] == 'danger' else 'VS'}] {z['name']}"
            lx, ly = int(pts[0][0]), max(20, int(pts[0][1]) - 8)
            cv2.putText(
                frame_bgr,
                label,
                (lx, ly),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.52,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )

        cv2.addWeighted(overlay, 0.22, frame_bgr, 0.78, 0, frame_bgr)
        return frame_bgr

    def get_active_zone_status(self) -> Dict[str, List[Dict[str, Any]]]:
        """Tra ve danh sach cac vung ma tung con meo dang o ben trong ngay luc nay."""
        now = time.time()
        zones_by_id = {z["id"]: z for z in self.get_zones()}
        active: Dict[str, List[Dict[str, Any]]] = {}
        for (pet_name, zone_id), st in list(self._states.items()):
            if st.in_zone_confirmed and zone_id in zones_by_id:
                z = zones_by_id[zone_id]
                dwell = round(now - st.confirmed_enter_ts, 1) if st.confirmed_enter_ts else 0.0
                active.setdefault(pet_name, []).append(
                    {
                        "zone_id": zone_id,
                        "zone_name": z["name"],
                        "zone_type": z["zone_type"],
                        "dwell_sec": dwell,
                    }
                )
        return active
