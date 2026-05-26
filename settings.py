"""런타임 조정값 영속화.

main.py 가 종료될 때 트랙바/키로 변경한 값을 `user_settings.json` 에 저장하고,
다음 실행 시 자동으로 로드해서 같은 값으로 시작한다.

config.py 의 값은 "공장 초기값" 역할이고, 사용자가 직접 조정한 값이
user_settings.json 에 있으면 그게 우선 적용된다.
"""
from __future__ import annotations

import json
import sys
from typing import Any

import config

STATE_FILE = config.ROOT / "user_settings.json"


def load() -> dict[str, Any]:
    if not STATE_FILE.exists():
        return {}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
        return {}
    except Exception as e:
        print(f"[WARN] Failed to load {STATE_FILE.name}: {e}", file=sys.stderr)
        return {}


def save(data: dict[str, Any]) -> None:
    try:
        STATE_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        print(f"[WARN] Failed to save {STATE_FILE.name}: {e}", file=sys.stderr)
