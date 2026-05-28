"""Hair-touch detector using MediaPipe Tasks API (PoseLandmarker).

전면 웹캠 기준으로:
  - 머리 중심 = 코 (NOSE)
  - 머리 반경 = 어깨너비(정규화 좌표) * HEAD_RADIUS_RATIO
  - 좌/우 손목(WRIST) 중 하나라도 이 원 안에 들어오면 "만지작" 으로 판정

판정이 SUSTAINED_BAD_SECONDS 이상 연속 지속되면 알람을 트리거한다.
"""
from __future__ import annotations

import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import (
    PoseLandmarker,
    PoseLandmarkerOptions,
    RunningMode,
)

import config

# MediaPipe Pose 33-landmark 인덱스
NOSE = 0
LEFT_EAR = 7
RIGHT_EAR = 8
LEFT_SHOULDER = 11
RIGHT_SHOULDER = 12
LEFT_WRIST = 15
RIGHT_WRIST = 16
# Pose 모델이 추정하는 손가락 끝점들 (정확도는 Hand Landmarker 보다 낮지만 무료로 따라옴)
LEFT_PINKY = 17
RIGHT_PINKY = 18
LEFT_INDEX = 19
RIGHT_INDEX = 20
LEFT_THUMB = 21
RIGHT_THUMB = 22

# 각 손에서 머리와의 거리를 계산할 때 검사할 점들 (손목 + 손가락 3점)
LEFT_HAND_POINTS = (LEFT_WRIST, LEFT_PINKY, LEFT_INDEX, LEFT_THUMB)
RIGHT_HAND_POINTS = (RIGHT_WRIST, RIGHT_PINKY, RIGHT_INDEX, RIGHT_THUMB)
ALL_HAND_POINTS = LEFT_HAND_POINTS + RIGHT_HAND_POINTS

# 그릴 골격 연결 — 어깨선 + 어깨~손목 (팔) + 머리 윤곽(코~귀)
SKELETON_EDGES = [
    (LEFT_SHOULDER, RIGHT_SHOULDER),
    (LEFT_SHOULDER, LEFT_WRIST),
    (RIGHT_SHOULDER, RIGHT_WRIST),
    (LEFT_EAR, NOSE),
    (RIGHT_EAR, NOSE),
]

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task"
)
MODEL_PATH = config.ROOT / "models" / "pose_landmarker_lite.task"


def ensure_model() -> Path:
    if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 0:
        return MODEL_PATH
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    print(f"[INFO] Downloading pose model -> {MODEL_PATH}")
    urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
    print(f"[INFO] Downloaded ({MODEL_PATH.stat().st_size // 1024} KB)")
    return MODEL_PATH


@dataclass
class TouchState:
    """현재 프레임에서 계산된 값들."""
    head_cx: Optional[float] = None
    head_cy: Optional[float] = None
    head_rx: Optional[float] = None         # 정규화 좌표 기준 가로 반경
    head_ry: Optional[float] = None         # 정규화 좌표 기준 세로 반경
    left_dist: Optional[float] = None       # 타원 정규화 거리 (1.0 = 경계)
    right_dist: Optional[float] = None
    is_bad: bool = False
    bad_since: Optional[float] = None


