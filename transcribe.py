"""다시기억 1단계: 녹음 파일 -> 타임스탬프 붙은 텍스트 -> DB 저장 -> 의미 검색 색인

사용법:
    python transcribe.py 녹음파일.m4a                  (과목은 시간표로 자동 판별)
    python transcribe.py 녹음파일.m4a --course 자료구조  (직접 지정)
보통은 inbox.py가 알아서 불러줌.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from db import connect
from index import index_lecture
from photos import relink_photos
from timetable import course_at, time_from_name
from tools import ensure_ffmpeg, media_info

# 8GB 맥북 에어 기준: turbo 모델이 정확도/속도/메모리 균형이 가장 좋음 (~1.6GB)
# 메모리가 부족하면 --model mlx-community/whisper-small-mlx 로 바꿔서 실행
DEFAULT_MODEL = "mlx-community/whisper-large-v3-turbo"
AUDIO_EXT = {".m4a", ".mp3", ".wav", ".aac", ".mp4", ".mov", ".qta"}


def probe(path: Path) -> tuple[str, float | None]:
    """녹음 시작 시각과 길이.
    시각 우선순위: 파일 이름(단축어가 붙인 시각) -> 파일 메타데이터(creation_time) -> 파일 수정 시각"""
    meta_when, dur = media_info(path)
    when = time_from_name(path) or meta_when
    if when is None:
        when = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    return when, dur


def run_whisper(path: Path, course: str, model: str) -> list[dict]:
    ensure_ffmpeg()  # Whisper가 오디오를 읽을 때 ffmpeg를 씀
    import mlx_whisper  # 애플 칩(M1/M2/M3) 전용 Whisper. 맥 GPU로 돌아가서 빠름

    result = mlx_whisper.transcribe(
        str(path),
        path_or_hf_repo=model,
        language="ko",
        # 수업 관련 단어를 미리 알려주면 전문용어 인식률이 올라감
        initial_prompt=f"{course} 수업 강의 녹음입니다.",
        # 조용한 구간에서 같은 문장을 반복 생성하는 현상(환각) 줄이기
        condition_on_previous_text=False,
    )
    return [s for s in result["segments"] if s["text"].strip()]


def transcribe(path: Path, course: str | None = None, model: str = DEFAULT_MODEL, conn=None) -> int | None:
    conn = conn or connect()
    path = path.resolve()
    if conn.execute("SELECT 1 FROM lectures WHERE audio_path = ?", (str(path),)).fetchone():
        print(f"⏭  이미 처리됨: {path.name}")
        return None

    when, dur = probe(path)
    course = course or course_at(when)
    print(f"🎧 받아쓰는 중: {path.name}  [{course} · {when[:16].replace('T', ' ')}]  (1시간 녹음이면 몇 분 걸림)")
    segments = run_whisper(path, course, model)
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
