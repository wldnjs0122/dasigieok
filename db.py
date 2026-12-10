"""다시기억 - 로컬 저장소 (SQLite 파일 하나에 전부 저장, 비용 0)"""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).parent
DB_PATH = ROOT / "data" / "memory.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS lectures (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    course      TEXT NOT NULL,          -- 과목명 (예: 자료구조)
    recorded_at TEXT NOT NULL,          -- 녹음 시작 시각 (ISO 형식, 한국 시간)
    audio_path  TEXT NOT NULL UNIQUE,   -- 원본 녹음 파일 경로
    duration    REAL                    -- 길이(초)
);

-- Whisper가 뽑은 문장 단위 기록 (몇 초에 무슨 말을 했는지)
CREATE TABLE IF NOT EXISTS segments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lecture_id  INTEGER NOT NULL REFERENCES lectures(id),
    start       REAL NOT NULL,          -- 녹음 시작 후 몇 초부터
    end         REAL NOT NULL,
    text        TEXT NOT NULL
);

-- 의미 검색용 묶음: 문장 하나는 너무 짧아서 뜻이 잘 안 잡히므로
-- 약 30초씩 묶어서 임베딩(문장의 뜻을 숫자 벡터로 바꾼 것)을 저장
CREATE TABLE IF NOT EXISTS chunks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lecture_id  INTEGER NOT NULL REFERENCES lectures(id),
    start       REAL NOT NULL,
    end         REAL NOT NULL,
    text        TEXT NOT NULL,
    embedding   BLOB                    -- float32 벡터를 바이트로 저장
);

-- 판서·슬라이드 사진. 촬영 시각으로 어느 강의 몇 분인지 연결
CREATE TABLE IF NOT EXISTS photos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    path        TEXT NOT NULL UNIQUE,
    taken_at    TEXT NOT NULL,
    lecture_id  INTEGER REFERENCES lectures(id),  -- 연결된 강의 (없으면 NULL)
    offset      REAL,                   -- 녹음 시작 후 몇 초에 찍었는지
    ocr_text    TEXT,                   -- 사진 속 글자
    embedding   BLOB
);

-- 한국어는 조사가 붙어서("과제를", "과제는") 띄어쓰기 기준 검색이 잘 안 됨.
-- trigram 방식은 글자 3개 단위로 쪼개서 부분 문자열 검색이 가능함.
CREATE VIRTUAL TABLE IF NOT EXISTS segments_fts USING fts5(
    text, content='segments', content_rowid='id', tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS segments_ai AFTER INSERT ON segments BEGIN
    INSERT INTO segments_fts(rowid, text) VALUES (new.id, new.text);
END;
"""


def _migrate(conn: sqlite3.Connection) -> None:
    """예전 버전으로 만든 DB에 새 칸 추가 (기존 기록은 그대로 둠)"""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(photos)")}
    if "caption" not in cols:
        # 이미지 이해 AI가 쓴 사진 설명 (예: "이진 탐색 트리 삭제 과정 그림, 루트 8...")
        conn.execute("ALTER TABLE photos ADD COLUMN caption TEXT")
        conn.commit()


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn
