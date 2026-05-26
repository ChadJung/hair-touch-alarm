"""Entry point — 머리 만지작 알람.

흐름:
  1. 웹캠 캡쳐 시작
  2. 매 프레임 손-머리 거리 평가
  3. 손이 머리 영역 안에서 N초 이상 지속되면 GIF 알람
  4. 알람 후 쿨다운 동안은 재발동하지 않음
키:
  q / ESC : 종료
  [ / ]   : 머리 반경 비율 -/+
"""
from __future__ import annotations

import sys
import time

import cv2

import config
import settings
from alert_window import AlertWindow
from detector import HairTouchDetector

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, OSError):
    pass


def main() -> int:
    cap = cv2.VideoCapture(config.CAMERA_INDEX, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print(f"[ERROR] Cannot open camera index {config.CAMERA_INDEX}")
        return 1
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)

    detector = HairTouchDetector()
    alert = AlertWindow()
    last_alert_at: float = 0.0
    trackbar_ready = False

    runtime = {"cooldown_sec": config.ALARM_COOLDOWN_SECONDS}

    # 이전 실행에서 저장한 사용자 조정값이 있으면 로드해서 적용
    saved = settings.load()
    if "head_radius_ratio" in saved:
        detector.set_head_radius_ratio(saved["head_radius_ratio"])
    if "head_center_offset_ratio" in saved:
        detector.set_head_center_offset_ratio(saved["head_center_offset_ratio"])
    if "sustained_bad_seconds" in saved:
        detector.set_sustained_bad_seconds(saved["sustained_bad_seconds"])
    if "cooldown_sec" in saved:
        runtime["cooldown_sec"] = max(0.1, float(saved["cooldown_sec"]))
    if "display_sec" in saved:
        alert.set_display_sec(saved["display_sec"])
    if "size_ratio" in saved:
        alert.set_size_ratio(saved["size_ratio"])

    def on_radius_change(pos: int) -> None:
        detector.set_head_radius_ratio(pos / 100.0)          # 0..200 -> 0.00..2.00

    def on_offset_change(pos: int) -> None:
        detector.set_head_center_offset_ratio(pos / 100.0)   # 0..150 -> 0.00..1.50

    def on_sustain_change(pos: int) -> None:
        detector.set_sustained_bad_seconds(pos / 10.0)       # 0.1s 단위

    def on_cooldown_change(pos: int) -> None:
        runtime["cooldown_sec"] = pos / 10.0                 # 0.1s 단위

    def on_display_change(pos: int) -> None:
        alert.set_display_sec(pos / 10.0)                    # 0.1s 단위

    def on_size_change(pos: int) -> None:
        alert.set_size_ratio(pos / 100.0)

    print("[INFO] Hair-touch alarm started")
    print(f"[INFO] radius_ratio={detector.head_radius_ratio:.2f}  "
          f"sustained={detector.sustained_bad_seconds:.1f}s  "
          f"cooldown={runtime['cooldown_sec']:.1f}s")

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("[WARN] Failed to grab frame")
                time.sleep(0.05)
                continue

            frame = cv2.flip(frame, 1)              # 거울 모드
            annotated, _ = detector.process(frame)

            if detector.should_trigger_alert():
                now = time.monotonic()
                cooled_down = (now - last_alert_at) >= runtime["cooldown_sec"]
                if cooled_down and not alert.active:
                    print("[ALERT] Hair touch detected - firing alert")
                    alert.show()
                    last_alert_at = now
                    detector.reset_bad_timer()

            # 알람창이 떠있는데 손이 머리에서 떨어졌다면 즉시 닫기
            if alert.active and not detector.state.is_bad:
                alert.dismiss()

            if config.SHOW_PREVIEW_WINDOW:
                cv2.imshow(config.PREVIEW_WINDOW_NAME, annotated)

                if not trackbar_ready:
                    win = config.PREVIEW_WINDOW_NAME
                    cv2.createTrackbar(
                        "radius %", win,
                        int(detector.head_radius_ratio * 100), 200, on_radius_change,
                    )
                    cv2.createTrackbar(
                        "up-offset %", win,
                        int(detector.head_center_offset_ratio * 100), 150, on_offset_change,
                    )
                    cv2.createTrackbar(
                        "sustain 0.1s", win,
                        int(detector.sustained_bad_seconds * 10), 100, on_sustain_change,
                    )
                    cv2.createTrackbar(
                        "cooldown 0.1s", win,
                        int(runtime["cooldown_sec"] * 10), 600, on_cooldown_change,
                    )
                    cv2.createTrackbar(
                        "show 0.1s", win,
                        int(alert.display_sec * 10), 100, on_display_change,
                    )
                    cv2.createTrackbar(
                        "size %", win,
                        int(alert.size_ratio * 100), 100, on_size_change,
                    )
                    trackbar_ready = True

                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    break
                if key == ord("["):
                    detector.set_head_radius_ratio(detector.head_radius_ratio - 0.05)
                    cv2.setTrackbarPos(
                        "radius %", config.PREVIEW_WINDOW_NAME,
                        int(detector.head_radius_ratio * 100),
                    )
                    print(f"[INFO] radius_ratio = {detector.head_radius_ratio:.2f}")
                if key == ord("]"):
                    detector.set_head_radius_ratio(detector.head_radius_ratio + 0.05)
                    cv2.setTrackbarPos(
                        "radius %", config.PREVIEW_WINDOW_NAME,
                        int(detector.head_radius_ratio * 100),
                    )
                    print(f"[INFO] radius_ratio = {detector.head_radius_ratio:.2f}")

                try:
                    if cv2.getWindowProperty(
                        config.PREVIEW_WINDOW_NAME, cv2.WND_PROP_VISIBLE
                    ) < 1:
                        break
                except cv2.error:
                    break
            else:
                time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        # 종료 직전에 현재 조정값을 user_settings.json 에 저장 → 다음 실행 시 재사용
        settings.save({
            "head_radius_ratio": detector.head_radius_ratio,
            "head_center_offset_ratio": detector.head_center_offset_ratio,
            "sustained_bad_seconds": detector.sustained_bad_seconds,
            "cooldown_sec": runtime["cooldown_sec"],
            "display_sec": alert.display_sec,
            "size_ratio": alert.size_ratio,
        })
        cap.release()
        cv2.destroyAllWindows()
        detector.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
