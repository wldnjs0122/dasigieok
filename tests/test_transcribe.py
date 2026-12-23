"""긴 녹음을 나눠 받아써도 시각이 맞고 문장이 빠지거나 겹치지 않는지 (가짜 Whisper 사용)"""
import sys
import types
from pathlib import Path

import numpy as np
import pytest

import transcribe as tr


@pytest.fixture
def fake(monkeypatch):
    """소리 대신 '몇 초 지점인지'를 넣어 두고, 가짜 Whisper가 7초짜리 문장을 돌려줌"""
    calls = []

    def setup(total):
        monkeypatch.setattr(tr, "ensure_ffmpeg", lambda: "ffmpeg")
        monkeypatch.setattr(tr, "SAMPLE_RATE", 1)
        monkeypatch.setattr(tr, "load_piece",
                            lambda path, start, length: np.arange(start, min(total, start + length), dtype=np.float32))

        def whisper(audio, **kw):
            calls.append(len(audio))
            t0, t1 = int(audio[0]), int(audio[-1]) + 1
            segs = []
            for n in range(t0 // 7, (t1 - 1) // 7 + 1):  # 문장 n = 7n초 ~ 7n+7초
                a, b = max(n * 7, t0), min(n * 7 + 7, t1)
                whole = a == n * 7 and b == min(n * 7 + 7, total)
                segs.append({"start": a - t0, "end": b - t0, "text": f"s{n}" if whole else f"잘림{n}"})
            return {"segments": segs}

        monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=whisper))
        return calls
    return setup


@pytest.mark.parametrize("total", [13, 1800, 1801, 3 * 3600, 3 * 3600 + 5])
def test_every_sentence_once_with_right_time(fake, total):
    calls = fake(total)
    segs = tr.run_whisper(Path("x.m4a"), "자료구조", "m", total)
    assert [s["text"] for s in segs] == [f"s{n}" for n in range((total - 1) // 7 + 1)]
    assert all(s["start"] == i * 7 for i, s in enumerate(segs))
    assert max(calls) <= tr.PIECE  # 한 번에 30분보다 많이 올리지 않음


def test_long_silence_does_not_loop(fake, monkeypatch):
    calls = fake(3 * 3600)

    def silent(audio, **kw):
        calls.append(len(audio))
        return {"segments": []}
    monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=silent))
    assert tr.run_whisper(Path("x.m4a"), "기타", "m", 3 * 3600) == []
    assert len(calls) == 6
