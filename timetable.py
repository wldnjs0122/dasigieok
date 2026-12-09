"""시간표로 과목 자동 판별: 녹음 시각이 '수요일 10:05'면 -> AI창업실무"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from db import ROOT

# 단축어가 붙이는 파일 이름: 20261209_1005.m4a, 20261209_100512.jpg 같은 형식
_NAME_TIME = re.compile(r"(20\d{6})[_\- ]?(\d{4})(\d{2})?")


def time_from_name(path: Path) -> str | None:
    """파일 이름에 찍힌 시각 읽기. iCloud로 옮겨지면 파일 수정 시각이 바뀌어서 이름이 제일 믿을 만함"""
    m = _NAME_TIME.search(path.stem)
    if not m:
        return None
    try:
        dt = datetime.strptime(m.group(1) + m.group(2) + (m.group(3) or "00"), "%Y%m%d%H%M%S")
        return dt.isoformat(timespec="seconds")
    except ValueError:
        return None

DAYS = "월화수목금토일"
MARGIN = timedelta(minutes=15)  # 수업 시작 15분 전 ~ 끝나고 15분 후까지 인정


def load() -> list[dict]:
    path = ROOT / "timetable.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("수업", [])


def course_at(when: str | datetime, default: str = "기타") -> str:
    t = datetime.fromisoformat(when) if isinstance(when, str) else when
    for c in load():
        if DAYS[t.weekday()] != c["요일"]:
            continue
        start = datetime.combine(t.date(), datetime.strptime(c["시작"], "%H:%M").time())
        end = datetime.combine(t.date(), datetime.strptime(c["끝"], "%H:%M").time())
        if start - MARGIN <= t <= end + MARGIN:
            return c["과목"]
    return default
