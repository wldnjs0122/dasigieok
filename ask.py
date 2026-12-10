"""멀티모달 2 (4단계): 자연어 질문 → 근거를 붙인 답변

흐름:
  1) search.py로 관련 녹음 구간과 판서 사진을 찾음 (지금까지 하던 검색)
  2) 찾은 것들에 번호를 붙여 [근거]로 정리. 그 시점에 찍은 판서 사진은 이미지 그대로 같이 넣음
  3) 이미지 이해 AI가 녹음 글 + 판서 사진을 같이 보고, 근거 번호를 달아서 답함
     예) "기말 레포트는 다음 주 금요일(12/18) 자정까지 이클래스에 올려야 해요 [1]"
  4) 근거 번호를 누르면 그 녹음 지점부터 다시 들을 수 있음 (웹 화면)

AI는 근거에 없는 내용은 말하지 않도록 지시함. 그래도 틀릴 수 있으니 근거를 꼭 같이 보여줌.

사용법:
    python ask.py 과제 마감 언제야
    python ask.py 트리 삭제할 때 어떻게 한다고 했지 --course 자료구조
"""
from __future__ import annotations

import argparse
import re
import threading
from datetime import date, datetime, timedelta

from db import connect
from search import fmt_time, search

TOP_K = 5        # 답변에 넣을 녹음 구간 수 (많을수록 느림)
MAX_IMAGES = 2   # 같이 보여줄 판서 사진 수 (8GB 맥북 메모리 기준)
DAYS = "월화수목금토일"
NOT_FOUND = "기록에서 찾지 못했어요."

_lock = threading.Lock()  # 웹 화면에서 질문이 동시에 들어와도 AI는 하나씩 (GPU 하나를 나눠 쓰니까)

PROMPT = """너는 대학생의 수업 기록 비서 '다시기억'이야. 아래 [근거]만 보고 [질문]에 한국어로 답해.

규칙:
- 근거에 있는 내용만 말해. 문장마다 끝에 근거 번호를 [1]처럼 붙여.
- 근거에 답이 없으면 "{not_found}"라고만 말해. 절대 지어내지 마.
- 근거 속 (=12/18 금) 같은 괄호는 실제 날짜를 미리 계산해 둔 거야. 날짜를 말할 때 그 날짜를 같이 써.
- 첨부 사진이 있으면 사진 내용(그림, 표, 수식)도 근거로 써.
- 2~4문장으로 짧게. 인사말이나 머리말 없이 바로 답.

오늘: {today}

[근거]
{evidence}

[질문]
{question}"""


_REL_WEEK = re.compile(r"(이번|다음|다다음)\s*주\s*([월화수목금토일])요일")
_REL_DAY = {"내일": 1, "모레": 2, "글피": 3}  # "오늘"은 강의 시작마다 나와서 뺌


def annotate_dates(text: str, recorded: date) -> str:
    """'다음 주 금요일' 같은 말 뒤에 실제 날짜를 붙여줌 → '다음 주 금요일(=12/18 금)'
    작은 AI 모델은 날짜 계산을 자주 틀려서, 계산은 코드가 하고 AI는 그대로 옮기기만 하게 함"""
    def fmt(d: date) -> str:
        return f"(={d.month}/{d.day} {DAYS[d.weekday()]})"

    monday = recorded - timedelta(days=recorded.weekday())

    def week(m: re.Match) -> str:
        k = {"이번": 0, "다음": 1, "다다음": 2}[m.group(1)]
        return m.group(0) + fmt(monday + timedelta(days=7 * k + DAYS.index(m.group(2))))

    text = _REL_WEEK.sub(week, text)
    return re.sub(r"(내일|모레|글피)(?!\s*\(=)", lambda m: m.group(0) + fmt(recorded + timedelta(days=_REL_DAY[m.group(1)])), text)


def _day(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d:%Y-%m-%d}({DAYS[d.weekday()]})"


