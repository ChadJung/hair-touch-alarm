"""Configuration for hair-touch-alarm."""
from pathlib import Path

# --- Detection ---
CAMERA_INDEX = 0                      # 기본 웹캠
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
MIN_DETECTION_CONFIDENCE = 0.6
MIN_TRACKING_CONFIDENCE = 0.6

# --- Hair-touch rule ---
# 머리 영역 = 원(中심, 반경). 손목이 이 원 안에 들어오면 "머리 만지작" 으로 간주.
#
# 중심 y 위치는 코(NOSE) 에서 위쪽(작은 y) 방향으로
#   shoulder_width * HEAD_CENTER_OFFSET_RATIO
# 만큼 이동한 지점. 0 이면 코 위치, 양수가 클수록 정수리/머리카락 영역으로 이동.
# 머리카락 만지는 동작을 잡으려면 0.3 ~ 0.6 권장.
HEAD_CENTER_OFFSET_RATIO = 0.45

# 머리 영역 가로 반경(x축) = shoulder_width * 이 값. 0.6 ~ 0.9 권장.
HEAD_RADIUS_RATIO = 0.75

# 머리 영역 타원의 가로:세로 비. 3.0 = 좌우로 긴 납작한 타원.
# 좌우 두리번거릴 때 머리 위치가 옆으로 이동하므로 옆으로 넓게 잡는 게 잘 잡힘.
HEAD_ASPECT_RATIO = 3.0

# 머리 만지작 자세가 이 시간(초) 이상 지속되면 알람 발동.
# 짧으면 머리를 잠깐 긁기만 해도 발동, 길면 한참 만져야 발동.
SUSTAINED_BAD_SECONDS = 2.0

# 알람 한 번 발동 후 다시 발동할 때까지의 쿨다운(초).
ALARM_COOLDOWN_SECONDS = 10.0

# 손목/손가락 visibility 최소값 — 머리에 가려져 가시성이 떨어져도
# 트리거되도록 낮게 유지. 너무 낮으면 손이 화면 밖일 때 오탐.
MIN_WRIST_VISIBILITY = 0.3

# --- Alert window ---
ALERT_DISPLAY_SECONDS = 3.0           # GIF가 화면에 머무는 최대 시간
ALERT_MIN_DISPLAY_SECONDS = 1.0       # 깜빡임 방지 — 최소한 이 시간은 보장
ALERT_SIZE_RATIO = 0.6                # 화면 너비/높이 대비 알림창 크기 비율
ALERT_MESSAGE = "머리 그만 만져!"

# --- Assets ---
ROOT = Path(__file__).parent
GIF_DIR = ROOT / "assets" / "gifs"

# --- Debug ---
SHOW_PREVIEW_WINDOW = True            # 웹캠 미리보기 표시 (디버그용)
PREVIEW_WINDOW_NAME = "Hair Touch Alarm - Preview (q to quit)"
