"""멀티모달 1: 판서·슬라이드 사진을 AI가 보고 이해해서 검색되게 만들기

지금까지(3단계)는 사진 속 '글자'만 읽었음. 그래서 트리 그림, 그래프, 화살표, 표 같은 건 검색이 안 됐음.
이제 이미지 이해 AI(vlm.py)가 사진을 보고 "이진 탐색 트리 삭제 과정 그림, 루트 8..." 같은 설명을 써서
글자 인식 결과와 합쳐 검색 색인에 넣음. → "트리 삭제 그림 그렸던 거" 같은 질문으로 사진을 찾을 수 있음.

사용법:
    python vision.py          아직 설명 없는 사진 전부 처리
    python vision.py --redo   이미 설명한 사진도 다시 (모델을 바꿨을 때)
보통은 inbox.py가 녹음·사진 처리 끝나고 알아서 불러줌 (모델이 있을 때만).
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from db import connect
from embed import embed_passages, to_blob

PROMPT = """이 사진은 대학교 '{course}' 수업 시간에 찍은 판서 또는 발표 슬라이드 사진이야.
나중에 검색으로 다시 찾을 수 있도록 사진 내용을 한국어로 설명해줘.

- 무엇이 있는지 종류부터: 그림, 도표, 그래프, 표, 코드, 수식, 화살표, 목록 등
- 무엇에 관한 내용인지 주제와 핵심 용어, 중요한 숫자·제목
- 그림이면 구조와 흐름 (예: 어떤 노드가 어디로 연결되는지, 무엇이 어떻게 바뀌는지)
- 보이는 것만 쓰고 추측하지 말 것. 3~6문장, 머리말 없이 바로 설명.
{ocr_hint}"""


def describe_image(path: Path, course: str = "전공", ocr_text: str = "") -> str:
    from vlm import generate
    hint = f"\n(참고: 사진에서 읽힌 글자 일부 → {ocr_text[:400]})" if ocr_text.strip() else ""
    return generate(PROMPT.format(course=course, ocr_hint=hint), images=[path], max_tokens=300)


def photo_search_text(caption: str | None, ocr_text: str | None) -> str:
    """검색 색인에 넣을 글: AI 설명 + 사진 속 글자"""
    parts = []
    if caption:
        parts.append(f"판서 사진 설명: {caption}")
    if ocr_text:
        parts.append(f"사진 속 글자: {ocr_text}")
    return "\n".join(parts)


def _mark_failed(conn, pid: int) -> None:
    """실패한 사진은 빈 설명으로 표시: 15분마다 자동 실행될 때 같은 사진에 계속 매달리지 않게.
    다시 해보려면 python vision.py --redo"""
    conn.execute("UPDATE photos SET caption = '' WHERE id = ?", (pid,))
    conn.commit()


def describe_pending(conn=None, redo: bool = False, quiet: bool = False) -> int:
    from vlm import VLMUnavailable, status, unload

    ok, why = status()
    if not ok:
        if not quiet:
            print(f"⏭  사진 이해는 건너뜀: {why}")
        return 0

    conn = conn or connect()
    sql = """SELECT p.id, p.path, p.ocr_text, COALESCE(l.course, '전공') AS course
             FROM photos p LEFT JOIN lectures l ON l.id = p.lecture_id"""
    if not redo:
        sql += " WHERE p.caption IS NULL"
    todo = conn.execute(sql + " ORDER BY p.taken_at").fetchall()
    if not todo:
        if not quiet:
            print("📭 새로 설명할 사진이 없어요.")
        return 0

    print(f"👁  판서 사진 {len(todo)}장 이해하는 중 (한 장에 수십 초 걸릴 수 있음)")
    done = 0
    try:
        for r in todo:
            if not Path(r["path"]).exists():
                print(f"   ⚠️  사진 파일이 없어서 건너뜀: {r['path']}")
                _mark_failed(conn, r["id"])
                continue
            t0 = time.time()
            try:
                cap = describe_image(Path(r["path"]), r["course"], r["ocr_text"] or "")
            except VLMUnavailable as e:
                print(f"   ⏭  {e}")
                break
            except Exception as e:
                print(f"   ❌ {Path(r['path']).name} 설명 실패: {e}")
                _mark_failed(conn, r["id"])
                continue
            text = photo_search_text(cap, r["ocr_text"])
            emb = to_blob(embed_passages([text])[0]) if text.strip() else None
            conn.execute("UPDATE photos SET caption = ?, embedding = ? WHERE id = ?", (cap, emb, r["id"]))
            conn.commit()
            done += 1
            print(f"   🖼  #{r['id']} ({time.time() - t0:.0f}초) {cap[:70]}{'…' if len(cap) > 70 else ''}")
    finally:
        unload()
    return done


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--redo", action="store_true", help="이미 설명한 사진도 다시")
    p.add_argument("--quiet", action="store_true", help="할 일 없으면 조용히 (자동 실행용)")
    args = p.parse_args()
    n = describe_pending(redo=args.redo, quiet=args.quiet)
    if n:
        print(f"✅ 사진 {n}장 이해 완료 → 이제 그림 내용으로도 검색돼요")


if __name__ == "__main__":
    main()
