"""다시기억 웹 화면

    python app.py           -> 맥에서만: http://localhost:8000
    python app.py --phone   -> 같은 와이파이의 아이폰에서도 접속 (비밀 키가 붙은 주소 출력)

--phone은 같은 와이파이의 누구나 주소에 접근할 수 있게 열리므로,
비밀 키가 없으면 막히게 해둠. 학교 와이파이에서는 되도록 쓰지 말고 집에서 쓰기.
"""
from __future__ import annotations

import argparse
import secrets
import socket
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from db import ROOT, connect
from search import fmt_time, search

app = FastAPI(title="다시기억")
conn = connect()
THUMBS = ROOT / "data" / "thumbs"
KEY_FILE = ROOT / "data" / "key.txt"
REQUIRE_KEY = False


def access_key() -> str:
    if not KEY_FILE.exists():
        KEY_FILE.write_text(secrets.token_urlsafe(8))
    return KEY_FILE.read_text().strip()


@app.middleware("http")
async def check_key(request: Request, call_next):
    if REQUIRE_KEY:
        key = access_key()
        given = request.query_params.get("key") or request.cookies.get("dasi_key")
        if given != key:
            return JSONResponse({"error": "접근 키가 필요해요"}, status_code=403)
        resp = await call_next(request)
        if request.query_params.get("key"):  # 한 번 키로 들어오면 쿠키로 기억
            resp.set_cookie("dasi_key", key, max_age=60 * 60 * 24 * 30, httponly=True, samesite="strict")
        return resp
    return await call_next(request)


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")


@app.get("/api/search")
def api_search(q: str, course: str | None = None):
    if not q.strip():
        return {"query": q, "results": [], "photos": []}
    return search(q.strip(), course or None, k=8, conn=conn)


@app.get("/api/ask")
def api_ask(q: str, course: str | None = None):
    """근거 붙은 AI 답변 (처음 한 번은 모델 불러오느라 느림)"""
    from ask import answer
    if not q.strip():
        raise HTTPException(400, "질문이 비어 있어요")
    return answer(q.strip(), course or None, conn=conn)


@app.get("/api/ai")
def api_ai():
    """AI 답변 기능을 쓸 수 있는지 (모델이 받아져 있는지)"""
    from vlm import status
    ok, why = status()
    return {"ok": ok, "detail": why}


@app.get("/api/lectures")
def api_lectures():
    rows = conn.execute("""
        SELECT l.id, l.course, l.recorded_at, l.duration,
               (SELECT COUNT(*) FROM photos p WHERE p.lecture_id = l.id) AS photos
        FROM lectures l ORDER BY l.recorded_at DESC
    """).fetchall()
    return [dict(r, date=r["recorded_at"][:10], length=fmt_time(r["duration"] or 0)) for r in rows]


@app.get("/api/lecture/{lid}")
def api_lecture(lid: int):
    lec = conn.execute("SELECT id, course, recorded_at, duration FROM lectures WHERE id = ?", (lid,)).fetchone()
    if not lec:
        raise HTTPException(404)
    segs = conn.execute("SELECT start, text FROM segments WHERE lecture_id = ? ORDER BY start", (lid,)).fetchall()
    photos = conn.execute(
        "SELECT id, offset, caption, ocr_text FROM photos WHERE lecture_id = ? ORDER BY offset", (lid,)
    ).fetchall()
    return {
        **dict(lec), "date": lec["recorded_at"][:10],
        "segments": [dict(s, time=fmt_time(s["start"])) for s in segs],
        "photos": [dict(p, time=fmt_time(p["offset"] or 0)) for p in photos],
    }


@app.get("/audio/{lid}")
def audio(lid: int):
    row = conn.execute("SELECT audio_path FROM lectures WHERE id = ?", (lid,)).fetchone()
    if not row or not Path(row["audio_path"]).exists():
        raise HTTPException(404, "녹음 파일을 찾을 수 없어요 (옮기거나 지웠나요?)")
    return FileResponse(row["audio_path"])  # 구간 요청(Range) 지원 -> 아이폰에서 원하는 지점부터 재생 가능


@app.get("/photo/{pid}")
def photo(pid: int):
    """HEIC는 크롬에서 안 보이니 JPEG로 바꿔서 캐시"""
    row = conn.execute("SELECT path FROM photos WHERE id = ?", (pid,)).fetchone()
    if not row:
        raise HTTPException(404)
    THUMBS.mkdir(parents=True, exist_ok=True)
    out = THUMBS / f"{pid}.jpg"
    if not out.exists():
        from photos import _open_image
        img = _open_image(Path(row["path"]))
        from PIL import ImageOps
        img = ImageOps.exif_transpose(img).convert("RGB")  # 세로로 찍은 사진 방향 바로잡기
        img.thumbnail((1600, 1600))
        img.save(out, "JPEG", quality=85)
    return FileResponse(out, media_type="image/jpeg")


def lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    import uvicorn

    p = argparse.ArgumentParser()
    p.add_argument("--phone", action="store_true", help="같은 와이파이의 아이폰에서 접속 허용")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()

    if args.phone:
        REQUIRE_KEY = True
        url = f"http://{lan_ip()}:{args.port}/?key={access_key()}"
        print(f"\n📱 아이폰 사파리에서 이 주소로 접속 (한 번 들어가면 30일 동안 기억):\n   {url}\n")
        uvicorn.run(app, host="0.0.0.0", port=args.port)
    else:
        print(f"\n💻 브라우저에서 접속: http://localhost:{args.port}\n")
        uvicorn.run(app, host="127.0.0.1", port=args.port)
