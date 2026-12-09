"""새 녹음·사진 한 번에 처리: 녹음은 받아쓰기, 사진은 강의에 연결. 처리한 파일은 archive/로 옮김

가져오는 곳:
  1) ~/dasigieok/inbox            (에어드롭으로 직접 넣은 파일)
  2) iCloud Drive/Shortcuts/다시기억 (아이폰 단축어가 자동으로 올린 파일)

사용법:
    python inbox.py          직접 실행
    python inbox.py --auto   자동 실행용 (새 파일 없으면 조용히 끝, 끝나면 맥 알림)
"""
from __future__ import annotations

import argparse
import fcntl
import shutil
import subprocess
import sys
import time
from pathlib import Path

from db import ROOT, connect
from index import index_lecture
from photos import IMAGE_EXT, add_photo
from transcribe import AUDIO_EXT, transcribe

INBOX = ROOT / "inbox"
ARCHIVE = ROOT / "archive"
LOCK = ROOT / "data" / "inbox.lock"

# 단축어 '파일 저장' 동작의 기본 위치(iCloud Drive/Shortcuts)가 맥에서는 이 경로에 있음
ICLOUD = Path.home() / "Library/Mobile Documents/iCloud~is~workflow~my~workflows/Documents/다시기억"
SOURCES = [INBOX, ICLOUD]

SETTLE = 60  # 초. 수정된 지 이보다 짧으면 아직 업로드 중일 수 있어서 다음 번에 처리


def notify(msg: str) -> None:
    """맥 오른쪽 위 알림 띄우기"""
    try:
        subprocess.run(
            ["osascript", "-e", f'display notification "{msg}" with title "다시기억"'],
            capture_output=True,
        )
    except FileNotFoundError:
        pass


def request_icloud_downloads(folder: Path) -> None:
    """iCloud에만 있고 맥에 아직 안 내려온 파일(.이름.icloud)은 다운로드 요청만 해두고 다음 번에 처리"""
    for ph in folder.glob(".*.icloud"):
        real = folder / ph.name[1:-len(".icloud")]
        try:
            subprocess.run(["brctl", "download", str(real)], capture_output=True)
        except FileNotFoundError:
            pass


def collect() -> list[Path]:
    files = []
    now = time.time()
    for src in SOURCES:
        if not src.is_dir():
            continue
        request_icloud_downloads(src)
        for p in src.iterdir():
            if not p.is_file() or p.name.startswith("."):
                continue
            if p.suffix.lower() not in AUDIO_EXT | IMAGE_EXT:
                continue
            if now - p.stat().st_mtime < SETTLE:
                continue  # 아직 쓰는 중이거나 업로드 중
            files.append(p)
    return sorted(files)


def move_to_archive(f: Path) -> Path:
    ARCHIVE.mkdir(exist_ok=True)
    dest = ARCHIVE / f.name
    i = 1
    while dest.exists():  # 아이폰 녹음은 이름이 겹치기 쉬워서("새로운 녹음") 번호 붙이기
        dest = ARCHIVE / f"{f.stem}_{i}{f.suffix}"
        i += 1
    shutil.move(str(f), dest)
    return dest


def finish_unindexed() -> int:
    """받아쓰기는 끝났는데 검색 색인 전에 멈춘 강의가 있으면 마저 색인"""
    conn = connect()
    todo = conn.execute(
        "SELECT id FROM lectures WHERE id NOT IN (SELECT DISTINCT lecture_id FROM chunks)"
    ).fetchall()
    for r in todo:
        n = index_lecture(conn, r["id"])
        print(f"🗂  밀린 색인 마저 처리: 강의 #{r['id']} ({n}개 묶음)")
    return len(todo)


def run(auto: bool = False) -> None:
    INBOX.mkdir(exist_ok=True)
    fixed = finish_unindexed()
    files = collect()
    audio = [f for f in files if f.suffix.lower() in AUDIO_EXT]
    images = [f for f in files if f.suffix.lower() in IMAGE_EXT]
    if not files:
        if not auto and not fixed:
            print("📭 새 파일이 없어요. inbox에 녹음이나 사진을 넣고 다시 실행하세요.")
        return

    print(f"\n===== {time.strftime('%Y-%m-%d %H:%M')} · 녹음 {len(audio)}개, 사진 {len(images)}장 =====")
    conn = connect()
    done_audio = done_img = 0
    # 녹음을 먼저 처리해야 사진이 바로 강의에 연결됨
    for f in audio:
        moved = move_to_archive(f)
        try:
            if transcribe(moved, conn=conn):
                done_audio += 1
        except BaseException as e:
            # 실패하거나 Ctrl+C로 멈추면 원래 자리로 되돌려서 다음에 다시 처리되게
            shutil.move(str(moved), f)
            if isinstance(e, KeyboardInterrupt):
                print(f"\n⏹  멈춤: {f.name}은 원래 폴더로 되돌려 놨어요")
                raise
            print(f"❌ {f.name} 처리 실패 (원래 폴더로 되돌림): {e}")
    for f in images:
        try:
            add_photo(conn, move_to_archive(f))
            done_img += 1
        except Exception as e:
            print(f"❌ {f.name} 처리 실패: {e}")

    summary = f"녹음 {done_audio}개, 사진 {done_img}장 정리 완료"
    print(f"\n🎉 {summary}")
    if auto:
        notify(summary)
    else:
        print("검색: python search.py 검색어   /   화면: python app.py")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--auto", action="store_true", help="자동 실행용: 조용히, 끝나면 알림")
    args = p.parse_args()

    # 1시간짜리 녹음을 받아쓰는 중에 다음 자동 실행이 겹치면 안 되니 잠금
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if not args.auto:
                print("⏳ 이미 처리 중이에요. 끝나면 다시 실행하세요.")
            sys.exit(0)
        try:
            run(args.auto)
        except KeyboardInterrupt:
            sys.exit(130)


if __name__ == "__main__":
    main()
