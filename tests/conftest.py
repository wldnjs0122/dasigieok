"""테스트 공통 준비: 진짜 모델 없이(가짜 임베딩) 임시 DB로 돌림 → 맥이 아니어도, 인터넷 없어도 몇 초면 끝"""
import os
import sys
from pathlib import Path

import pytest

os.environ["DASI_FAKE_EMBED"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402


@pytest.fixture
def conn(tmp_path, monkeypatch):
    """data/memory.db 대신 임시 DB (진짜 기록은 절대 건드리지 않음)"""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "memory.db")
    c = db.connect()
    yield c
    c.close()


LECTURES = [
    ("자료구조", "2026-12-07T09:02:00", [
        (0, 8, "안녕하세요 오늘은 이진 탐색 트리를 배우겠습니다"),
        (8, 20, "이진 탐색 트리는 왼쪽 자식이 부모보다 작고 오른쪽은 큽니다"),
        (20, 35, "삽입은 루트에서부터 비교하면서 내려갑니다"),
        (35, 50, "삭제는 세 가지 경우가 있습니다 자식이 없는 경우"),
        (50, 70, "자식이 둘이면 오른쪽 서브트리에서 가장 작은 값으로 바꿉니다"),
        (70, 90, "그리고 기말 레포트는 다음 주 금요일 자정까지 이클래스에 제출하세요"),
        (90, 110, "시험 범위는 트리부터 그래프까지입니다"),
        (110, 130, "질문 있으면 메일 주세요"),
    ]),
    ("AI창업실무", "2026-12-09T10:03:00", [
        (0, 15, "오늘은 사업계획서 발표를 합니다"),
        (15, 40, "발표 시간은 팀당 십분입니다"),
        (40, 70, "평가는 시장성 실현 가능성 팀 구성을 봅니다"),
    ]),
]


@pytest.fixture
def seeded(conn):
    """받아쓰기가 끝난 강의 2개가 들어 있는 DB"""
    from index import index_lecture
    for course, when, segs in LECTURES:
        lid = conn.execute(
            "INSERT INTO lectures (course, recorded_at, audio_path, duration) VALUES (?, ?, ?, ?)",
            (course, when, f"/rec/{when}.m4a", segs[-1][1]),
        ).lastrowid
        conn.executemany("INSERT INTO segments (lecture_id, start, end, text) VALUES (?, ?, ?, ?)",
                         [(lid, *s) for s in segs])
        conn.commit()
        index_lecture(conn, lid)
    return conn