class HairTouchDetector:
    def __init__(self) -> None:
        model_path = ensure_model()
        options = PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            running_mode=RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence=config.MIN_DETECTION_CONFIDENCE,
            min_pose_presence_confidence=config.MIN_DETECTION_CONFIDENCE,
            min_tracking_confidence=config.MIN_TRACKING_CONFIDENCE,
        )
        self.landmarker = PoseLandmarker.create_from_options(options)
        self.state = TouchState()
        self._t0 = time.monotonic()
        self._last_ts_ms = -1
        # 런타임 조정 가능한 파라미터
        self.head_radius_ratio: float = config.HEAD_RADIUS_RATIO
        self.head_center_offset_ratio: float = config.HEAD_CENTER_OFFSET_RATIO
        self.head_aspect_ratio: float = config.HEAD_ASPECT_RATIO
        self.sustained_bad_seconds: float = config.SUSTAINED_BAD_SECONDS

    def set_head_radius_ratio(self, value: float) -> None:
        self.head_radius_ratio = max(0.1, min(2.0, float(value)))

    def set_head_center_offset_ratio(self, value: float) -> None:
        # 위로 너무 멀리 가도 의미 없으니 0..1.5 로 clamp
        self.head_center_offset_ratio = max(0.0, min(1.5, float(value)))

    def set_head_aspect_ratio(self, value: float) -> None:
        # 1.0 = 원, 3.0 = 가로로 3배 긴 타원. 0.5..5.0 으로 clamp.
        self.head_aspect_ratio = max(0.5, min(5.0, float(value)))

    def set_sustained_bad_seconds(self, value: float) -> None:
        self.sustained_bad_seconds = max(0.1, float(value))

    def close(self) -> None:
        self.landmarker.close()

    @staticmethod
    def _visible(lm, min_vis: float) -> bool:
        vis = getattr(lm, "visibility", 1.0)
        if vis is None:
            vis = 1.0
        return vis >= min_vis

    def _compute_geometry(self, lms) -> None:
        """랜드마크로부터 머리 중심/반경, 손-머리 거리를 계산해 state 갱신."""
        s = self.state
        s.head_cx = s.head_cy = s.head_rx = s.head_ry = None
        s.left_dist = s.right_dist = None

        try:
            nose = lms[NOSE]
            ls = lms[LEFT_SHOULDER]
            rs = lms[RIGHT_SHOULDER]
        except (IndexError, TypeError):
            return

        # 어깨가 안 보이면 머리 영역 추정 불가 — skip
        if not (self._visible(ls, 0.5) and self._visible(rs, 0.5)):
            return
        if not self._visible(nose, 0.5):
            return

        shoulder_width = abs(ls.x - rs.x)
        if shoulder_width < 1e-3:
            return

        # 중심: 코에서 위쪽(작은 y)으로 어깨너비의 일정 비율만큼 이동 → 머리카락/정수리 영역
        s.head_cx = float(nose.x)
        s.head_cy = float(nose.y - shoulder_width * self.head_center_offset_ratio)
        # 가로 반경 = shoulder_width * ratio, 세로 반경 = 가로 / aspect_ratio
        s.head_rx = float(shoulder_width * self.head_radius_ratio)
        s.head_ry = float(s.head_rx / max(0.1, self.head_aspect_ratio))

        # 각 손에서 손목 + 손가락 끝 3점 중 머리에 가장 가까운 점의 거리를 사용
        s.left_dist = self._closest_hand_dist(lms, LEFT_HAND_POINTS)
        s.right_dist = self._closest_hand_dist(lms, RIGHT_HAND_POINTS)

    def _closest_hand_dist(self, lms, point_indices) -> Optional[float]:
        s = self.state
        best: Optional[float] = None
        rx = s.head_rx
        ry = s.head_ry
        if rx is None or ry is None or rx <= 0 or ry <= 0:
            return None
        for idx in point_indices:
            try:
                lm = lms[idx]
            except (IndexError, TypeError):
                continue
            if not self._visible(lm, config.MIN_WRIST_VISIBILITY):
                continue
            dx = (lm.x - s.head_cx) / rx
            dy = (lm.y - s.head_cy) / ry
            rel = float(np.hypot(dx, dy))   # 타원 정규화 거리 (1.0 = 경계)
            if best is None or rel < best:
                best = rel
        return best

    def _draw_overlay(self, frame: np.ndarray, lms) -> None:
        h, w = frame.shape[:2]
        s = self.state

        # 머리 영역 타원
        if s.head_cx is not None and s.head_rx is not None and s.head_ry is not None:
            cx = int(s.head_cx * w)
            cy = int(s.head_cy * h)
            # 정규화 좌표를 픽셀로: 어깨너비는 x축 기준이라 둘 다 width 로 환산
            # (이렇게 해야 화면상 가로:세로 비율이 head_aspect_ratio 와 일치)
            rx_px = max(1, int(s.head_rx * w))
            ry_px = max(1, int(s.head_ry * w))
            color = (0, 0, 255) if s.is_bad else (0, 200, 0)
            cv2.ellipse(frame, (cx, cy), (rx_px, ry_px), 0, 0, 360, color, 2, cv2.LINE_AA)

        # 랜드마크 + 골격
        if lms is not None:
            pts = {}
            for i in (NOSE, LEFT_EAR, RIGHT_EAR,
                      LEFT_SHOULDER, RIGHT_SHOULDER,
                      LEFT_WRIST, RIGHT_WRIST):
                if i < len(lms):
                    p = lms[i]
                    pts[i] = (int(p.x * w), int(p.y * h))
            line_color = (0, 0, 220) if s.is_bad else (0, 200, 0)
            dot_color = (0, 0, 255) if s.is_bad else (0, 255, 0)
            for a, b in SKELETON_EDGES:
                if a in pts and b in pts:
                    cv2.line(frame, pts[a], pts[b], line_color, 2, cv2.LINE_AA)
            for (x, y) in pts.values():
                cv2.circle(frame, (x, y), 5, dot_color, -1, cv2.LINE_AA)

            # 손가락 끝점들 — 더 작은 점 + 노란색으로 구분 표시
            finger_color = (0, 255, 255)
            for i in (LEFT_PINKY, RIGHT_PINKY,
                      LEFT_INDEX, RIGHT_INDEX,
                      LEFT_THUMB, RIGHT_THUMB):
                if i < len(lms):
                    p = lms[i]
                    if self._visible(p, config.MIN_WRIST_VISIBILITY):
                        cv2.circle(
                            frame,
                            (int(p.x * w), int(p.y * h)),
                            3, finger_color, -1, cv2.LINE_AA,
                        )

    def process(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, TouchState]:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts_ms = int((time.monotonic() - self._t0) * 1000)
        if ts_ms <= self._last_ts_ms:
            ts_ms = self._last_ts_ms + 1
        self._last_ts_ms = ts_ms
        result = self.landmarker.detect_for_video(mp_image, ts_ms)

        annotated = frame_bgr.copy()
        lms = None
        if result.pose_landmarks:
            lms = result.pose_landmarks[0]
            self._compute_geometry(lms)
        else:
            # 사람이 안 보이면 상태 초기화
            self.state.head_cx = self.state.head_cy = None
            self.state.head_rx = self.state.head_ry = None
            self.state.left_dist = self.state.right_dist = None

        self._update_bad_state()
        self._draw_overlay(annotated, lms)
        self._overlay_hud(annotated)
        return annotated, self.state

    def _update_bad_state(self) -> None:
        s = self.state
        now = time.monotonic()

        # 손목 두 개 중 하나라도 머리 원 안에 있으면 bad
        in_head_area = False
        for d in (s.left_dist, s.right_dist):
            if d is not None and d < 1.0:
                in_head_area = True
                break

        s.is_bad = in_head_area
        if in_head_area:
            if s.bad_since is None:
                s.bad_since = now
        else:
            s.bad_since = None

    def should_trigger_alert(self) -> bool:
        s = self.state
        if s.bad_since is None:
            return False
        return (time.monotonic() - s.bad_since) >= self.sustained_bad_seconds

    def reset_bad_timer(self) -> None:
        self.state.bad_since = None

    def _overlay_hud(self, frame: np.ndarray) -> None:
        s = self.state
        h, w = frame.shape[:2]

        if s.head_rx is None:
            text = "No person detected"
            color = (0, 200, 255)
        else:
            status = "FIDGETING" if s.is_bad else "OK"
            color = (0, 0, 255) if s.is_bad else (0, 200, 0)
            l_txt = f"{s.left_dist:.2f}" if s.left_dist is not None else "--"
            r_txt = f"{s.right_dist:.2f}" if s.right_dist is not None else "--"
            held = (
                f"{(time.monotonic() - s.bad_since):.1f}s"
                if s.bad_since is not None else "0.0s"
            )
            text = (
                f"{status}  L={l_txt}  R={r_txt}  "
                f"r={self.head_radius_ratio:.2f}  "
                f"asp={self.head_aspect_ratio:.1f}  "
                f"up={self.head_center_offset_ratio:.2f}  "
                f"held={held}/{self.sustained_bad_seconds:.1f}s"
            )

        cv2.rectangle(frame, (0, 0), (w, 36), (0, 0, 0), -1)
        cv2.putText(frame, text, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)

        hint = "[ / ] radius +/-   [ESC] quit"
        cv2.putText(frame, hint, (10, h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1, cv2.LINE_AA)
