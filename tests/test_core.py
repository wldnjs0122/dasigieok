"""받아쓰기 이후의 핵심 로직: 묶기, 검색, 시간표, 날짜 계산, 사진 연결"""
from datetime import date
from pathlib import Path

import pytest

import timetable
from ask import annotate_dates
from index import make_chunks
from photos import find_lecture as photo_lecture
from search import fmt_time, keyword_bonus, search


def seg(a, b, t="말"):
    return {"start": a, "end": b, "text": t}


# ── index.make_chunks ──
def test_chunks_about_30s_and_overlap_one_sentence():
    segs = [seg(i * 10, i * 10 + 10, f"s{i}") for i in range(7)]  # 0~70초
    chunks = make_chunks(segs)
    assert all(c["end"] - c["start"] >= 30 for c in chunks[:-1])
    # 앞 묶음의 마지막 문장이 다음 묶음의 첫 문장 (경계에서 말이 안 잘리게)
    for a, b in zip(chunks, chunks[1:]):
        assert a["text"].split()[-1] == b["text"].split()[0]


def test_chunks_no_duplicate_tail():
    # 마지막에 겹치기용 문장 하나만 남으면 묶음을 더 만들지 않음
    assert len(make_chunks([seg(0, 15), seg(15, 30)])) == 1
    # 새 문장이 하나라도 더 있으면 묶음을 만듦 (그 말이 검색에서 빠지면 안 되니까)
    assert len(make_chunks([seg(0, 15), seg(15, 30), seg(30, 31)])) == 2


def test_chunks_short_lecture_and_empty():
    assert len(make_chunks([seg(0, 5, "짧음")])) == 1
    assert make_chunks([]) == []


# ── search ──
def test_fmt_time():
    assert fmt_time(65) == "01:05"
    assert fmt_time(3730) == "1:02:10"


def test_keyword_bonus_handles_particles_and_cap():
    assert keyword_bonus("과제는", "과제 제출") > 0       # 조사 뗀 '과제'로 맞춤
    assert keyword_bonus("가 나", "가나다") == 0          # 한 글자는 무시
    assert keyword_bonus("트리 삭제 삽입 루트 자식", "트리 삭제 삽입 루트 자식") == pytest.approx(0.24)


def test_search_finds_right_moment(seeded):
    out = search("레포트 마감 언제야", conn=seeded)
    top = out["results"][0]
    assert top["course"] == "자료구조" and top["start"] <= 75 <= top["end"]


def test_search_course_filter(seeded):
    out = search("발표", course="AI창업실무", conn=seeded)
    assert out["results"] and {r["course"] for r in out["results"]} == {"AI창업실무"}


def test_search_cutoff_and_keyword_options(seeded):
    shown = search("시험 범위", conn=seeded)["results"]
    raw = search("시험 범위", conn=seeded, cutoff=None, k=50)["results"]
    assert len(raw) >= len(shown)
    vec = search("시험 범위", conn=seeded, cutoff=None, keyword=False)["results"][0]
    assert vec["score"] < raw[0]["score"]  # 키워드 보너스를 끄면 점수가 낮아짐


def test_search_merges_overlapping_chunks(seeded):
    res = search("트리", conn=seeded, cutoff=None, k=50)["results"]
    for i, a in enumerate(res):
        for b in res[i + 1:]:
            assert not (a["lecture_id"] == b["lecture_id"] and a["start"] < b["end"] and b["start"] < a["end"])


def test_search_empty_db(conn):
    assert search("아무거나", conn=conn) == {"query": "아무거나", "results": [], "photos": []}


# ── timetable ──
def test_time_from_name():
    assert timetable.time_from_name(Path("20261209_1005.m4a")) == "2026-12-09T10:05:00"
    assert timetable.time_from_name(Path("IMG_20261209_100512.jpg")) == "2026-12-09T10:05:12"
    assert timetable.time_from_name(Path("녹음.m4a")) is None
    assert timetable.time_from_name(Path("20261399_1005.m4a")) is None  # 없는 날짜


def test_course_at_with_margin(monkeypatch):
    monkeypatch.setattr(timetable, "load", lambda: [
        {"과목": "자료구조", "요일": "월", "시작": "09:00", "끝": "10:50"}])
    assert timetable.course_at("2026-12-07T08:50:00") == "자료구조"  # 월요일, 10분 일찍
    assert timetable.course_at("2026-12-07T11:10:00") == "기타"      # 끝나고 20분 뒤
    assert timetable.course_at("2026-12-08T09:30:00") == "기타"      # 화요일


# ── ask.annotate_dates ──
WED = date(2026, 12, 9)


@pytest.mark.parametrize("text, expect", [
    ("다음 주 금요일까지", "다음 주 금요일(=12/18 금)까지"),
    ("이번주 금요일", "이번주 금요일(=12/11 금)"),
    ("다다음 주 월요일", "다다음 주 월요일(=12/21 월)"),
    ("내일 퀴즈", "내일(=12/10 목) 퀴즈"),
    ("모레", "모레(=12/11 금)"),
    ("오늘은 트리", "오늘은 트리"),
])
def test_annotate_dates(text, expect):
    assert annotate_dates(text, WED) == expect


def test_annotate_dates_crosses_year():
    assert annotate_dates("다음 주 화요일", date(2026, 12, 30)) == "다음 주 화요일(=1/5 화)"


def test_annotate_dates_not_twice():
    once = annotate_dates("내일", WED)
    assert annotate_dates(once, WED) == once


# ── photos.find_lecture ──
def test_photo_linked_by_time(seeded):
    lid, off = photo_lecture(seeded, "2026-12-07T09:03:15")
    assert lid == 1 and off == 75
    assert photo_lecture(seeded, "2026-12-07T08:55:00")[0] == 1    # 녹음 시작 7분 전 (여유 10분)
    assert photo_lecture(seeded, "2026-12-07T12:00:00") == (None, None)