def gather(question: str, course: str | None = None, conn=None) -> list[dict]:
    """검색 결과를 번호 붙인 근거 목록으로. 판서 사진은 이미지로 같이 넘길 것을 고름"""
    conn = conn or connect()
    found = search(question, course, k=TOP_K, conn=conn)
    rec = {r["id"]: r for r in conn.execute("SELECT id, recorded_at FROM lectures")}
    ev: list[dict] = []
    image_ids: set[int] = set()

    for r in found["results"]:
        ev.append({
            "kind": "녹음", "lecture_id": r["lecture_id"], "course": r["course"],
            "when": _day(rec[r["lecture_id"]]["recorded_at"]), "start": r["start"], "time": r["time"],
            "recorded": rec[r["lecture_id"]]["recorded_at"][:10],
            "text": r["text"],
        })
        # 그 구간 근처에서 찍은 판서 사진: 말과 판서가 같이 있어야 이해되는 경우가 많음
        for ph in r["photos"]:
            if len(image_ids) < MAX_IMAGES and ph["id"] not in image_ids:
                image_ids.add(ph["id"])
                ev.append(_photo_ev(conn, ph["id"]))

    # 사진 자체가 검색에 걸린 경우 (그림 설명이나 글자가 질문과 비슷)
    best = found["results"][0]["score"] if found["results"] else 0
    for ph in found["photos"]:
        if ph["id"] in image_ids or len(image_ids) >= MAX_IMAGES:
            continue
        if found["results"] and ph["score"] < best - 0.05:
            continue  # 녹음 결과보다 확실히 덜 관련된 사진은 빼기 (답이 흐려짐)
        image_ids.add(ph["id"])
        ev.append(_photo_ev(conn, ph["id"]))

    for i, e in enumerate(ev, 1):
        e["n"] = i
    return ev


def _photo_ev(conn, pid: int) -> dict:
    p = conn.execute("""
        SELECT p.id, p.path, p.offset, p.taken_at, p.caption, p.ocr_text, p.lecture_id, l.course
        FROM photos p LEFT JOIN lectures l ON l.id = p.lecture_id WHERE p.id = ?""", (pid,)).fetchone()
    return {
        "kind": "판서", "photo_id": p["id"], "path": p["path"], "lecture_id": p["lecture_id"],
        "course": p["course"] or "미연결", "when": _day(p["taken_at"]),
        "start": p["offset"], "time": fmt_time(p["offset"]) if p["offset"] is not None else None,
        "caption": p["caption"] or "", "ocr_text": p["ocr_text"] or "",
    }


def format_evidence(ev: list[dict]) -> tuple[str, list[str]]:
    """프롬프트에 넣을 근거 글 + 같이 넘길 사진 경로들"""
    lines, images = [], []
    for e in ev:
        if e["kind"] == "녹음":
            text = annotate_dates(e["text"], date.fromisoformat(e["recorded"]))
            lines.append(f"[{e['n']}] 녹음 · {e['course']} · {e['when']} 수업 · {e['time']} 지점\n\"{text}\"")
        else:
            images.append(e["path"])
            at = f" · {e['time']} 지점" if e["time"] else ""
            body = f"[{e['n']}] 판서 사진 · {e['course']} · {e['when']}{at} (첨부 사진 {len(images)}번)"
            if e["caption"]:
                body += f"\n설명: {e['caption']}"
            if e["ocr_text"]:
                body += f"\n사진 속 글자: {e['ocr_text'][:300]}"
            lines.append(body)
    return "\n\n".join(lines), images


def answer(question: str, course: str | None = None, conn=None) -> dict:
    from vlm import VLMUnavailable, generate, status

    ev = gather(question, course, conn)
    base = {"question": question, "sources": ev}
    if not ev:
        return {**base, "answer": "아직 관련된 수업 기록이 없어요.", "cited": []}
    ok, why = status()
    if not ok:
        return {**base, "answer": None, "error": why, "cited": []}

    evidence, images = format_evidence(ev)
    today = date.today()
    prompt = PROMPT.format(
        not_found=NOT_FOUND, today=f"{today:%Y-%m-%d}({DAYS[today.weekday()]})",
        evidence=evidence, question=question,
    )
    try:
        with _lock:
            text = generate(prompt, images=images, max_tokens=350)
    except VLMUnavailable as e:
        return {**base, "answer": None, "error": str(e), "cited": []}

    valid = {e["n"] for e in ev}
    cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text)} & valid)
    return {**base, "answer": text, "cited": cited}


def main():
    p = argparse.ArgumentParser(description="수업 기록에 물어보고 근거와 함께 답 받기")
    p.add_argument("question", nargs="+")
    p.add_argument("--course", help="과목 한정 (예: 자료구조)")
    args = p.parse_args()
    q = " ".join(args.question)

    out = answer(q, args.course)
    if out.get("error"):
        print(f"🤖 AI 답변은 아직 못 써요: {out['error']}")
        print("   대신 찾은 근거만 보여줄게요.")
    else:
        print(f"\n🤖 {out['answer']}")

    if out["sources"]:
        print("\n📎 근거")
    for e in out["sources"]:
        mark = "★" if e["n"] in out["cited"] else " "
        at = f" {e['time']} 지점" if e.get("time") else ""
        if e["kind"] == "녹음":
            print(f" {mark}[{e['n']}] 🎧 {e['course']} {e['when']}{at}: {e['text'][:80]}…")
        else:
            desc = e["caption"] or e["ocr_text"]
            print(f" {mark}[{e['n']}] 🖼  {e['course']} {e['when']}{at}: {desc[:80]}  ({e['path']})")


if __name__ == "__main__":
    main()
