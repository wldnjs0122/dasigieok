"""문장 -> 임베딩 벡터 변환 (의미 검색의 핵심)

임베딩: 문장의 '뜻'을 숫자 384개짜리 벡터로 바꾼 것.
뜻이 비슷한 문장끼리는 벡터 방향도 비슷해서, 단어가 달라도 찾을 수 있음.
  예) "과제 마감 언제야?"  ≈  "레포트는 다음 주 금요일까지 내세요"

모델: intfloat/multilingual-e5-small
  - 한국어 포함 다국어 지원, 약 470MB, 8GB 맥북에서도 가볍게 돌아감
  - 처음 실행할 때 한 번만 자동 다운로드
"""
from __future__ import annotations

import hashlib
import os

import numpy as np

MODEL_NAME = "intfloat/multilingual-e5-small"
DIM = 384
_model = None


def _fake_embed(texts: list[str]) -> np.ndarray:
    """테스트용 가짜 임베딩 (DASI_FAKE_EMBED=1일 때). 글자 조각 기반이라 대충 비슷한 문장끼리 가까움"""
    out = np.zeros((len(texts), DIM), dtype=np.float32)
    for i, t in enumerate(texts):
        t = t.replace("query: ", "").replace("passage: ", "").replace(" ", "")
        for j in range(len(t) - 1):
            h = int(hashlib.md5(t[j:j + 2].encode()).hexdigest(), 16)
            out[i, h % DIM] += 1
    norms = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.maximum(norms, 1e-9)


def _encode(texts: list[str]) -> np.ndarray:
    global _model
    if os.environ.get("DASI_FAKE_EMBED"):
        return _fake_embed(texts)
    if _model is None:
        # 토크나이저가 백그라운드 프로세스를 만들다 꼬이는 것 방지
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        from sentence_transformers import SentenceTransformer
        print("🧠 임베딩 모델 불러오는 중... (처음엔 다운로드 때문에 오래 걸림)")
        # CPU 고정: 받아쓰기(MLX)가 맥 GPU를 쓰는 같은 프로그램 안에서 PyTorch까지 GPU(MPS)를 잡으면
        # 둘이 충돌해서 앱이 강제 종료됨(NSException). 이 모델은 작아서 CPU로도 충분히 빠름
        _model = SentenceTransformer(MODEL_NAME, device="cpu")
    return _model.encode(texts, normalize_embeddings=True, batch_size=32).astype(np.float32)


# e5 모델은 검색어 앞에 "query: ", 저장할 문서 앞에 "passage: "를 붙이도록 학습됨
def embed_passages(texts: list[str]) -> np.ndarray:
    return _encode([f"passage: {t}" for t in texts])


def embed_query(text: str) -> np.ndarray:
    return _encode([f"query: {text}"])[0]


def to_blob(vec: np.ndarray) -> bytes:
    return vec.astype(np.float32).tobytes()


def from_blob(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)
