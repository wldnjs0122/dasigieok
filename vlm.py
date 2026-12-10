"""이미지 + 글을 같이 이해하는 AI(VLM) 엔진 — 다시기억의 멀티모달 핵심

하는 일 두 가지:
  1) 판서 사진 이해 (vision.py): 사진을 보고 한국어 설명을 씀 → 검색에 들어감
  2) 근거 붙은 답변 (ask.py): 찾은 녹음 구간 + 그 시점 판서 사진을 보고 답함

모델: Qwen3-VL-2B-Instruct (4비트, 약 1.8GB)
  - 알리바바 Qwen의 이미지-글 모델. 한국어 포함 다국어, 글자 많은 이미지(OCR)에 강함
  - MLX(맥 GPU)로 돌아감. 받아쓰기에 쓰는 것과 같은 엔진
  - 8GB 맥북 기준으로 고른 크기. 더 좋은 품질을 원하면 4B(약 3.1GB)로 바꿀 수 있음:
        export DASI_VLM_MODEL=mlx-community/Qwen3-VL-4B-Instruct-4bit

처음 한 번 모델 받기 (느린 와이파이면 몇 시간, 끊겨도 이어 받음):
    python vlm.py --download
잘 되는지 사진 한 장으로 확인:
    python vlm.py --test inbox/판서.jpg
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from db import ROOT

MODEL = os.environ.get("DASI_VLM_MODEL", "mlx-community/Qwen3-VL-2B-Instruct-4bit")
CACHE = ROOT / "data" / "vlm_images"
MAX_SIDE = 1024  # 사진 긴 변을 이 크기로 줄임. 클수록 정확하지만 느리고 메모리를 많이 씀
FAKE = bool(os.environ.get("DASI_FAKE_VLM"))  # 테스트용: 모델 없이 가짜 답변

_model = None
_processor = None

# MLX는 GPU 작업 줄(stream)이 스레드마다 따로라서, 모델을 불러온 스레드와 다른 스레드에서 돌리면
# "There is no Stream(gpu) in current thread" 에러가 날 수 있음. 웹 서버는 요청마다 스레드가 바뀌니까
# AI 작업은 전부 이 전용 스레드 하나에서만 하게 함 (덤으로 동시에 두 개 돌려서 메모리 터지는 것도 막음)
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vlm")


class VLMUnavailable(RuntimeError):
    """모델이나 패키지가 없어서 AI 기능을 못 쓸 때"""


def status() -> tuple[bool, str]:
    """(쓸 수 있는지, 안 되면 이유와 해결 방법)"""
    if FAKE:
        return True, "가짜 모드"
    import importlib.util
    if importlib.util.find_spec("mlx_vlm") is None:  # 불러오지는 않고 설치 여부만 확인 (가벼움)
        return False, "mlx-vlm 패키지가 없어요 → pip install -r requirements-ai.txt"
    try:
        from huggingface_hub import snapshot_download
        snapshot_download(MODEL, local_files_only=True)
    except Exception:
        return False, f"모델이 아직 없어요 ({MODEL}) → python vlm.py --download"
    return True, MODEL


def available() -> bool:
    return status()[0]


def download() -> None:
    """모델 미리 받기. 중간에 끊겨도 다시 실행하면 받은 데부터 이어 받음"""
    from huggingface_hub import snapshot_download
    print(f"⬇️  {MODEL} 받는 중 (약 1.8GB, 한 번만 받으면 됨)")
    print("   맥이 잠들지 않게 다른 터미널 창에서 `caffeinate -d`를 켜 두세요.")
    path = snapshot_download(MODEL)
    print(f"✅ 다운로드 완료: {path}")


def _load():
    global _model, _processor
    if _model is None:
        ok, why = status()
        if not ok:
            raise VLMUnavailable(why)
        from mlx_vlm import load
        print(f"👁  이미지 이해 모델 불러오는 중... ({MODEL})")
        _model, _processor = load(MODEL)
    return _model, _processor


def unload() -> None:
    """메모리 돌려주기 (8GB 맥북에서 다른 모델을 띄우기 전에)"""
    _worker.submit(_unload).result()


def _unload() -> None:
    global _model, _processor
    _model = _processor = None
    try:
        import gc

        import mlx.core as mx
        gc.collect()
        mx.clear_cache()
    except Exception:
        pass


def prepare_image(path: str | Path) -> str:
    """AI에 넣기 좋게 사진 준비: HEIC → JPEG, 방향 바로잡기, 크기 줄이기. 한 번 만든 건 재사용"""
    path = Path(path)
    key = hashlib.md5(f"{path.resolve()}|{MAX_SIDE}".encode()).hexdigest()[:16]
    out = CACHE / f"{key}.jpg"
    if out.exists():
        return str(out)
    from PIL import ImageOps

    from photos import _open_image
    CACHE.mkdir(parents=True, exist_ok=True)
    img = ImageOps.exif_transpose(_open_image(path)).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    img.save(out, "JPEG", quality=90)
    return str(out)


def _clean(text: str) -> str:
    # 생각 과정(<think>...</think>)을 내보내는 모델이 있어서 답만 남김
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = text.replace("<|im_end|>", "").replace("<|endoftext|>", "")
    return text.strip()


def _fake(prompt: str, images: list[str]) -> str:
    if images and "설명" in prompt and "질문" not in prompt:
        return "칠판 판서 사진. 이진 탐색 트리 그림이 있고 루트 8에서 노드를 삭제하는 과정을 화살표로 보여줌."
    nums = sorted(set(re.findall(r"\[(\d+)\]", prompt)))
    cite = "".join(f"[{n}]" for n in nums[:2])
    return f"기록에 따르면 관련 내용은 이렇습니다. {cite}".strip()


def generate(prompt: str, images: list[str | Path] | None = None, max_tokens: int = 400) -> str:
    """프롬프트(+사진들) → 답변 글"""
    imgs = [prepare_image(p) for p in (images or [])]
    if FAKE:
        return _fake(prompt, imgs)
    return _worker.submit(_generate, prompt, imgs, max_tokens).result()


def _generate(prompt: str, imgs: list[str], max_tokens: int) -> str:
    model, processor = _load()
    from mlx_vlm import apply_chat_template
    from mlx_vlm import generate as vgen

    formatted = apply_chat_template(
        processor, model.config, prompt, num_images=len(imgs),
        enable_thinking=False,  # 생각 모드가 있는 모델이면 끔 (빠르고 짧게)
    )
    out = vgen(
        model, processor, formatted, image=imgs or None,
        max_tokens=max_tokens,
        temperature=0.0,          # 같은 질문엔 같은 답 (지어내기 줄이기)
        repetition_penalty=1.05,  # 같은 말 반복 방지
        verbose=False,
    )
    return _clean(getattr(out, "text", out))


def main():
    p = argparse.ArgumentParser(description="이미지 이해 AI 모델 관리")
    p.add_argument("--download", action="store_true", help="모델 미리 받기")
    p.add_argument("--status", action="store_true", help="쓸 수 있는 상태인지 확인")
    p.add_argument("--test", type=Path, help="사진 한 장 설명해 보기")
    args = p.parse_args()

    if args.download:
        download()
    elif args.test:
        if not args.test.exists():
            sys.exit(f"❌ 사진 파일이 없어요: {args.test}")
        ok, why = status()
        if not ok:
            sys.exit(f"❌ 아직 못 씀: {why}")
        from vision import describe_image
        print(describe_image(args.test))
    else:
        ok, why = status()
        print(("✅ 사용 가능: " if ok else "❌ 아직 못 씀: ") + why)
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
