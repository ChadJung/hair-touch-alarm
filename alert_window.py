"""Fullscreen-ish topmost GIF alert window.

Tkinter 는 메인 스레드에서만 안정적으로 동작하므로
이 모듈은 별도 프로세스로 실행되도록 설계되었다.

  - main.py 가 AlertWindow().show() 를 호출하면
    이 파일을 subprocess.Popen 으로 새 파이썬 프로세스로 띄운다.
  - 그 프로세스 안에서 Tk 메인 루프가 정상적으로 돈다.
  - ALERT_DISPLAY_SECONDS 가 지나면 스스로 종료한다.

GIF 파일이 없으면 큰 ✋ 이모지로 대체.
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
import time
import tkinter as tk
from pathlib import Path
from typing import Optional

from PIL import Image, ImageTk, ImageSequence

import config


def _pick_gif() -> Optional[Path]:
    if not config.GIF_DIR.exists():
        return None
    candidates = [p for p in config.GIF_DIR.iterdir() if p.suffix.lower() == ".gif"]
    if not candidates:
        return None
    return random.choice(candidates)


def _load_gif_frames(gif_path: Path, target_w: int, target_h: int):
    img = Image.open(gif_path)
    frames = []
    durations = []
    for frame in ImageSequence.Iterator(img):
        f = frame.convert("RGBA")
        ratio = min(target_w / f.width, target_h / f.height)
        new_size = (max(1, int(f.width * ratio)), max(1, int(f.height * ratio)))
        f = f.resize(new_size, Image.LANCZOS)
        frames.append(f)
        durations.append(frame.info.get("duration", 80))
    return frames, durations


def _run_alert_window(display_sec: float, size_ratio: float) -> None:
    root = tk.Tk()
    root.title("Hair Touch Alarm")
    root.attributes("-topmost", True)
    root.overrideredirect(True)
    try:
        root.attributes("-transparentcolor", "magenta")
    except tk.TclError:
        pass

    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    win_w = int(screen_w * size_ratio)
    win_h = int(screen_h * size_ratio)
    x = (screen_w - win_w) // 2
    y = (screen_h - win_h) // 2
    root.geometry(f"{win_w}x{win_h}+{x}+{y}")
    root.configure(bg="magenta")

    canvas = tk.Canvas(
        root, width=win_w, height=win_h,
        bg="magenta", highlightthickness=0, bd=0,
    )
    canvas.pack(fill="both", expand=True)

    gif_path = _pick_gif()
    frames_tk: list[ImageTk.PhotoImage] = []
    durations: list[int] = []

    if gif_path is not None:
        try:
            pil_frames, durations = _load_gif_frames(gif_path, win_w, win_h)
            frames_tk = [ImageTk.PhotoImage(f) for f in pil_frames]
        except Exception as e:
            print(f"[alert] failed to load gif {gif_path}: {e}", file=sys.stderr)
            frames_tk = []

    canvas.create_text(
        win_w // 2, win_h - 60,
        text=config.ALERT_MESSAGE,
        fill="#ff2d2d",
        font=("Malgun Gothic", 36, "bold"),
    )

    image_id = canvas.create_image(win_w // 2, win_h // 2, image=None)
    state = {"idx": 0}

    def tick() -> None:
        if not frames_tk:
            return
        canvas.itemconfigure(image_id, image=frames_tk[state["idx"]])
        delay = durations[state["idx"]] if state["idx"] < len(durations) else 80
        state["idx"] = (state["idx"] + 1) % len(frames_tk)
        root.after(max(20, int(delay)), tick)

    if frames_tk:
        tick()
    else:
        canvas.create_text(
            win_w // 2, win_h // 2,
            text="✋", fill="#ffeb3b",
            font=("Segoe UI Emoji", min(win_w, win_h) // 2, "bold"),
        )

    root.after(int(display_sec * 1000), root.destroy)
    root.mainloop()


class AlertWindow:
    """main 프로세스에서 사용하는 trigger. 호출 시 새 프로세스를 띄운다."""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen] = None
        self._shown_at: float = 0.0
        self.display_sec: float = config.ALERT_DISPLAY_SECONDS
        self.size_ratio: float = config.ALERT_SIZE_RATIO

    def set_display_sec(self, value: float) -> None:
        self.display_sec = max(0.1, float(value))

    def set_size_ratio(self, value: float) -> None:
        self.size_ratio = max(0.1, min(1.0, float(value)))

    @property
    def active(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def show(self) -> None:
        if self.active:
            return
        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.CREATE_NO_WINDOW
        self._proc = subprocess.Popen(
            [
                sys.executable, str(Path(__file__).resolve()),
                "--display-sec", f"{self.display_sec:.3f}",
                "--size-ratio", f"{self.size_ratio:.3f}",
            ],
            cwd=str(config.ROOT),
            creationflags=creationflags,
        )
        self._shown_at = time.monotonic()

    def dismiss(self) -> None:
        if not self.active:
            return
        if (time.monotonic() - self._shown_at) < config.ALERT_MIN_DISPLAY_SECONDS:
            return
        try:
            self._proc.terminate()
        except Exception:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--display-sec", type=float, default=config.ALERT_DISPLAY_SECONDS)
    parser.add_argument("--size-ratio", type=float, default=config.ALERT_SIZE_RATIO)
    args, _ = parser.parse_known_args()
    _run_alert_window(args.display_sec, args.size_ratio)
