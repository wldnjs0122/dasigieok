"""다시기억 성능 평가: 검색이 정답 지점을 찾는지(hit@k, MRR) + 받아쓰기가 얼마나 정확한지(CER)

내 실제 강의 기록으로 숫자를 뽑아서, 설정(CUTOFF, 키워드 보너스 등)을 바꿨을 때 좋아졌는지 확인하는 용도.
평가 파일은 수업 내용이 들어가서 data/eval/ 에 둠 (data/는 깃에 안 올라감).

순서:
    python eval.py init                                  1) 질문 파일 틀 만들기 + 강의 목록 보기
    python eval.py transcript 2026-12-09 자료구조           2) 받아쓴 내용을 시간과 같이 보면서 질문·정답 지점 적기
    python eval.py ref 2026-12-09 자료구조 --from 10:00 --to 15:00
                                                         3) (선택) 받아쓰기 정답 파일 만들기 → 틀린 글자만 고치기
    python eval.py                                       4) 평가 실행 → 결과 표 (data/eval/report_날짜.md 에도 저장)

질문 파일 (data/eval/questions.json):
    [
      {"q": "과제 마감 언제야",
       "answers": [{"lecture": "2026-12-09 자료구조", "at": "41:20"}]}
    ]
  - lecture: "날짜 과목" (그날 강의가 하나면 날짜만 써도 됨)
  - at: 교수님이 그 말을 한 시각 (녹음 시작 후 분:초 또는 시:분:초). 여러 번 말했으면 answers에 여러 개
  - 검색 결과 구간(약 30초) 안에 at이 들어오면 정답으로 침 (앞뒤 TOL초 여유)

용어:
  - hit@k: 정답이 검색 결과 상위 k개 안에 있는 질문 비율 (높을수록 좋음)
  - MRR: 정답이 몇 등에 나왔는지의 역수 평균 (1등이면 1, 2등이면 0.5 … 높을수록 좋음)
  - CER: 받아쓰기 글자 오류율 = 틀린 글자 수 / 정답 글자 수 (낮을수록 좋음, 띄어쓰기·문장부호는 무시)
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from db import ROOT, connect
from search import CUTOFF, fmt_time, search

EVAL_DIR = ROOT / "data" / "eval"
QUESTIONS = EVAL_DIR / "questions.json"
CER_DIR = EVAL_DIR / "cer"
TOL = 10        # 초. 정답 시각이 결과 구간에서 이만큼 벗어나도 정답으로 인정
RANK_DEPTH = 10  # 몇 등까지 볼지
KS = (1, 3, 5)

EXAMPLE = [
    {"q": "과제 마감 언제야",
     "answers": [{"lecture": "2026-12-09 자료구조", "at": "41:20"}],
     "_메모": "예시예요. 실제 강의 날짜·과목·시각으로 바꾸고, 이런 질문을 10~20개 만들기"},
]


# ───────────────────────── 공통 ─────────────────────────

def parse_time(s: str | float | int) -> float:
    """'41:20' → 2480초, '1:02:10' → 3730초, 숫자는 그대로"""
    if isinstance(s, (int, float)):
        return float(s)
    parts = [float(x) for x in str(s).strip().split(":")]
    sec = 0.0
    for x in parts:
        sec = sec * 60 + x
    return sec


def find_lecture(conn, spec: str) -> int:
    """'2026-12-09 자료구조' 또는 '2026-12-09' → 강의 id. 없거나 여러 개면 알기 쉽게 에러"""
    parts = spec.split(maxsplit=1)
    day, course = parts[0], (parts[1].strip() if len(parts) > 1 else None)
    rows = conn.execute(
        "SELECT id, course, recorded_at FROM lectures WHERE substr(recorded_at, 1, 10) = ?"
        + (" AND course = ?" if course else "") + " ORDER BY recorded_at",
        (day, course) if course else (day,),
    ).fetchall()
    if len(rows) == 1:
        return rows[0]["id"]
    if not rows:
        raise SystemExit(f"❌ 강의를 못 찾았어요: '{spec}'  → python eval.py init 으로 강의 목록 확인")
    names = ", ".join(f"'{r['recorded_at'][:10]} {r['course']}'" for r in rows)
    raise SystemExit(f"❌ '{spec}'에 강의가 여러 개예요: {names} 중 하나로 적어 주세요")


def list_lectures(conn) -> None:
    rows = conn.execute("""
        SELECT l.course, l.recorded_at, l.duration, COUNT(s.id) AS n
        FROM lectures l LEFT JOIN segments s ON s.lecture_id = l.id
        GROUP BY l.id ORDER BY l.recorded_at
    """).fetchall()
    if not rows:
        print("😶 아직 받아쓴 강의가 없어요. 먼저 python inbox.py")
        return
    print("📚 강의 목록 (questions.json의 lecture 칸에 이대로 쓰기)")
    for r in rows:
        print(f"   {r['recorded_at'][:10]} {r['course']:<14} {fmt_time(r['duration'] or 0):>8}  문장 {r['n']}개")


# ───────────────────────── 검색 평가 ─────────────────────────

def load_questions(conn) -> list[dict]:
    items = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    out = []
    for i, it in enumerate(items, 1):
        if not it.get("q") or not it.get("answers"):
            raise SystemExit(f"❌ questions.json {i}번째 항목에 q 또는 answers가 없어요")
        answers = [(find_lecture(conn, a["lecture"]), parse_time(a["at"])) for a in it["answers"]]
        out.append({"q": it["q"], "course": it.get("course"), "answers": answers})
    return out


def rank_of(results: list[dict], answers: list[tuple[int, float]]) -> int | None:
    """정답이 처음 나온 순위 (1부터). 없으면 None"""
    for i, r in enumerate(results, 1):
        for lid, at in answers:
            if r["lecture_id"] == lid and r["start"] - TOL <= at <= r["end"] + TOL:
                return i
    return None


def eval_setting(conn, qs: list[dict], **kw) -> dict:
    ranks, shown, secs = [], [], []
    for q in qs:
        t = time.perf_counter()
        res = search(q["q"], q["course"], k=RANK_DEPTH, conn=conn, **kw)["results"]
        secs.append(time.perf_counter() - t)
        ranks.append(rank_of(res, q["answers"]))
        shown.append(len(res))
    n = len(qs)
    m = {f"hit@{k}": sum(1 for r in ranks if r and r <= k) / n for k in KS}
    m["MRR"] = sum(1 / r for r in ranks if r) / n
    m["shown"] = sum(shown) / n
    m["sec"] = sum(secs[1:] or secs) / len(secs[1:] or secs)  # 첫 번째는 모델 불러오는 시간이라 뺌
    m["ranks"] = ranks
    return m


def run_search_eval(conn) -> list[str]:
    qs = load_questions(conn)
    if any(it.get("_메모") for it in json.loads(QUESTIONS.read_text(encoding="utf-8"))):
        print("⚠️  questions.json에 예시 항목(_메모)이 남아 있어요. 실제 질문으로 바꾸면 지워 주세요.\n")
    print(f"🔎 검색 평가: 질문 {len(qs)}개\n")

    settings = [
        ("하이브리드 (지금 설정)", dict(cutoff=None, keyword=True)),
        ("의미 검색만 (키워드 보너스 끔)", dict(cutoff=None, keyword=False)),
    ]
    rows = [(name, eval_setting(conn, qs, **kw)) for name, kw in settings]
    shown = eval_setting(conn, qs, cutoff=CUTOFF, keyword=True)

    # 질문별 결과 (지금 설정 기준): 틀린 질문을 보고 원인 찾기
    main = rows[0][1]
    for q, r in zip(qs, main["ranks"]):
        mark = "✅" if r == 1 else (f"🟡 {r}등" if r else "❌ 못 찾음")
        print(f"   {mark:<10} {q['q']}")
        if r != 1:
            top = search(q["q"], q["course"], k=1, conn=conn, cutoff=None)["results"]
            if top:
                t = top[0]
                print(f"              1등은: {t['date']} {t['course']} {t['time']} 「{t['text'][:50]}…」")
    print()

    head = "| 설정 | " + " | ".join(f"hit@{k}" for k in KS) + " | MRR | 검색 1번 |"
    lines = [head, "|" + "---|" * (len(KS) + 3)]
    for name, m in rows:
        cells = " | ".join(f"{m[f'hit@{k}']:.0%}" for k in KS)
        lines.append(f"| {name} | {cells} | {m['MRR']:.2f} | {m['sec'] * 1000:.0f}ms |")
    lines.append("")
    lines.append(f"화면에 실제로 보이는 결과 (CUTOFF={CUTOFF}로 거른 뒤): 질문당 평균 {shown['shown']:.1f}개, "
                 f"그 안에 정답이 있는 비율 {sum(1 for r in shown['ranks'] if r) / len(qs):.0%}")
    lines.append(f"(질문 {len(qs)}개, 정답 판정 여유 ±{TOL}초, 순위는 겹치는 구간을 하나로 친 뒤 기준)")
    print("\n".join(lines))
    return ["## 검색", ""] + lines


# ───────────────────────── 받아쓰기 평가 ─────────────────────────

HEADER = re.compile(r"^#\s*(\d{4}-\d{2}-\d{2}(?:\s+\S.*?)?)\s+(\d[\d:.]*)\s*-\s*(\d[\d:.]*)\s*$")


def segments_between(conn, lid: int, a: float, b: float) -> list:
    """구간 [a, b) 안에서 시작하는 문장들. ref 파일 만들 때와 평가할 때 같은 기준을 써야 맞음"""
    return conn.execute(
        "SELECT start, text FROM segments WHERE lecture_id = ? AND start >= ? AND start < ? ORDER BY start",
        (lid, a, b),
    ).fetchall()


def normalize(text: str) -> str:
    """띄어쓰기·문장부호 빼고 비교 (한국어는 띄어쓰기가 사람마다 달라서 글자 단위로 봄)"""
    return re.sub(r"[^0-9A-Za-z가-힣]", "", text).lower()


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def mistakes(ref: str, hyp: str, n: int = 8) -> list[str]:
    """어떤 말을 잘못 알아들었는지 (어절 단위로 비교해서 읽기 쉽게)"""
    r, h = ref.split(), hyp.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, h, r, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        wrong, right = " ".join(h[i1:i2]) or "(빠짐)", " ".join(r[j1:j2]) or "(없어야 함)"
        if normalize(wrong) != normalize(right):  # 띄어쓰기만 다른 건 빼기
            out.append(f"「{wrong}」 → 「{right}」")
    return out[:n]


def run_cer_eval(conn) -> list[str]:
    files = sorted(CER_DIR.glob("*.txt"))
    print(f"\n📝 받아쓰기 평가: 정답 파일 {len(files)}개\n")
    lines = ["| 구간 | 길이 | 정답 글자 | CER |", "|---|---|---|---|"]
    tot_err = tot_len = tot_sec = 0
    for f in files:
        raw = f.read_text(encoding="utf-8").splitlines()
        m = HEADER.match(raw[0]) if raw else None
        if not m:
            print(f"   ⚠️  {f.name}: 첫 줄이 '# 2026-12-09 자료구조 10:00-15:00' 형식이 아니라 건너뜀")
            continue
        lid, a, b = find_lecture(conn, m.group(1)), parse_time(m.group(2)), parse_time(m.group(3))
        ref = " ".join(l for l in raw[1:] if not l.startswith("#"))
        hyp = " ".join(s["text"] for s in segments_between(conn, lid, a, b))
        nr, nh = normalize(ref), normalize(hyp)
        if not nr:
            print(f"   ⚠️  {f.name}: 정답 글이 비어 있어서 건너뜀")
            continue
        err = edit_distance(nh, nr)
        tot_err, tot_len, tot_sec = tot_err + err, tot_len + len(nr), tot_sec + (b - a)
        label = f"{m.group(1)} {m.group(2)}-{m.group(3)}"
        print(f"   {label}: CER {err / len(nr):.1%} ({err}/{len(nr)}글자)")
        for x in mistakes(ref, hyp):
            print(f"      {x}")
        lines.append(f"| {label} | {fmt_time(b - a)} | {len(nr)} | {err / len(nr):.1%} |")
    if not tot_len:
        return []
    lines.append(f"| **전체** | {fmt_time(tot_sec)} | {tot_len} | **{tot_err / tot_len:.1%}** |")
    print()
    print("\n".join(lines))
    return ["## 받아쓰기", ""] + lines


# ───────────────────────── 명령어 ─────────────────────────

def cmd_init(conn, args) -> None:
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    CER_DIR.mkdir(exist_ok=True)
    if QUESTIONS.exists():
        print(f"📄 이미 있어요: {QUESTIONS.relative_to(ROOT)}")
    else:
        QUESTIONS.write_text(json.dumps(EXAMPLE, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"📄 만들었어요: {QUESTIONS.relative_to(ROOT)}  (예시 1개 들어 있음)")
    print()
    list_lectures(conn)
    print("\n다음: python eval.py transcript 날짜 과목  → 받아쓴 내용 보면서 질문과 정답 시각 적기")


def cmd_transcript(conn, args) -> None:
    lid = find_lecture(conn, " ".join(args.lecture))
    a = parse_time(args.frm) if args.frm else 0
    b = parse_time(args.to) if args.to else float("inf")
    for s in segments_between(conn, lid, a, b):
        print(f"{fmt_time(s['start']):>8}  {s['text']}")


def cmd_ref(conn, args) -> None:
    spec = " ".join(args.lecture)
    lid = find_lecture(conn, spec)
    a, b = parse_time(args.frm), parse_time(args.to)
    segs = segments_between(conn, lid, a, b)
    if not segs:
        raise SystemExit("❌ 그 구간에 받아쓴 문장이 없어요. 시각을 확인해 주세요")
    CER_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{spec.replace(' ', '_')}_{args.frm.replace(':', 'm')}-{args.to.replace(':', 'm')}.txt"
    out = CER_DIR / name
    if out.exists() and not args.force:
        raise SystemExit(f"❌ 이미 있어요: {out.relative_to(ROOT)}  (고친 내용을 덮어쓰려면 --force)")
    body = "\n".join(s["text"] for s in segs)
    out.write_text(
        f"# {spec} {args.frm}-{args.to}\n"
        "# ↓ Whisper가 받아쓴 글이에요. 녹음을 들으면서 틀린 곳만 고쳐 주세요 (# 줄은 무시됨, 첫 줄은 지우지 않기)\n"
        f"{body}\n",
        encoding="utf-8",
    )
    print(f"📝 만들었어요: {out.relative_to(ROOT)}  ({len(segs)}문장)")
    print(f"   녹음 {args.frm}부터 들으면서 고친 다음 python eval.py")


def cmd_run(conn, args) -> None:
    if not QUESTIONS.exists() and not list(CER_DIR.glob("*.txt")):
        print("평가 파일이 아직 없어요. 먼저: python eval.py init")
        return
    report = []
    if QUESTIONS.exists() and not args.cer_only:
        report += run_search_eval(conn)
    if not args.search_only:
        part = run_cer_eval(conn)
        report += ([""] + part) if part and report else part
    if report:
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        out = EVAL_DIR / f"report_{stamp}.md"
        out.write_text(f"# 다시기억 평가 ({stamp})\n\n" + "\n".join(report) + "\n", encoding="utf-8")
        print(f"\n💾 저장: {out.relative_to(ROOT)}")


def main():
    p = argparse.ArgumentParser(description="다시기억 검색·받아쓰기 평가")
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="평가 실행 (기본)")
    r.add_argument("--search-only", action="store_true")
    r.add_argument("--cer-only", action="store_true")
    sub.add_parser("init", help="질문 파일 틀 만들기 + 강의 목록")
    t = sub.add_parser("transcript", help="받아쓴 내용을 시간과 같이 보기")
    t.add_argument("lecture", nargs="+", help="날짜 [과목]  예) 2026-12-09 자료구조")
    t.add_argument("--from", dest="frm")
    t.add_argument("--to")
    f = sub.add_parser("ref", help="받아쓰기 정답 파일 만들기 (Whisper 글을 채워 둠 → 틀린 곳만 고치기)")
    f.add_argument("lecture", nargs="+", help="날짜 [과목]")
    f.add_argument("--from", dest="frm", required=True, help="예) 10:00")
    f.add_argument("--to", required=True, help="예) 15:00  (5분 정도 추천)")
    f.add_argument("--force", action="store_true")

    argv = sys.argv[1:]
    if not argv or argv[0].startswith("-") and argv[0] not in ("-h", "--help"):
        argv = ["run"] + argv  # "python eval.py --search-only"도 되게
    args = p.parse_args(argv)
    conn = connect()
    {"run": cmd_run, "init": cmd_init, "transcript": cmd_transcript, "ref": cmd_ref}[args.cmd](conn, args)


if __name__ == "__main__":
    main()
