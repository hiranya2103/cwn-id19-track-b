"""mock-ai: จำลอง API แบบ OpenAI ของ vLLM (DESIGN.md §3 · §6.3) โดยตอบจากชื่อไฟล์ (header X-Item-Name)

POST /v1/chat/completions (stream true/false) · GET /v1/models · GET /health · POST /reset
- ชื่อ p<p_pct> (ต่อท้ายได้ เช่น p72_a.png) · ชื่ออื่น = p10 · label = damaged เมื่อ p_pct >= 50
- conf_pct = p_pct (damaged) หรือ 100 - p_pct · ค่า label เป็น token เดียว
  logprob = ln(min(conf_pct + 0.5, 100) / 100) → floor(exp(logprob) * 100) = conf_pct พอดี
- poison → 500 ทุกครั้ง · fail2 → 500 สองครั้งแรกของชื่อนั้น (ตัวนับร่วมกัน 2 ตัวผ่าน volume STATE_DIR)
- หน่วง MOCK_DELAY_MS ก่อนตอบ (stream: ก่อน chunk แรกที่มีข้อความ) · MOCK_TOKEN_MS หน่วงต่อ chunk (stream)
รัน: uvicorn main:app --host 0.0.0.0 --port $PORT   (mock-ai-0=8001, mock-ai-1=8002)
env: AI_API_KEY (ถ้าตั้ง = ตรวจ Bearer · ปกติ NGINX ตรวจแทน) · MOCK_DELAY_MS · MOCK_TOKEN_MS · STATE_DIR · PORT · SERVER_NAME
"""
import asyncio
import fcntl
import json
import math
import os
import re
import time
import uuid
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

STATE_DIR = os.environ.get("STATE_DIR", "/state")
PORT = os.environ.get("PORT", "8001")
SERVER = os.environ.get("SERVER_NAME", f"mock-{PORT}")
# p<ตัวเลข> ที่ต้นชื่อหรือหลังตัวคั่น (p72.png · p72_a.png · fail2_p72.png) · ไม่จับ "ap72" หรือ "p1234"
NAME_RE = re.compile(r"(?<![A-Za-z0-9])p(\d{1,3})(?!\d)", re.IGNORECASE)
DEFAULT_P = 10

app = FastAPI()


def _ms_env(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.environ.get(name, str(default)))) / 1000.0
    except ValueError:
        return default / 1000.0


def _delay() -> float:
    return _ms_env("MOCK_DELAY_MS", 200)


def _token_delay() -> float:
    return _ms_env("MOCK_TOKEN_MS", 5)


def _counter_path() -> str:
    os.makedirs(STATE_DIR, exist_ok=True)
    return os.path.join(STATE_DIR, "fail2_counters.json")


