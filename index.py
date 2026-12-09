"""받아쓴 문장들을 약 30초씩 묶고 임베딩을 계산해서 저장

transcribe.py가 끝나면 자동으로 불림. 직접 다시 돌리고 싶으면:
    python index.py          (아직 색인 안 된 강의만)
    python index.py --all    (전부 다시)
"""
from __future__ import annotations

import argparse

from db import connect
from embed import embed_passages, to_blob

WINDOW = 30.0  # 초. 너무 짧으면 맥락이 없고, 너무 길면 여러 주제가 섞임


def make_chunks(segments) -> list[dict]:
    chunks, cur = [], []
    for s in segments:
        cur.append(s)
        if cur[-1]["end"] - cur[0]["start"] >= WINDOW:
            chunks.append(cur)
            cur = cur[-1:]  # 마지막 문장을 다음 묶음과 겹쳐서 경계에서 말이 잘리는 것 방지
    # 남은 게 '겹치기용으로 남긴 문장 1개'뿐이면 이미 앞 묶음에 들어있으니 버림
    if cur and (len(cur) > 1 or not chunks):
        chunks.append(cur)
    return [
        {"start": c[0]["start"], "end": c[-1]["end"], "text": " ".join(s["text"] for s in c)}
        for c in chunks
    ]


def index_lecture(conn, lecture_id: int) -> int:
    conn.execute("DELETE FROM chunks WHERE lecture_id = ?", (lecture_id,))
    segs = conn.execute(
        "SELECT start, end, text FROM segments WHERE lecture_id = ? ORDER BY start", (lecture_id,)
    ).fetchall()
    chunks = make_chunks(segs)
    if not chunks:
        return 0
    vecs = embed_passages([c["text"] for c in chunks])
    conn.executemany(
        "INSERT INTO chunks (lecture_id, start, end, text, embedding) VALUES (?, ?, ?, ?, ?)",
        [(lecture_id, c["start"], c["end"], c["text"], to_blob(v)) for c, v in zip(chunks, vecs)],
    )
    conn.commit()
    return len(chunks)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--all", action="store_true", help="이미 색인된 강의도 다시")
    args = p.parse_args()
    conn = connect()
    sql = "SELECT id, course, recorded_at FROM lectures"
    if not args.all:
        sql += " WHERE id NOT IN (SELECT DISTINCT lecture_id FROM chunks)"
    for lec in conn.execute(sql).fetchall():
        n = index_lecture(conn, lec["id"])
        print(f"🗂  {lec['course']} {lec['recorded_at'][:10]}: {n}개 묶음 색인")


if __name__ == "__main__":
    main()
