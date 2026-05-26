# ✋ Hair Touch Alarm

PC 웹캠으로 손과 머리 위치를 추적해서, **손으로 머리를 일정 시간 이상 만지작거리면 화면 중앙에 알람을 띄워주는** 데스크톱 프로그램입니다.

(자매품: 거북목 감지 → `../turtle-neck-alarm`)

## 동작 원리

1. MediaPipe Pose 로 매 프레임 33개 신체 랜드마크를 추적합니다 (코, 양 귀, 어깨, 양 손목 등).
2. **머리 영역**을 동적으로 계산합니다:
   - 중심 = 코
   - 반경 = 어깨너비 × `HEAD_RADIUS_RATIO` (기본 0.75)
   - → 사용자 체형/카메라 거리에 자동 적응 (캘리브레이션 불필요)
3. 좌/우 손목 중 **하나라도** 머리 원 안에 들어와 있고, 그 상태가 **2초 이상** 지속되면 "머리 만지작"으로 판정합니다.
4. 화면 중앙에 큰 GIF + "머리 그만 만져!" 메시지가 3초간 뜨고 자동으로 사라집니다.
5. 알람이 뜨면 10초 쿨다운 동안은 다시 뜨지 않습니다.

## 설치

Python 3.10 이상 권장 (mediapipe 는 3.12 까지 지원).

```powershell
cd C:\Users\sjjung\workspace\hair-touch-alarm
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 실행

```powershell
python main.py
```

미리보기 창에서:
- 사람이 잡히면 머리 위에 **초록 원**이 그려집니다 (= 머리 영역).
- 손목이 그 원 안으로 들어오면 원이 **빨간색**으로 바뀌고 카운트가 올라갑니다.
- 2초 이상 지속되면 GIF 알람.

키:
- `q` / `ESC` : 종료
- `[` / `]` : 머리 반경 비율 줄이기/늘리기

미리보기 창의 트랙바로도 모든 값을 실시간 조정할 수 있습니다.

## GIF 추가하기

`assets/gifs/` 폴더에 `.gif` 파일을 넣어두면 알림 때마다 랜덤으로 하나가 뽑힙니다. 파일이 없으면 큰 ✋ 이모지가 표시됩니다.

## 설정 (config.py)

| 항목 | 기본값 | 설명 |
|---|---|---|
| `HEAD_RADIUS_RATIO` | `0.75` | 머리 영역 반경 = 어깨너비 × 이 값. 작을수록 둔감, 클수록 예민 |
| `SUSTAINED_BAD_SECONDS` | `2.0` | 손이 머리에 이 시간(초) 이상 닿아야 알람 |
| `ALARM_COOLDOWN_SECONDS` | `10.0` | 알람 후 다음 알람까지 최소 간격 |
| `ALERT_DISPLAY_SECONDS` | `3.0` | GIF 표시 시간 |
| `ALERT_SIZE_RATIO` | `0.6` | 화면 대비 알람창 크기 |
| `MIN_WRIST_VISIBILITY` | `0.5` | 손목 인식 신뢰도 임계값 |
| `CAMERA_INDEX` | `0` | 웹캠이 여러 개면 1, 2... |
| `SHOW_PREVIEW_WINDOW` | `True` | 미리보기 끄려면 `False` |

## 파일 구조

```
hair-touch-alarm/
├── main.py            # 진입점 (캡쳐 루프 + 알람 트리거)
├── detector.py        # MediaPipe 기반 손-머리 거리 감지
├── alert_window.py    # 중앙 GIF 오버레이 (Tkinter, 별도 프로세스)
├── config.py          # 모든 설정값
├── requirements.txt
├── assets/gifs/       # 알람용 GIF
├── models/            # Pose Landmarker 모델 (최초 실행 시 자동 다운로드)
└── README.md
```

## 알려진 한계

- **손목 기준 판정**: MediaPipe Pose 는 손목까지만 잡고 손가락은 안 잡습니다. 손가락 끝이 머리에 닿았지만 손목은 아직 머리 영역 밖이면 약간 늦게 감지될 수 있습니다. 필요하면 Hand Landmarker 를 추가로 붙이면 정확도가 올라가지만 무거워집니다.
- **정면 웹캠 한계**: 머리 뒤쪽을 만지는 동작은 손이 머리 뒤로 가려져 손목 랜드마크가 안 잡힐 수 있습니다 (visibility 낮음 → 자동으로 무시).
- **턱을 괴는 동작**: 손이 머리 영역(코 중심) 밖에 있을 가능성이 높아 보통 잡히지 않습니다 — 필요하면 `HEAD_RADIUS_RATIO` 를 키우세요.
- **모자/긴 머리**: 모델은 머리카락 형상이 아니라 얼굴/어깨 위치를 보므로 영향 없음.

## 트러블슈팅

- `Cannot open camera index 0` → 다른 앱(Zoom, Teams 등)이 카메라를 점유 중. `config.CAMERA_INDEX` 를 `1` 로 변경.
- 알람이 너무 자주 뜸 → `HEAD_RADIUS_RATIO` 를 `0.6` 으로 낮추거나 `SUSTAINED_BAD_SECONDS` 를 늘리세요.
- 알람이 안 뜸 → 미리보기 창 상단의 `L=` / `R=` 값을 보세요. 손을 머리에 댔는데도 1.0 미만으로 안 떨어지면 `HEAD_RADIUS_RATIO` 를 `0.9` 정도로 올리세요.
- 머리 뒤를 만질 때 안 잡힘 → 정면 웹캠의 한계입니다 (위 한계 항목 참조).
