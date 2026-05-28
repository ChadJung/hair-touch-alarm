# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Hair Touch Alarm — Python desktop app that uses the PC webcam + MediaPipe Pose to detect when the user's hand lingers on their head (fidgeting), then pops a centered GIF alert. Windows-first (Tkinter `CREATE_NO_WINDOW`, `cv2.CAP_DSHOW`, Malgun Gothic font), Python 3.10–3.12 (mediapipe constraint).

## Commands

```powershell
# Setup (first time)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Run
python main.py
```

No tests, no linter, no build step. The MediaPipe pose model auto-downloads to `models/pose_landmarker_lite.task` on first run (see `detector.ensure_model`).

Runtime controls in the preview window: `q`/`ESC` to quit, `[`/`]` to shrink/grow head radius. All thresholds are also exposed as OpenCV trackbars in the preview window.

## Architecture

Three cooperating pieces with a deliberate split:

1. **`main.py` — capture loop.** Single-threaded OpenCV loop: grab frame → mirror → `detector.process(frame)` → check `should_trigger_alert()` → `AlertWindow.show()`. Also owns the OpenCV preview window and trackbars. Persists trackbar/keystroke adjustments via `settings.save()` in the `finally` block so the next run starts where the user left off.

2. **`detector.py` — pose geometry + state machine.** Wraps MediaPipe Tasks `PoseLandmarker` (VIDEO running mode, 1 pose). Computes:
   - Head circle: center = nose, shifted up by `shoulder_width * HEAD_CENTER_OFFSET_RATIO`; radius = `shoulder_width * HEAD_RADIUS_RATIO`. All in normalized coords — works regardless of camera distance, no calibration step.
   - Hand-to-head distance: for each hand, takes the **min** of (wrist, pinky, index, thumb) landmark distances. This compensates for Pose's wrist-only "official" hand tracking by opportunistically using the fingertips Pose also emits (lower-confidence but free).
   - "Bad" state when either hand's normalized distance < 1.0 (inside the circle). `bad_since` timestamp starts on entry; `should_trigger_alert()` returns true once `(now - bad_since) >= sustained_bad_seconds`.
   - HUD + skeleton overlay are drawn inside `process()` and returned as the annotated frame.

3. **`alert_window.py` — Tkinter overlay, runs as a subprocess.** Tkinter is unstable when not on the main thread, and the main thread is already owned by the OpenCV loop. So `AlertWindow.show()` calls `subprocess.Popen([sys.executable, __file__, ...])` to launch a fresh Python process whose `__main__` runs `_run_alert_window()` — a topmost borderless `Tk` window with a randomly-picked animated GIF from `assets/gifs/` (falls back to a giant ✋ if the folder is empty). The window self-destructs after `--display-sec`. `dismiss()` calls `proc.terminate()` but respects `ALERT_MIN_DISPLAY_SECONDS` to prevent flicker when the user briefly drops their hand.

### Config layering

`config.py` defines **factory defaults**. `settings.py` reads/writes `user_settings.json` for **user overrides** (set by trackbars or `[`/`]` keys at runtime). On startup, `main.py` loads `user_settings.json` and applies any keys present, overriding the defaults. When adding a new tunable, the pattern is:

1. Add default to `config.py`.
2. Add a setter on `HairTouchDetector` or `AlertWindow` that clamps the value.
3. In `main.py`: read from `saved` dict at startup, create a trackbar, save it back in the `finally` block.

### Coordinate convention

MediaPipe gives **normalized** landmark coords (`x`, `y` in 0..1). Distances and the head radius are kept in normalized space. The shoulder width (`abs(ls.x - rs.x)`) is the unit of scale for everything head-related, so detection is automatically resolution- and distance-independent. When drawing, multiply by frame `w`/`h` — note that `head_radius * w` is used for both axes since shoulder width is an x-axis measurement.

### Known platform coupling

- `cv2.CAP_DSHOW` is Windows-specific (DirectShow backend); change for Linux/macOS.
- `subprocess.CREATE_NO_WINDOW` is gated by `sys.platform == "win32"`.
- Font `Malgun Gothic` is Windows-only.
- The alert message and `README.md` are in Korean; preserve Korean strings when editing user-facing text.
