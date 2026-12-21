"""다시기억 검색: 의미 검색 + 키워드 보너스 (하이브리드)

사용법:
    python search.py 과제 마감 언제야
    python search.py 시험 범위 --course 자료구조
"""
from __future__ import annotations  # 맥 기본 파이썬(3.9)에서도 돌아가게

import argparse

import numpy as np

from db import connect
from embed import embed_query, from_blob

PHOTO_NEAR = 90  # 결과 지점 앞뒤 몇 초 안에 찍은 사진을 같이 보여줄지
CUTOFF = 0.08    # 1등 점수보다 이만큼 이상 낮으면 결과에서 뺌 (실제로 써보고 조절)


def fmt_time(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def keyword_bonus(query: str, text: str) -> float:
    """검색어 단어가 그대로 들어있으면 점수 추가. 조사 때문에 끝 글자 하나 뗀 것도 확인 ("과제는" -> "과제")"""
    bonus = 0.0
    for w in query.split():
        if len(w) < 2:
            continue
        if w in text or (len(w) >= 3 and w[:-1] in text):
            bonus += 0.08
    return min(bonus, 0.24)


def search(query: str, course: str | None = None, k: int = 8, conn=None,
           cutoff: float | None = CUTOFF, keyword: bool = True) -> dict:
    """cutoff=None이면 1등과 점수 차이로 거르지 않음, keyword=False면 키워드 보너스 없이 의미 검색만
    (둘 다 eval.py에서 설정별로 비교할 때 씀. 평소엔 기본값 그대로)"""
    conn = conn or connect()
    q = embed_query(query)
    cond, params = ("WHERE l.course = ?", [course]) if course else ("", [])

    # ── 녹음 묶음 검색 ──
    rows = conn.execute(f"""
        SELECT c.id, c.lecture_id, c.start, c.end, c.text, c.embedding,
               l.course, l.recorded_at, l.audio_path
        FROM chunks c JOIN lectures l ON l.id = c.lecture_id {cond}
    """, params).fetchall()

    results = []
    if rows:
        mat = np.stack([from_blob(r["embedding"]) for r in rows])
        sims = mat @ q  # 벡터가 정규화돼 있어서 내적 = 코사인 유사도
        scored = sorted(
            ((float(s) + (keyword_bonus(query, r["text"]) if keyword else 0.0), r) for s, r in zip(sims, rows)),
            key=lambda x: -x[0],
        )
        best = scored[0][0]
        for score, r in scored:
            # 1등보다 확 떨어지는 건 관련 없는 결과로 보고 버림
            # (e5 모델은 상관없는 문장도 0.7대가 나와서 절대값보다 1등과의 차이로 거름)
            if cutoff is not None and score < best - cutoff:
                break
            # 겹치는 구간(같은 강의, 시간 겹침)은 하나만 보여주기
            if any(x["lecture_id"] == r["lecture_id"] and x["start"] < r["end"] and r["start"] < x["end"]
                   for x in results):
                continue
            photos = conn.execute(
                "SELECT id, path, offset, ocr_text, caption FROM photos WHERE lecture_id = ? AND offset BETWEEN ? AND ? ORDER BY offset",
                (r["lecture_id"], r["start"] - PHOTO_NEAR, r["end"] + PHOTO_NEAR),
            ).fetchall()
            results.append({
                "lecture_id": r["lecture_id"], "course": r["course"], "date": r["recorded_at"][:10],
                "start": r["start"], "end": r["end"], "time": fmt_time(r["start"]),
                "text": r["text"], "score": round(score, 3),
                "photos": [dict(p) for p in photos],
            })
            if len(results) >= k:
                break

    # ── 판서 사진 글자 검색 ──
    prow = conn.execute(f"""
        SELECT p.id, p.path, p.offset, p.ocr_text, p.caption, p.taken_at, p.embedding, l.course
        FROM photos p LEFT JOIN lectures l ON l.id = p.lecture_id
        WHERE p.embedding IS NOT NULL {"AND l.course = ?" if course else ""}
    """, params).fetchall()
    photo_hits = []
    if prow:
        sims = np.stack([from_blob(p["embedding"]) for p in prow]) @ q
        for s, p in sorted(zip(sims, prow), key=lambda x: -x[0])[:3]:
            score = float(s) + keyword_bonus(query, f"{p['caption'] or ''} {p['ocr_text'] or ''}")
            photo_hits.append({
                "id": p["id"], "path": p["path"], "course": p["course"], "taken_at": p["taken_at"],
                "time": fmt_time(p["offset"]) if p["offset"] is not None else None,
                "ocr_text": p["ocr_text"], "caption": p["caption"], "score": round(score, 3),
            })

    return {"query": query, "results": results, "photos": photo_hits}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("query", nargs="+")
    p.add_argument("--course")
    p.add_argument("-k", type=int, default=5)
    args = p.parse_args()
    out = search(" ".join(args.query), args.course, args.k)

    if not out["results"] and not out["photos"]:
        print("😶 아직 저장된 기록이 없어요.")
        return
    for r in out["results"]:
        print(f"\n📍 {r['course']} | {r['date']} | {r['time']} 지점  (점수 {r['score']})")
        print(f"   {r['text']}")
        for ph in r["photos"]:
            print(f"   🖼  근처 사진: {ph['path']}")
    for ph in out["photos"]:
        print(f"\n🖼  판서 사진 (점수 {ph['score']}): {ph['path']}")
        if ph["caption"]:
            print(f"   👁  {ph['caption'][:120]}")
        if ph["ocr_text"]:
            print(f"   🔤 {ph['ocr_text'][:100]}")


if __name__ == "__main__":
    main()
