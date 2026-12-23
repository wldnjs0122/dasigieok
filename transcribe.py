"""다시기억 1단계: 녹음 파일 -> 타임스탬프 붙은 텍스트 -> DB 저장 -> 의미 검색 색인

사용법:
    python transcribe.py 녹음파일.m4a                  (과목은 시간표로 자동 판별)
    python transcribe.py 녹음파일.m4a --course 자료구조  (직접 지정)
보통은 inbox.py가 알아서 불러줌.
"""
from __future__ import annotations

import argparse
import subprocess
from datetime import datetime
from pathlib import Path

import numpy as np

from db import connect
from index import index_lecture
from photos import relink_photos
from timetable import course_at, time_from_name
from tools import ensure_ffmpeg, media_info

# 8GB 맥북 에어 기준: turbo 모델이 정확도/속도/메모리 균형이 가장 좋음 (~1.6GB)
# 메모리가 부족하면 --model mlx-community/whisper-small-mlx 로 바꿔서 실행
DEFAULT_MODEL = "mlx-community/whisper-large-v3-turbo"
SAMPLE_RATE = 16000   # Whisper가 받는 소리 형식 (1초에 16000개)
PIECE = 30 * 60       # 초. 긴 녹음은 이만큼씩 나눠서 받아씀 (아래 run_whisper 설명)
TAIL = 60             # 초. 조각 끝에서 이 안에 시작한 마지막 문장은 잘렸을 수 있어서 다음 조각에서 다시 들음
AUDIO_EXT = {".m4a", ".mp3", ".wav", ".aac", ".mp4", ".mov", ".qta"}


def probe(path: Path) -> tuple[str, float | None]:
    """녹음 시작 시각과 길이.
    시각 우선순위: 파일 이름(단축어가 붙인 시각) -> 파일 메타데이터(creation_time) -> 파일 수정 시각"""
    meta_when, dur = media_info(path)
    when = time_from_name(path) or meta_when
    if when is None:
        when = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    return when, dur


def load_piece(path: Path, start: float, length: float) -> np.ndarray:
    """녹음의 start초부터 length초만 읽기"""
    r = subprocess.run(
        [ensure_ffmpeg(), "-nostdin", "-v", "error", "-ss", str(start), "-t", str(length), "-i", str(path),
         "-vn", "-f", "s16le", "-ac", "1", "-acodec", "pcm_s16le", "-ar", str(SAMPLE_RATE), "-"],
        capture_output=True,
    )
    if r.returncode:
        raise RuntimeError(f"녹음을 읽지 못했어요: {r.stderr.decode(errors='replace').strip()[-300:]}")
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768.0


def run_whisper(path: Path, course: str, model: str, duration: float | None = None) -> list[dict]:
    """긴 녹음은 30분씩 나눠서 받아쓰고 시각을 이어 붙임.
    Whisper는 파일 전체를 한 번에 메모리에 올려서, 3시간짜리면 소리 처리에만 몇 GB가 필요함 (8GB 맥북엔 무리)"""
    ensure_ffmpeg()
    import mlx_whisper  # 애플 칩(M1/M2/M3) 전용 Whisper. 맥 GPU로 돌아가서 빠름

    out: list[dict] = []
    pos = 0.0
    while True:
        audio = load_piece(path, pos, PIECE)
        got = len(audio) / SAMPLE_RATE
        if got < 0.5:
            break
        if duration and duration > PIECE:
            print(f"   ⏳ {pos / 60:.0f}분 / {duration / 60:.0f}분", flush=True)
        result = mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=model,
            language="ko",
            # 수업 관련 단어를 미리 알려주면 전문용어 인식률이 올라감
            initial_prompt=f"{course} 수업 강의 녹음입니다.",
            # 조용한 구간에서 같은 문장을 반복 생성하는 현상(환각) 줄이기
            condition_on_previous_text=False,
        )
        segs = [s for s in result["segments"] if s["text"].strip()]
        last_piece = got < PIECE - 1
        step = got
        # 조각 경계에서 말이 잘리지 않게: 마지막 문장은 버리고, 다음 조각을 그 문장 처음부터 시작
        if not last_piece and len(segs) > 1 and segs[-1]["start"] > got - TAIL:
            step = segs.pop()["start"]
        out += [{"start": pos + s["start"], "end": pos + s["end"], "text": s["text"]} for s in segs]
        if last_piece:
            break
        pos += step
    return out


def transcribe(path: Path, course: str | None = None, model: str = DEFAULT_MODEL, conn=None) -> int | None:
    conn = conn or connect()
    path = path.resolve()
    if conn.execute("SELECT 1 FROM lectures WHERE audio_path = ?", (str(path),)).fetchone():
        print(f"⏭  이미 처리됨: {path.name}")
        return None

    when, dur = probe(path)
    course = course or course_at(when)
    print(f"🎧 받아쓰는 중: {path.name}  [{course} · {when[:16].replace('T', ' ')}]  (1시간 녹음이면 몇 분 걸림)")
    segments = run_whisper(path, course, model, dur)
    duration = dur or (segments[-1]["end"] if segments else 0)

    cur = conn.execute(
        "INSERT INTO lectures (course, recorded_at, audio_path, duration) VALUES (?, ?, ?, ?)",
        (course, when, str(path), duration),
    )
    lid = cur.lastrowid
    conn.executemany(
        "INSERT INTO segments (lecture_id, start, end, text) VALUES (?, ?, ?, ?)",
        [(lid, s["start"], s["end"], s["text"].strip()) for s in segments],
    )
    conn.commit()
    print(f"✅ 받아쓰기 완료: {len(segments)}개 문장, {duration / 60:.0f}분 분량")

    n = index_lecture(conn, lid)
    print(f"🗂  의미 검색 색인 완료: {n}개 묶음")
    linked = relink_photos(conn)  # 사진을 녹음보다 먼저 넣었으면 이제 연결
    if linked:
        print(f"🖼  사진 {linked}장을 이 강의에 연결")
    return lid


def main():
    p = argparse.ArgumentParser(description="녹음 파일을 받아써서 다시기억 DB에 저장")
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--course", help="과목명. 생략하면 timetable.json으로 자동 판별")
    p.add_argument("--model", default=DEFAULT_MODEL)
    args = p.parse_args()
    for f in args.files:
        transcribe(f, args.course, args.model)


if __name__ == "__main__":
    main()
