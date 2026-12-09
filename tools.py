"""ffmpeg 준비: brew 없이 pip 패키지(imageio-ffmpeg)에 들어 있는 ffmpeg를 사용

brew로 ffmpeg를 설치하면 맥에 따라 소스부터 컴파일해서 몇 시간 걸릴 수 있음.
imageio-ffmpeg는 맥(애플 칩)용 ffmpeg 실행 파일을 통째로 담고 있어서 pip 설치만 하면 끝.
Whisper는 'ffmpeg'라는 이름으로 찾기 때문에, data/bin/ffmpeg 바로가기를 만들어 PATH 앞에 끼워 넣음.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from db import ROOT

_BIN = ROOT / "data" / "bin"


def ensure_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe  # brew 등으로 이미 깔려 있으면 그걸 사용
    import imageio_ffmpeg

    real = Path(imageio_ffmpeg.get_ffmpeg_exe())
    _BIN.mkdir(parents=True, exist_ok=True)
    link = _BIN / "ffmpeg"
    if link.is_symlink() and not link.exists():
        link.unlink()  # 가상환경을 새로 만들어서 바로가기가 깨진 경우
    if not link.exists():
        link.symlink_to(real)
    os.environ["PATH"] = f"{_BIN}{os.pathsep}{os.environ.get('PATH', '')}"
    return str(link)


def media_info(path: Path) -> tuple[str | None, float | None]:
    """오디오 파일의 녹음 시각(현지 시각)과 길이(초). ffprobe 없이 `ffmpeg -i` 출력에서 읽음"""
    try:
        err = subprocess.run(
            [ensure_ffmpeg(), "-hide_banner", "-i", str(path)],
            capture_output=True, text=True, errors="replace",
        ).stderr
    except Exception:
        return None, None

    dur = None
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", err)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))

    when = None
    m = re.search(r"creation_time\s*:\s*(\S+)", err)
    if m:
        try:
            # UTC로 저장된 값을 맥의 현지 시각(한국 시간)으로 변환
            dt = datetime.fromisoformat(m.group(1).replace("Z", "+00:00")).astimezone()
            if dt.year > 1970:  # 0으로 채워진 가짜 값 거르기
                when = dt.replace(tzinfo=None).isoformat(timespec="seconds")
        except ValueError:
            pass
    return when, dur