def _bump(name: str) -> int:
    """เพิ่มตัวนับของชื่อไฟล์ใต้ flock (ใช้ร่วมกัน 2 ตัว) คืนค่าครั้งที่"""
    with open(_counter_path() + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            p = _counter_path()
            try:
                with open(p) as f:
                    d = json.load(f)
            except (FileNotFoundError, ValueError):
                d = {}
            d[name] = d.get(name, 0) + 1
            tmp = p + ".tmp"
            with open(tmp, "w") as f:
                json.dump(d, f)
            os.replace(tmp, p)
            return d[name]
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _auth_ok(request: Request) -> bool:
    key = os.environ.get("AI_API_KEY", "")
    if not key:
        return True
    return request.headers.get("authorization", "") == f"Bearer {key}"


def _item_name(request: Request) -> str:
    raw = request.headers.get("x-item-name", "") or ""
    try:
        raw = unquote(raw)
    except Exception:  # noqa: BLE001
        pass
    return os.path.basename(raw.replace("\\", "/")).strip()


def _p_pct(name: str) -> int:
    m = NAME_RE.search(name)
    if not m:
        return DEFAULT_P
    v = int(m.group(1))
    return v if 0 <= v <= 100 else DEFAULT_P


def _err(status: int, message: str, etype: str) -> JSONResponse:
    return JSONResponse(
        {"object": "error", "message": message, "type": etype, "code": status},
        status_code=status,
        headers={"X-Served-By": SERVER},
    )


def _tok(token: str, logprob: float, top_n: int) -> dict:
    entry = {"token": token, "logprob": logprob, "bytes": list(token.encode("utf-8"))}
    entry["top_logprobs"] = [dict(entry)] if top_n > 0 else []
    return entry


def _answer(p_pct: int):
    """คืน (content, tokens[(text, logprob)]) · ต่อ token ทั้งหมดแล้วได้ content ทุกตัวอักษร"""
    label = "damaged" if p_pct >= 50 else "undamaged"
    conf = p_pct if label == "damaged" else 100 - p_pct
    lp = math.log(min(conf + 0.5, 100) / 100)
    summary = f"สรุปจำลอง p{p_pct}"
    content = json.dumps({"label": label, "summary_th": summary}, ensure_ascii=False)
    parts = ['{"', "label", '":', ' "', label, '",', ' "', "summary_th", '":', ' "']
    # ข้อความสรุปแบ่งเป็นชิ้นละ ≤ 3 ตัวอักษร ให้ stream มีหลาย chunk
    parts += [summary[i:i + 3] for i in range(0, len(summary), 3)]
    parts.append('"}')
    assert "".join(parts) == content
    toks = [(t, lp if i == 4 else 0.0) for i, t in enumerate(parts)]
    return content, toks


def _prompt_tokens(body: dict) -> int:
    n = 0
    for m in body.get("messages") or []:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, str):
            n += max(1, len(c) // 4)
        elif isinstance(c, list):
            for part in c:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    n += max(1, len(str(part.get("text", ""))) // 4)
                elif part.get("type") == "image_url":
                    n += 256  # ประมาณ token ของภาพ
    return n


@app.get("/health")
async def health():
    return {"status": "ready", "server": SERVER}


@app.get("/v1/models")
async def models():
    now = int(time.time())
    return {
        "object": "list",
        "data": [
            {"id": mid, "object": "model", "created": now, "owned_by": "mock"}
            for mid in ("stormeye", "base")
        ],
    }


@app.post("/reset")
async def reset():
    with open(_counter_path() + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            with open(_counter_path(), "w") as f:
                f.write("{}")
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)
    return {"status": "reset", "server": SERVER}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    if not _auth_ok(request):
        return _err(401, "invalid api key", "AuthenticationError")
    try:
        body = json.loads(await request.body() or b"{}")
        if not isinstance(body, dict):
            raise ValueError("body must be an object")
    except (ValueError, UnicodeDecodeError) as e:
        return _err(400, f"invalid JSON body: {e}", "BadRequestError")

    name = _item_name(request)
    low = name.lower()
    await asyncio.sleep(_delay())
    if "poison" in low:
        return _err(500, f"mock poison: {name}", "InternalServerError")
    if "fail2" in low:
        n = await asyncio.to_thread(_bump, name)
        if n <= 2:
            return _err(500, f"mock fail2 attempt {n}: {name}", "InternalServerError")

    p = _p_pct(name)
    content, toks = _answer(p)
    want_lp = body.get("logprobs") is not False
    try:
        top_n = int(body.get("top_logprobs") or 0)
    except (TypeError, ValueError):
        top_n = 0
    model = str(body.get("model") or "stormeye")
    rid = f"chatcmpl-{uuid.uuid4().hex}"
    created = int(time.time())
    prompt_tokens = _prompt_tokens(body)
    usage = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": len(toks),
        "total_tokens": prompt_tokens + len(toks),
    }
    headers = {"X-Served-By": SERVER, "X-Mock-P-Pct": str(p)}

    if not body.get("stream"):
        lp = {"content": [_tok(t, v, top_n) for t, v in toks]} if want_lp else None
        return JSONResponse(
            {
                "id": rid,
                "object": "chat.completion",
                "created": created,
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "logprobs": lp,
                        "finish_reason": "stop",
                    }
                ],
                "usage": usage,
            },
            headers=headers,
        )

    so = body.get("stream_options") or {}
    include_usage = bool(isinstance(so, dict) and so.get("include_usage"))
    tdelay = _token_delay()

    def chunk(delta: dict, lp, finish, with_usage=None, choices=True) -> str:
        obj = {
            "id": rid,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": (
                [{"index": 0, "delta": delta, "logprobs": lp, "finish_reason": finish}]
                if choices
                else []
            ),
        }
        if include_usage:
            obj["usage"] = with_usage
        return "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n"

    async def gen():
        yield chunk({"role": "assistant", "content": ""}, None, None)
        for i, (t, v) in enumerate(toks):
            if i and tdelay:
                await asyncio.sleep(tdelay)
            lp = {"content": [_tok(t, v, top_n)]} if want_lp else None
            yield chunk({"content": t}, lp, None)
        yield chunk({}, None, "stop")
        if include_usage:
            yield chunk({}, None, None, with_usage=usage, choices=False)
        yield "data: [DONE]\n\n"

    headers.update({"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    return StreamingResponse(gen(), media_type="text/event-stream", headers=headers)
