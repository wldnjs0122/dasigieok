"""eval.py: 정답 판정, 글자 오류율, 파일 형식"""
import json

import pytest

import eval as ev


def test_parse_time():
    assert ev.parse_time("41:20") == 2480
    assert ev.parse_time("1:02:10") == 3730
    assert ev.parse_time(90) == 90


def test_normalize_ignores_spacing_and_punctuation():
    assert ev.normalize("세 가지, 경우!") == ev.normalize("세가지 경우")


def test_edit_distance():
    assert ev.edit_distance("kitten", "sitting") == 3
    assert ev.edit_distance("", "abc") == 3
    assert ev.edit_distance("루트", "루트") == 0


def test_rank_of_with_tolerance():
    res = [{"lecture_id": 1, "start": 0, "end": 30}, {"lecture_id": 2, "start": 60, "end": 90}]
    assert ev.rank_of(res, [(2, 95)]) == 2        # 끝난 지 5초 → 여유 안
    assert ev.rank_of(res, [(2, 105)]) is None    # 15초 → 밖
    assert ev.rank_of(res, [(3, 10)]) is None     # 다른 강의
    assert ev.rank_of(res, [(2, 70), (1, 5)]) == 1  # 정답이 여러 곳이면 먼저 나온 것


def test_header_format():
    m = ev.HEADER.match("# 2026-12-07 자료구조 10:00-15:00")
    assert m.groups() == ("2026-12-07 자료구조", "10:00", "15:00")
    assert ev.HEADER.match("# 2026-12-07 0:00 - 1:00").group(1) == "2026-12-07"


def test_find_lecture(seeded):
    assert ev.find_lecture(seeded, "2026-12-07") == 1
    assert ev.find_lecture(seeded, "2026-12-09 AI창업실무") == 2
    with pytest.raises(SystemExit):
        ev.find_lecture(seeded, "2026-12-08")


@pytest.fixture
def eval_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "EVAL_DIR", tmp_path / "eval")
    monkeypatch.setattr(ev, "QUESTIONS", tmp_path / "eval" / "questions.json")
    monkeypatch.setattr(ev, "CER_DIR", tmp_path / "eval" / "cer")
    (tmp_path / "eval" / "cer").mkdir(parents=True)
    return tmp_path / "eval"


def test_search_eval_end_to_end(seeded, eval_dir):
    ev.QUESTIONS.write_text(json.dumps([
        {"q": "레포트 마감 언제야", "answers": [{"lecture": "2026-12-07 자료구조", "at": "1:15"}]},
        {"q": "발표 몇 분이야", "answers": [{"lecture": "2026-12-09", "at": "0:20"}]},
    ], ensure_ascii=False), encoding="utf-8")
    m = ev.eval_setting(seeded, ev.load_questions(seeded), cutoff=None, keyword=True)
    assert m["hit@1"] == 1.0 and m["MRR"] == 1.0
    assert any("hit@1" in line for line in ev.run_search_eval(seeded))


def test_cer_eval_end_to_end(seeded, eval_dir):
    (ev.CER_DIR / "a.txt").write_text(
        "# 2026-12-07 자료구조 0:00-0:20\n# 메모\n"
        "안녕하세요 오늘은 이진 탐색 트리를 배우겠습니다\n"
        "이진 탐색 트리는 왼쪽 자식이 부모보다 작고 오른쪽은 큽니다\n", encoding="utf-8")
    lines = ev.run_cer_eval(seeded)
    assert lines[-1].endswith("**0.0%** |")
    (ev.CER_DIR / "a.txt").write_text(
        "# 2026-12-07 0:00-0:20\n안녕하세요 오늘은 이진 탐색 트리를 배울게요\n"
        "이진 탐색 트리는 왼쪽 자식이 부모보다 작고 오른쪽은 큽니다\n", encoding="utf-8")
    assert "**0.0%**" not in ev.run_cer_eval(seeded)[-1]


def test_mistakes_skips_spacing_only():
    assert ev.mistakes("세 가지 경우", "세가지 경우") == []
    assert ev.mistakes("루트에서", "루투에서") == ["「루투에서」 → 「루트에서」"]
