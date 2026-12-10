"""다시기억 3단계: 판서·슬라이드 사진을 강의 녹음에 연결

원리: 사진에는 찍은 시각이 저장돼 있음(EXIF). 녹음 시작 시각 + 길이를 알면
"이 사진은 자료구조 12/2 강의 23분쯤에 찍었다"를 자동으로 알 수 있음.
사진 속 글자는 맥 내장 글자 인식(Vision)으로 뽑아서 검색되게 함. 비용 0.

사용법:
    python photos.py inbox/*.HEIC inbox/*.jpg
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta
from pathlib import Path

from db import connect
from embed import embed_passages, to_blob
from timetable import time_from_name
from vision import photo_search_text

MARGIN = timedelta(minutes=10)  # 녹음 시작 직전/종료 직후에 찍은 사진도 그 강의로 인정
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif"}


def _open_image(path: Path):
    from PIL import Image
    try:
        # 아이폰 기본 사진 형식(HEIC) 읽기. 단축어 사진은 이름이 .jpg여도 속은 HEIC일 수 있어서 항상 등록
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass
    return Image.open(path)


def taken_time(path: Path) -> str:
    """사진 찍은 시각: EXIF DateTimeOriginal(아이폰은 현지 시각으로 저장) -> 파일 이름 -> 파일 수정 시각"""
    try:
        exif = _open_image(path).getexif()
        raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal, 없으면 DateTime
        if raw:
            return datetime.strptime(raw, "%Y:%m:%d %H:%M:%S").isoformat(timespec="seconds")
    except Exception:
        pass
    return time_from_name(path) or datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")


def ocr(path: Path) -> str:
    """맥 내장 Vision으로 글자 인식 (한국어+영어). 위에서 아래, 왼쪽에서 오른쪽 순서로 정렬"""
    try:
        from ocrmac import ocrmac
    except ImportError:
        print("   ⚠️  ocrmac이 없어서 글자 인식은 건너뜀 (pip install ocrmac)")
        return ""
    try:
        anns = ocrmac.OCR(str(path), language_preference=["ko-KR", "en-US"]).recognize()
    except Exception as e:
        print(f"   ⚠️  글자 인식 실패: {e}")
        return ""
    # bbox = (x, y, w, h), 원점이 왼쪽 아래라서 y가 클수록 위쪽
    anns.sort(key=lambda a: (-round(a[2][1], 2), a[2][0]))
    return " ".join(a[0] for a in anns if a[1] > 0.3)


def find_lecture(conn, taken_at: str):
    t = datetime.fromisoformat(taken_at)
    for lec in conn.execute("SELECT id, recorded_at, duration FROM lectures").fetchall():
        start = datetime.fromisoformat(lec["recorded_at"])
        end = start + timedelta(seconds=lec["duration"] or 0)
        if start - MARGIN <= t <= end + MARGIN:
            offset = (t - start).total_seconds()
            return lec["id"], max(0.0, min(offset, lec["duration"] or offset))
    return None, None


def relink_photos(conn) -> int:
    """아직 강의에 연결 안 된 사진들을 다시 연결 시도 (사진을 녹음보다 먼저 넣은 경우)"""
    n = 0
    for p in conn.execute("SELECT id, taken_at FROM photos WHERE lecture_id IS NULL").fetchall():
        lid, off = find_lecture(conn, p["taken_at"])
        if lid:
            conn.execute("UPDATE photos SET lecture_id = ?, offset = ? WHERE id = ?", (lid, off, p["id"]))
            n += 1
    conn.commit()
    return n


def add_photo(conn, path: Path, run_ocr: bool = True) -> None:
    path = path.resolve()
    if conn.execute("SELECT 1 FROM photos WHERE path = ?", (str(path),)).fetchone():
        print(f"⏭  이미 처리됨: {path.name}")
        return
    taken = taken_time(path)
    lid, off = find_lecture(conn, taken)
    text = ocr(path) if run_ocr else ""
    # 그림 이해(AI 설명)는 vision.py가 나중에 따로 채움. 지금은 글자만으로 색인
    emb = to_blob(embed_passages([photo_search_text(None, text)])[0]) if text.strip() else None
    conn.execute(
        "INSERT INTO photos (path, taken_at, lecture_id, offset, ocr_text, embedding) VALUES (?, ?, ?, ?, ?, ?)",
        (str(path), taken, lid, off, text, emb),
    )
    conn.commit()
    where = f"강의 #{lid}의 {int(off // 60)}분 지점" if lid else "연결된 강의 없음 (녹음 넣으면 자동 연결)"
    print(f"🖼  {path.name} ({taken[5:16]}) → {where} | 글자 {len(text)}자")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--no-ocr", action="store_true")
    args = p.parse_args()
    conn = connect()
    for f in args.files:
        if f.suffix.lower() in IMAGE_EXT:
            add_photo(conn, f, not args.no_ocr)


if __name__ == "__main__":
    main()
