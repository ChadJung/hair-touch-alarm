"""Entry point — 머리 만지작 알람 (트레이 백그라운드 모드).

구조:
  - 메인 스레드: pystray 트레이 아이콘
  - 워커 스레드: 웹캠 캡쳐 + 감지 루프 (항상 동작)
  - 트레이 메뉴에서 "창 열기" 시에만 cv2 미리보기 + 트랙바 표시
  - 창에서 q/ESC/X → 종료가 아니라 숨김. 종료는 트레이 메뉴에서만.
"""
from __future__ import annotations

import sys
import threading
import time

import cv2
from PIL import Image, ImageDraw, ImageFont
import pystray

import config
import settings
from alert_window import AlertWindow
from detector import HairTouchDetector

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, OSError):
    pass


class AppState:
    """트레이 ↔ 워커 스레드 간 공유 상태."""

    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.visible_event = threading.Event()  # set=창 표시, clear=숨김


def _make_tray_icon_image() -> Image.Image:
    """트레이 아이콘 동적 생성 (빨간 원 + 흰 H)."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, size - 2, size - 2), fill=(220, 50, 50, 255))

    font = None
    for name in ("arialbd.ttf", "segoeuib.ttf", "malgunbd.ttf"):
        try:
            font = ImageFont.truetype(name, 44)
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()

    text = "H"
    # 텍스트 가운데 정렬 (anchor 지원 시 mm, 아니면 bbox 계산)
    try:
        d.text((size / 2, size / 2 + 2), text, fill=(255, 255, 255, 255),
               font=font, anchor="mm")
    except (TypeError, ValueError):
        bbox = d.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        d.text(((size - tw) / 2 - bbox[0], (size - th) / 2 - bbox[1]),
               text, fill=(255, 255, 255, 255), font=font)
    return img


def _capture_worker(state: AppState) -> None:
    """백그라운드 캡쳐/감지 루프. visible_event 가 켜져있을 때만 cv2 창 표시."""
    cap = cv2.VideoCapture(config.CAMERA_INDEX, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print(f"[ERROR] Cannot open camera index {config.CAMERA_INDEX}")
        state.stop_event.set()
        return
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)

    detector = HairTouchDetector()
    alert = AlertWindow()
    last_alert_at: float = 0.0
    runtime = {"cooldown_sec": config.ALARM_COOLDOWN_SECONDS}

    # 이전 실행에서 저장한 사용자 조정값 로드
    saved = settings.load()
    if "head_radius_ratio" in saved:
        detector.set_head_radius_ratio(saved["head_radius_ratio"])
    if "head_center_offset_ratio" in saved:
        detector.set_head_center_offset_ratio(saved["head_center_offset_ratio"])
    if "head_aspect_ratio" in saved:
        detector.set_head_aspect_ratio(saved["head_aspect_ratio"])
    if "sustained_bad_seconds" in saved:
        detector.set_sustained_bad_seconds(saved["sustained_bad_seconds"])
    if "cooldown_sec" in saved:
        runtime["cooldown_sec"] = max(0.1, float(saved["cooldown_sec"]))
    if "display_sec" in saved:
        alert.set_display_sec(saved["display_sec"])
    if "size_ratio" in saved:
        alert.set_size_ratio(saved["size_ratio"])

    def on_radius_change(pos: int) -> None:
        detector.set_head_radius_ratio(pos / 100.0)

    def on_offset_change(pos: int) -> None:
        detector.set_head_center_offset_ratio(pos / 100.0)

    def on_aspect_change(pos: int) -> None:
        # 10..50 -> 1.0..5.0 (가로:세로 비율)
        detector.set_head_aspect_ratio(pos / 10.0)

    def on_sustain_change(pos: int) -> None:
        detector.set_sustained_bad_seconds(pos / 10.0)

    def on_cooldown_change(pos: int) -> None:
        runtime["cooldown_sec"] = pos / 10.0

    def on_display_change(pos: int) -> None:
        alert.set_display_sec(pos / 10.0)

    def on_size_change(pos: int) -> None:
        alert.set_size_ratio(pos / 100.0)

    win = config.PREVIEW_WINDOW_NAME
    window_open = False

    def open_window() -> None:
        nonlocal window_open
        if window_open:
            return
        cv2.namedWindow(win, cv2.WINDOW_NORMAL)
        cv2.createTrackbar("radius %", win,
            int(detector.head_radius_ratio * 100), 200, on_radius_change)
        cv2.createTrackbar("up-offset %", win,
            int(detector.head_center_offset_ratio * 100), 150, on_offset_change)
        cv2.createTrackbar("aspect x10", win,
            int(detector.head_aspect_ratio * 10), 50, on_aspect_change)
        cv2.createTrackbar("sustain 0.1s", win,
            int(detector.sustained_bad_seconds * 10), 100, on_sustain_change)
        cv2.createTrackbar("cooldown 0.1s", win,
            int(runtime["cooldown_sec"] * 10), 600, on_cooldown_change)
        cv2.createTrackbar("show 0.1s", win,
            int(alert.display_sec * 10), 100, on_display_change)
        cv2.createTrackbar("size %", win,
            int(alert.size_ratio * 100), 100, on_size_change)
        window_open = True

    def close_window() -> None:
        nonlocal window_open
        if not window_open:
            return
        try:
            cv2.destroyWindow(win)
        except cv2.error:
            pass
        window_open = False

    print("[INFO] Hair-touch alarm started (tray background mode)")
    try:
        while not state.stop_event.is_set():
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.05)
                continue

            frame = cv2.flip(frame, 1)
            annotated, _ = detector.process(frame)

            if detector.should_trigger_alert():
                now = time.monotonic()
                cooled = (now - last_alert_at) >= runtime["cooldown_sec"]
                if cooled and not alert.active:
                    print("[ALERT] Hair touch detected - firing alert")
                    alert.show()
                    last_alert_at = now
                    detector.reset_bad_timer()

            if alert.active and not detector.state.is_bad:
                alert.dismiss()

            if state.visible_event.is_set():
                if not window_open:
                    open_window()
                cv2.imshow(win, annotated)
                key = cv2.waitKey(1) & 0xFF

                if key in (ord("q"), ord("Q"), 27):
                    # 종료가 아니라 숨김 — 종료는 트레이 메뉴에서만
                    state.visible_event.clear()
                elif key == ord("["):
                    detector.set_head_radius_ratio(detector.head_radius_ratio - 0.05)
                    cv2.setTrackbarPos("radius %", win,
                        int(detector.head_radius_ratio * 100))
                elif key == ord("]"):
                    detector.set_head_radius_ratio(detector.head_radius_ratio + 0.05)
                    cv2.setTrackbarPos("radius %", win,
                        int(detector.head_radius_ratio * 100))

                # X 버튼으로 창 닫힌 경우 → 숨김 상태로 처리
                try:
                    if cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                        close_window()
                        state.visible_event.clear()
                except cv2.error:
                    close_window()
                    state.visible_event.clear()
            else:
                if window_open:
                    close_window()
                time.sleep(0.01)
    finally:
        settings.save({
            "head_radius_ratio": detector.head_radius_ratio,
            "head_center_offset_ratio": detector.head_center_offset_ratio,
            "head_aspect_ratio": detector.head_aspect_ratio,
            "sustained_bad_seconds": detector.sustained_bad_seconds,
            "cooldown_sec": runtime["cooldown_sec"],
            "display_sec": alert.display_sec,
            "size_ratio": alert.size_ratio,
        })
        cap.release()
        cv2.destroyAllWindows()
        detector.close()


def main() -> int:
    state = AppState()
    worker = threading.Thread(target=_capture_worker, args=(state,), daemon=True)
    worker.start()

    def on_show(icon, item):
        state.visible_event.set()

    def on_hide(icon, item):
        state.visible_event.clear()

    def on_quit(icon, item):
        state.stop_event.set()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("창 열기", on_show, default=True),
        pystray.MenuItem("창 닫기", on_hide),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("종료", on_quit),
    )

    icon = pystray.Icon(
        "hair-touch-alarm",
        _make_tray_icon_image(),
        "Hair Touch Alarm",
        menu,
    )
    icon.run()

    state.stop_event.set()
    worker.join(timeout=3.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
