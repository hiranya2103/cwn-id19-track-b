#!/usr/bin/env python3
"""StormEye serving toolkit · hw-19b-w4rzne (problem 6 · track B) · README "การวัด Serving" · DESIGN.md §3 §7

Everything the rented machine needs for serving lives in this one file (block B09). Standard library only
(asyncio HTTP/1.1 client, no aiohttp). Pillow is needed only to resize images (--image-size > 0), same as ai/train.
Every request goes through NGINX (default http://127.0.0.1:8080), so every request_id is in nginx_access.log.

  capacity   closed-loop users per config c1|c2|c3 · N = 1,2,4,8,16,32,64,128,256,512 · warm-up 10 s + measure 60 s
             · stream true · stream_options.include_usage · stop after 2 failing levels in a row
             → appends results/serving/loadgen_raw.jsonl (all requests, warm-up and errors included)
  failover   N_f = max(1, floor(capacity_c3 × 0.5)) users · 90 s, no warm-up · stop GPU 1 (port 8002) at second 30
             → loadgen_raw.jsonl (config "failover") + results/serving/failover_timeline.json
  summarize  loadgen_raw.jsonl (+ failover_timeline.json) → results/serving/summary.json (hw_checker definitions)
  eval       hidden eval set in ORDER · 4 in flight · 1 request per id · no resend
             → results/quality/predictions.jsonl (model stormeye) or baseline_predictions.jsonl (model base)
  serve      up c1|c2|c3 · down · stop-gpu1 · status   (vllm serve <base> --served-model-name base --enable-lora
             --lora-modules stormeye=<adapter> · 1 replica per GPU · CUDA_VISIBLE_DEVICES=0 → 8001 · =1 → 8002)
  nginx-conf c1|c2|c3 → nginx_c1.conf · nginx_c2.conf · nginx.conf (API key only via include, never in the conf)
  probe      a few streamed requests, printed only (nothing written)

Measurement per request (README table, track B)
  t_start  just before the request is sent (a new TCP connection, if needed, is inside the measured time)
  t_first  first SSE chunk whose delta.content is non-empty (the opening chunk with role and content "" is skipped)
  t_end    when the request finished: [DONE] read, error, or 60 s timeout (always set)
  completion_tokens  usage.completion_tokens of the include_usage chunk (number of content chunks if usage never came)
  stream_broken      HTTP 200 headers arrived but the stream ended without "data: [DONE]" (cut, reset or timeout)
  error    null = success · otherwise: HTTP ≠ 200 · timeout_60s · connect failure · stream_broken · stream_error
           · no_content · completion_tokens<2
  ttft_ms = t_first − t_start · speed_tps = (completion_tokens − 1) ÷ max(t_end − t_first, 0.001 s), both computed
  from the millisecond timestamps written to the file, so they equal what hw_checker recomputes.
User u sends request j (both from 0, j restarts every level) with ORDER[(u + j) % len(ORDER)], think time 0.

Examples (rented machine, ~/hw = repo, hidden eval in ~/hidden_eval, NONCE and AI_API_KEY in the environment):
  python3 ai/loadgen/loadgen.py nginx-conf c3 --install-key --install
  python3 ai/loadgen/loadgen.py serve up c3 --adapter ~/hw/results/train/adapter
  python3 ai/loadgen/loadgen.py eval --model base      # → results/quality/baseline_predictions.jsonl
  python3 ai/loadgen/loadgen.py eval --model stormeye  # → results/quality/predictions.jsonl
  python3 ai/loadgen/loadgen.py capacity --config c3
  python3 ai/loadgen/loadgen.py failover               # capacity of c3 from loadgen_raw.jsonl
  python3 ai/loadgen/loadgen.py summarize
Mock rehearsal (any manifest, any nonce): add --allow-any-nonce --image-size 0 --url http://<nginx>:8080
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import calendar
import csv
import datetime as dt
import glob
import hashlib
import json
import math
import multiprocessing as mp
import os
import queue as queue_mod
import re
import shlex
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "train"))
import stormeye_common as sc  # noqa: E402  (stdlib only at import time)

TAG = sc.TAG
LEVELS = (1, 2, 4, 8, 16, 32, 64, 128, 256, 512)
WARMUP_S, MEASURE_S, TIMEOUT_S = 10, 60, 60.0
SLO = {"ttft_p95_ms_max": 2000, "speed_p5_tps_min": 15.0, "error_rate_pct_lt": 1.0}
CONFIGS = ("c1", "c2", "c3")
FAILOVER_S, FAILOVER_STOP_S = 90, 30
EVAL_CONCURRENCY = 4
PORT_GPU0, PORT_GPU1 = 8001, 8002
TRAINED_MODEL, BASELINE_MODEL = sc.ADAPTER_NAME, "base"

HW_HOME = Path(os.environ.get("HW_HOME", str(Path.home() / "hw")))
SERVING_DIR = HW_HOME / "results" / "serving"
QUALITY_DIR = HW_HOME / "results" / "quality"
RUN_DIR = HW_HOME / "run"  # pid files and vLLM logs (not part of results/)
DEFAULT_URL = os.environ.get("LOADGEN_URL", "http://127.0.0.1:8080")
DEFAULT_EVAL_DIR = os.environ.get("HIDDEN_EVAL_DIR", str(Path.home() / "hidden_eval"))
KEY_INCLUDE = "/etc/nginx/hw_api_key.conf"


# ================================================================================================
# small helpers
# ================================================================================================
def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S', time.gmtime())}Z] {msg}", file=sys.stderr, flush=True)


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def iso_ms(ms: int | None) -> str | None:
    """epoch ms → 2026-12-20T08:15:30.123Z"""
    if ms is None:
        return None
    s, r = divmod(int(ms), 1000)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(s)) + f".{r:03d}Z"


def ms_of(value: Any) -> int | None:
    """ISO-8601 UTC string (or epoch ms) → epoch ms."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    d = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    d = d.astimezone(dt.timezone.utc)
    return calendar.timegm(d.timetuple()) * 1000 + d.microsecond // 1000


def nearest_rank(xs: list[float], q: float) -> float | None:
    """README: sorted ascending, p(q) = xs[ceil(q × len(xs)) − 1]."""
    if not xs:
        return None
    xs = sorted(xs)
    return xs[max(0, math.ceil(q * len(xs)) - 1)]


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        for no, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except ValueError:
                log(f"warning: {path}:{no} is not JSON (skipped)")


def check_phase(expected: str) -> None:
    """recorder reads ~/hw/PHASE · only warn, the caller owns the phase."""
    p = HW_HOME / "PHASE"
    try:
        cur = p.read_text(encoding="utf-8").strip()
    except OSError:
        return
    if cur != expected:
        log(f"warning: {p} = {cur!r} but this step belongs to phase {expected!r}")


def api_key(args: argparse.Namespace) -> str:
    if getattr(args, "key_file", None):
        return Path(args.key_file).expanduser().read_text(encoding="utf-8").strip()
    key = os.environ.get(args.key_env, "")
    if not key:
        log(f"warning: ${args.key_env} is empty — NGINX will answer 401")
    return key


# ================================================================================================
# hidden eval items in ORDER
# ================================================================================================
def read_manifest(path: Path) -> list[tuple[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = [((r.get("id") or "").strip(), (r.get("sha256") or "").strip().lower()) for r in csv.DictReader(fh)]
    rows = [r for r in rows if r[0]]
    ids = [r[0] for r in rows]
    if not rows or len(set(ids)) != len(ids):
        raise SystemExit(f"{path}: empty manifest or duplicate id")
    return rows


def nonce_matches(nonce: str) -> bool:
    return (bool(re.fullmatch(r"[a-z0-9]{12}", nonce))
            and int(hashlib.sha256(nonce.encode()).hexdigest()[:8], 16) == sc.SEED
            and TAG.endswith("-" + nonce[:6]))


def resolve_nonce(args: argparse.Namespace) -> str:
    nonce = (args.nonce or os.environ.get("NONCE", "")).strip()
    if not nonce:
        raise SystemExit("need --nonce or $NONCE (12 characters from the T0 sheet)")
    if not nonce_matches(nonce):
        if not args.allow_any_nonce:
            raise SystemExit(f"nonce does not give SEED {sc.SEED} / tag {TAG} "
                             "(--allow-any-nonce is for mock rehearsal only)")
        log("warning: nonce not checked against SEED/TAG (rehearsal)")
    return nonce


def order_ids(ids: list[str], nonce: str) -> list[str]:
    """README: ORDER = sorted(IDS, key=lambda i: sha256(f"{NONCE}:{i}").hexdigest())"""
    return sorted(ids, key=lambda i: hashlib.sha256(f"{nonce}:{i}".encode()).hexdigest())


def find_input(eval_dir: Path, rid: str) -> Path:
    p = eval_dir / rid
    if p.is_file():
        return p
    hits = sorted(q for q in eval_dir.glob(glob.escape(rid) + ".*") if q.is_file() and q.suffix != ".csv")
    if len(hits) != 1:
        raise SystemExit(f"input of id {rid!r}: {'not found' if not hits else 'ambiguous'} in {eval_dir}")
    return hits[0]


_MIME = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"),
         (b"RIFF", "image/webp"))


def image_data_url(path: Path, image_size: int) -> str:
    """Same preprocessing as the quality eval (ai/train: RGB, BICUBIC to image_size², PNG); 0 = file bytes as-is."""
    if image_size and image_size > 0:
        return sc.png_data_url(sc.load_image(path, image_size))
    data = path.read_bytes()
    mime = next((m for sig, m in _MIME if data.startswith(sig)), "application/octet-stream")
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def load_items(args: argparse.Namespace) -> list[dict[str, Any]]:
    """[{id, name, url}] in ORDER (the images are encoded, never displayed)."""
    eval_dir = Path(args.eval_dir).expanduser()
    manifest = Path(args.manifest).expanduser() if args.manifest else eval_dir / "manifest.csv"
    rows = read_manifest(manifest)
    sha = dict(rows)
    nonce = resolve_nonce(args)
    items = []
    for rid in order_ids([r[0] for r in rows], nonce):
        path = find_input(eval_dir, rid)
        if sha.get(rid) and not args.no_verify_sha and sc.sha256_file(path) != sha[rid]:
            raise SystemExit(f"sha256 of {path.name} does not match manifest")
        items.append({"id": rid, "name": path.name, "url": image_data_url(path, args.image_size)})
    log(f"{len(items)} items from {manifest} in ORDER · image_size={args.image_size}")
    return items


def chat_body(model: str, data_url: str, system: str, user: str, max_tokens: int, stream: bool,
              logprobs: bool = True) -> bytes:
    """DESIGN.md §3 body (the same prompt as everywhere) · stream → stream_options.include_usage."""
    body: dict[str, Any] = {"model": model, "messages": sc.build_messages(system, user, data_url),
                            "temperature": sc.TEMPERATURE, "max_tokens": max_tokens}
    if logprobs:
        body["logprobs"] = True
        body["top_logprobs"] = 1
    body["stream"] = bool(stream)
    if stream:
        body["stream_options"] = {"include_usage": True}
    return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


# ================================================================================================
# minimal asyncio HTTP/1.1 client (keep-alive · chunked · content-length · close-delimited)
# ================================================================================================
class Target:
    def __init__(self, url: str):
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise SystemExit(f"bad --url {url!r}")
        self.url = url
        self.tls = u.scheme == "https"
        self.host = u.hostname
        self.port = u.port or (443 if self.tls else 80)
        self.hostport = u.netloc.rsplit("@", 1)[-1]
        self.path = u.path.rstrip("/") + "/v1/chat/completions"


def request_head(target: Target, key: str, item_name: str | None, body_len: int, keepalive: bool) -> bytes:
    lines = [f"POST {target.path} HTTP/1.1", f"Host: {target.hostport}", "User-Agent: stormeye-loadgen/1",
             "Content-Type: application/json", "Accept: text/event-stream, application/json",
             f"Content-Length: {body_len}", "Connection: " + ("keep-alive" if keepalive else "close")]
    if key:
        lines.append(f"Authorization: Bearer {key}")
    if item_name:  # DESIGN §3: original file name in X-Item-Name (mock uses it, vLLM ignores it)
        lines.append("X-Item-Name: " + urllib.parse.quote(item_name, safe=""))
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")


class EmptyResponse(ConnectionError):
    """connection closed before any response byte"""


class BodyError(Exception):
    """response body ended early / malformed framing"""


class Conn:
    def __init__(self, target: Target):
        self.t = target
        self.r: asyncio.StreamReader | None = None
        self.w: asyncio.StreamWriter | None = None

    async def open(self) -> None:
        ctx = ssl.create_default_context() if self.t.tls else None
        self.r, self.w = await asyncio.open_connection(self.t.host, self.t.port, ssl=ctx, limit=1 << 22)

    def close(self) -> None:
        if self.w is not None:
            try:
                self.w.close()
            except Exception:  # noqa: BLE001
                pass
        self.r = self.w = None


async def read_head(r: asyncio.StreamReader) -> tuple[int, dict[str, str]]:
    line = await r.readline()
    if not line.endswith(b"\n"):
        raise EmptyResponse("connection closed before the status line")
    parts = line.decode("latin-1").split(None, 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/"):
        raise BodyError(f"bad status line {line[:60]!r}")
    status = int(parts[1])
    headers: dict[str, str] = {}
    while True:
        line = await r.readline()
        if not line.endswith(b"\n"):
            raise BodyError("connection closed inside the headers")
        if line in (b"\r\n", b"\n"):
            break
        k, _, v = line.decode("latin-1").partition(":")
        k, v = k.strip().lower(), v.strip()
        headers[k] = f"{headers[k]}, {v}" if k in headers else v
    return status, headers


async def iter_body(r: asyncio.StreamReader, headers: dict[str, str]):
    """Yield body bytes as they arrive; raise BodyError/IncompleteReadError when the framing is cut."""
    if "chunked" in headers.get("transfer-encoding", "").lower():
        while True:
            line = await r.readline()
            if not line.endswith(b"\n"):
                raise BodyError("stream cut (no chunk size)")
            size = int(line.split(b";", 1)[0].strip() or b"0", 16)
            if size == 0:
                while True:  # trailers
                    t = await r.readline()
                    if t in (b"\r\n", b"\n", b""):
                        return
            yield await r.readexactly(size)
            await r.readexactly(2)
    elif "content-length" in headers:
        left = int(headers["content-length"])
        while left > 0:
            data = await r.read(min(left, 1 << 16))
            if not data:
                raise BodyError("body shorter than Content-Length")
            left -= len(data)
            yield data
    else:
        while True:
            data = await r.read(1 << 16)
            if not data:
                return
            yield data


async def exchange(conn: Conn, head: bytes, body: bytes, st: dict[str, Any], on_data: Callable[[bytes], None]) -> None:
    """One request/response on conn. st gets status · request_id · x_upstream as soon as the headers arrive.

    A *reused* keep-alive connection that the server had already closed (EOF/reset before any response byte) is
    reopened once and the request written again — the first copy never reached NGINX. Fresh connections never retry.
    """
    for attempt in (0, 1):
        reused = conn.w is not None
        if not reused:
            await conn.open()
        try:
            conn.w.write(head)
            conn.w.write(body)
            await conn.w.drain()
            status, headers = await read_head(conn.r)
            break
        except (ConnectionError, asyncio.IncompleteReadError):
            conn.close()
            if reused and attempt == 0:
                continue
            raise
    st["status"] = status
    st["request_id"] = headers.get("x-request-id")
    st["x_upstream"] = headers.get("x-upstream")
    framed = "chunked" in headers.get("transfer-encoding", "").lower() or "content-length" in headers
    keep = framed and headers.get("connection", "").lower() != "close"
    try:
        async for data in iter_body(conn.r, headers):
            on_data(data)
    except BaseException:
        conn.close()
        raise
    if not keep:
        conn.close()


class SSE:
    """OpenAI/vLLM chat.completion.chunk stream → t_first · [DONE] · usage."""

    def __init__(self, keep_text: bool = False):
        self.buf = b""
        self.t_first_ms: int | None = None
        self.done = False
        self.ct: int | None = None
        self.chunks = 0
        self.err: str | None = None
        self.bad = 0
        self.text: list[str] | None = [] if keep_text else None

    def feed(self, data: bytes) -> None:
        self.buf += data
        while True:
            i = self.buf.find(b"\n")
            if i < 0:
                return
            line, self.buf = self.buf[:i], self.buf[i + 1:]
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if payload == b"[DONE]":
                self.done = True
                continue
            try:
                ev = json.loads(payload)
            except ValueError:
                self.bad += 1
                continue
            if not isinstance(ev, dict):
                self.bad += 1
                continue
            if ev.get("error"):
                self.err = json.dumps(ev["error"], ensure_ascii=False)[:200]
                continue
            ch = ev.get("choices")
            if ch and isinstance(ch[0], dict):
                piece = (ch[0].get("delta") or {}).get("content")
                if piece:
                    if self.t_first_ms is None:
                        self.t_first_ms = now_ms()
                    self.chunks += 1
                    if self.text is not None:
                        self.text.append(piece)
            u = ev.get("usage")
            if isinstance(u, dict) and u.get("completion_tokens") is not None:
                self.ct = int(u["completion_tokens"])


async def stream_request(conn: Conn, item: dict[str, Any], timeout: float, t_start_ms: int,
                         keep_text: bool = False) -> dict[str, Any]:
    """One streamed request → measured fields (no tag/config/n/run/user)."""
    st: dict[str, Any] = {"status": 0, "request_id": None, "x_upstream": None}
    sse = SSE(keep_text)
    snippet = bytearray()

    def on_data(data: bytes) -> None:
        if st["status"] == 200:
            sse.feed(data)
        elif len(snippet) < 200:
            snippet.extend(data[:200])

    exc = None
    try:
        await asyncio.wait_for(exchange(conn, item["head"], item["body"], st, on_data), timeout)
    except (asyncio.TimeoutError, TimeoutError):
        exc = "timeout"
        conn.close()
    except Exception as e:  # noqa: BLE001  connection refused/reset, cut chunk, ...
        exc = f"{type(e).__name__}: {e}"[:200]
        conn.close()
    t_end_ms = now_ms()
    got200 = st["status"] == 200
    broken = got200 and not sse.done
    ct = sse.ct if sse.ct is not None else (sse.chunks if got200 else None)
    status = st["status"]
    if exc == "timeout":
        error, status = f"timeout_{int(timeout)}s", 0
    elif status not in (0, 200):
        error = f"http_{status}: " + snippet.decode("utf-8", "replace").strip().replace("\n", " ")[:120]
    elif exc:
        error = ("stream_broken: " if got200 else "connect: ") + exc
    elif broken:
        error = "stream_broken: eof before [DONE]"
    elif sse.err:
        error = "stream_error: " + sse.err
    elif sse.bad:
        error = f"bad_sse_json x{sse.bad}"
    elif sse.t_first_ms is None:
        error = "no_content"
    elif ct is None or ct < 2:
        error = "completion_tokens<2"
    else:
        error = None
    ttft = speed = None
    if error is None:
        ttft = sse.t_first_ms - t_start_ms
        speed = round((ct - 1) / max((t_end_ms - sse.t_first_ms) / 1000.0, 0.001), 3)
    rec = {"t_start": iso_ms(t_start_ms), "t_first": iso_ms(sse.t_first_ms), "t_end": iso_ms(t_end_ms),
           "ttft_ms": ttft, "speed_tps": speed, "completion_tokens": ct, "stream_broken": broken,
           "status": status, "request_id": st["request_id"], "x_upstream": st["x_upstream"], "error": error}
    if keep_text:
        rec["text"] = "".join(sse.text or [])
    return rec


# ================================================================================================
# closed-loop users in worker processes
# ================================================================================================
async def _user_loop(u: int, ctx: dict[str, Any], put: Callable[[tuple], None]) -> None:
    conn = Conn(ctx["target"])
    items, n_items = ctx["items"], len(ctx["items"])
    j = 0
    try:
        while True:
            t_start = now_ms()
            if t_start >= ctx["stop_ms"]:
                break
            item = items[(u + j) % n_items]
            m = await stream_request(conn, item, ctx["timeout"], t_start)
            rec = {"tag": TAG, "config": ctx["config"], "n": ctx["n"], "run": ctx["run"], "user": u, "j": j,
                   "item_id": item["id"], "model": ctx["model"], "level_start": ctx["level_start"], **m}
            put(("rec", rec))
            j += 1
            if m["status"] == 0 and m["request_id"] is None and str(m["error"]).startswith("connect:"):
                await asyncio.sleep(0.2)  # NGINX itself unreachable: do not spin (these never reach NGINX)
    finally:
        conn.close()


async def _worker_main(users: list[int], ctx: dict[str, Any], q: Any) -> None:
    await asyncio.sleep(max(0.0, ctx["start_ms"] / 1000.0 - time.time()))
    await asyncio.gather(*(_user_loop(u, ctx, q.put) for u in users))


def _worker_entry(wid: int, users: list[int], ctx: dict[str, Any], q: Any) -> None:
    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # the master decides when to stop
        asyncio.run(_worker_main(users, ctx, q))
    except BaseException as e:  # noqa: BLE001
        q.put(("crash", wid, f"{type(e).__name__}: {e}"))
    finally:
        q.put(("done", wid, None))


def auto_procs(n: int) -> int:
    return max(1, min(math.ceil(n / 64), (os.cpu_count() or 2) // 2 or 1))


def run_level(base: dict[str, Any], config: str, n: int, run: int, warmup_s: float, measure_s: float,
              out_fh, procs: int = 0, schedule: list[tuple[float, Callable[[int], None]]] | None = None,
              label: str = "") -> tuple[list[dict[str, Any]], int]:
    """Run N closed-loop users from level_start for warmup_s + measure_s (no new request after that; requests in
    flight finish, bounded by the 60 s timeout). Every record is appended to out_fh as it completes.
    schedule: [(offset_s, fn(level_start_ms))] run in this (master) process. Returns (records, level_start_ms)."""
    nproc = max(1, min(procs or auto_procs(n), n))
    start_ms = now_ms() + 1000 + 100 * nproc  # time to fork and connect
    stop_ms = start_ms + int(round((warmup_s + measure_s) * 1000))
    ctx = dict(base, config=config, n=n, run=run, start_ms=start_ms, stop_ms=stop_ms, level_start=iso_ms(start_ms))
    try:
        mpc = mp.get_context("fork")
    except ValueError:
        mpc = mp.get_context("spawn")
    q = mpc.Queue()
    workers = []
    for w in range(nproc):
        users = list(range(w, n, nproc))
        if users:
            p = mpc.Process(target=_worker_entry, args=(w, users, ctx, q), daemon=True)
            p.start()
            workers.append(p)
    pending = sorted(schedule or [], key=lambda x: x[0])
    records: list[dict[str, Any]] = []
    done = errors = 0
    crashes: list[str] = []
    next_print = time.time() + 10
    name = label or f"{config} n={n} run={run}"
    log(f"{name}: level_start {iso_ms(start_ms)} · {nproc} process(es) · until {iso_ms(stop_ms)}")
    try:
        while done < len(workers):
            while pending and now_ms() >= start_ms + pending[0][0] * 1000:
                offset, fn = pending.pop(0)
                try:
                    fn(start_ms)
                except Exception as e:  # noqa: BLE001
                    log(f"{name}: scheduled action at {offset}s failed: {type(e).__name__}: {e}")
            try:
                msg = q.get(timeout=0.05 if pending else 0.5)
            except queue_mod.Empty:
                if not any(p.is_alive() for p in workers):
                    while True:  # drain what the dead workers left
                        try:
                            msg = q.get(timeout=0.2)
                        except queue_mod.Empty:
                            break
                        if msg[0] == "rec":
                            records.append(msg[1])
                            out_fh.write(json.dumps(msg[1], ensure_ascii=False) + "\n")
                    crashes.append("worker exited without 'done'")
                    break
                msg = None
            if msg is not None:
                kind = msg[0]
                if kind == "rec":
                    rec = msg[1]
                    records.append(rec)
                    errors += rec["error"] is not None
                    out_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                elif kind == "done":
                    done += 1
                elif kind == "crash":
                    crashes.append(msg[2])
            if time.time() >= next_print:
                out_fh.flush()
                el = (now_ms() - start_ms) / 1000
                log(f"{name}: t+{el:5.0f}s requests={len(records)} errors={errors}")
                next_print = time.time() + 10
    finally:
        out_fh.flush()
        for p in workers:
            p.join(timeout=5)
            if p.is_alive():
                p.terminate()
    for c in crashes:
        log(f"{name}: WORKER PROBLEM: {c}")
    for offset, _fn in pending:
        log(f"{name}: scheduled action at {offset}s never ran (level ended first)")
    return records, start_ms


# ================================================================================================
# statistics (hw_checker definitions)
# ================================================================================================
def level_stats(recs: list[dict[str, Any]], level_start_ms: int, warmup_s: float = WARMUP_S,
                measure_s: float = MEASURE_S, slo: dict[str, float] = SLO) -> dict[str, Any]:
    """Counted = t_start in [level_start + warm-up, + measure) · percentiles nearest-rank on counted successes."""
    lo = level_start_ms + int(round(warmup_s * 1000))
    hi = lo + int(round(measure_s * 1000))
    counted = [r for r in recs if lo <= ms_of(r["t_start"]) < hi]
    ok = [r for r in counted if r.get("error") is None]
    ttft, speed, tokens = [], [], 0
    for r in ok:
        t0, t1, t2 = ms_of(r["t_start"]), ms_of(r["t_first"]), ms_of(r["t_end"])
        ct = int(r["completion_tokens"])
        ttft.append(t1 - t0)
        speed.append((ct - 1) / max((t2 - t1) / 1000.0, 0.001))
        tokens += ct
    p95 = nearest_rank(ttft, 0.95)
    p5 = nearest_rank(speed, 0.05)
    err_pct = (len(counted) - len(ok)) / len(counted) * 100.0 if counted else None
    passed = bool(counted and ok and err_pct < slo["error_rate_pct_lt"] and p95 <= slo["ttft_p95_ms_max"]
                  and p5 >= slo["speed_p5_tps_min"])
    first = recs[0] if recs else {}
    return {
        "n": first.get("n"), "run": first.get("run"), "level_start": iso_ms(level_start_ms),
        "requests": len(counted), "ok": len(ok), "errors": len(counted) - len(ok),
        "stream_broken": sum(1 for r in counted if r.get("stream_broken")),
        "error_rate_pct": None if err_pct is None else round(err_pct, 3),
        "ttft_p95_ms": p95, "speed_p5_tps": None if p5 is None else round(p5, 3),
        "throughput_rps": round(len(ok) / measure_s, 3), "tokens_per_s": round(tokens / measure_s, 3),
        "pass": passed,
    }


def fmt_level(cfg: str, s: dict[str, Any]) -> str:
    def f(v, spec):
        return "-" if v is None else format(v, spec)
    return (f"{cfg} n={s['n']:>3} run={s['run']} requests={s['requests']:>5} err%={f(s['error_rate_pct'], '.2f'):>6} "
            f"ttft_p95={f(s['ttft_p95_ms'], '.0f'):>5}ms speed_p5={f(s['speed_p5_tps'], '.1f'):>6}tok/s "
            f"rps={s['throughput_rps']:.2f} tok/s={s['tokens_per_s']:.1f} {'PASS' if s['pass'] else 'FAIL'}")


def failover_stats(recs: list[dict[str, Any]], t0_ms: int, stop_ms: int | None,
                   duration_s: float = FAILOVER_S) -> dict[str, Any]:
    """Windows by t_start − t0: [0,30) [30,40) [40,90) · started before the stop and not finished at the stop
    → [30,40) · stream_broken counted separately per window."""
    names = ("0_30", "30_40", "40_90")
    out: dict[str, Any] = {}
    for k in names:
        out[f"requests_{k}"] = out[f"errors_{k}"] = out[f"stream_broken_{k}"] = 0
    for r in recs:
        ts, te = ms_of(r["t_start"]), ms_of(r.get("t_end"))
        rel = ts - t0_ms
        if rel < 0 or rel >= duration_s * 1000:
            continue
        if rel < 30_000:
            unfinished = stop_ms is not None and ts < stop_ms and (te is None or te > stop_ms)
            w = names[1] if unfinished else names[0]
        elif rel < 40_000:
            w = names[1]
        else:
            w = names[2]
        out[f"requests_{w}"] += 1
        out[f"errors_{w}"] += r.get("error") is not None
        out[f"stream_broken_{w}"] += bool(r.get("stream_broken"))
    out["pass"] = out["errors_40_90"] == 0
    return out


def group_raw(raw: Path) -> dict[tuple[str, int, int], list[dict[str, Any]]]:
    groups: dict[tuple[str, int, int], list[dict[str, Any]]] = {}
    if raw.exists():
        for r in iter_jsonl(raw):
            try:
                key = (str(r["config"]), int(r["n"]), int(r["run"]))
            except (KeyError, TypeError, ValueError):
                continue
            groups.setdefault(key, []).append(r)
    return groups


def group_start(recs: list[dict[str, Any]]) -> int:
    return min(ms_of(r["level_start"]) for r in recs)


def summarize(raw: Path, timeline: Path | None, warmup_s: float = WARMUP_S,
              measure_s: float = MEASURE_S) -> dict[str, Any]:
    groups = group_raw(raw)
    out: dict[str, Any] = {
        "tag": TAG, "generated_utc": iso_ms(now_ms()), "source": raw.name, "slo": SLO,
        "protocol": {"levels": list(LEVELS), "warmup_s": warmup_s, "measure_s": measure_s, "timeout_s": TIMEOUT_S,
                     "percentile": "nearest-rank xs[ceil(q*len)-1] on counted successes",
                     "counted": "t_start in [level_start+warmup, level_start+warmup+measure)",
                     "throughput_rps": "successes / measure_s", "tokens_per_s": "sum completion_tokens / measure_s",
                     "capacity": "max n with pass among first runs (run 1) · 0 if none"},
    }
    for cfg in CONFIGS:
        keys = sorted((k for k in groups if k[0] == cfg), key=lambda k: group_start(groups[k]))
        levels = [level_stats(groups[k], group_start(groups[k]), warmup_s, measure_s) for k in keys]
        first = {}
        for s in levels:  # hw_checker uses the first run of each level
            first.setdefault(s["n"], s)
        cap = max((n for n, s in first.items() if s["pass"]), default=0)
        out[cfg] = {"capacity": cap, "levels": levels}
    fo_keys = sorted((k for k in groups if k[0] == "failover"), key=lambda k: group_start(groups[k]))
    if fo_keys:
        key = fo_keys[0]
        recs = groups[key]
        tl: dict[str, Any] = {}
        if timeline and timeline.exists():
            tl = json.loads(timeline.read_text(encoding="utf-8"))
        t0 = ms_of(tl.get("t0_utc")) or group_start(recs)
        stop = ms_of(tl.get("stop_utc"))
        if stop is None:
            log("warning: failover_timeline has no stop_utc — using t0 + 30 s")
            stop = t0 + FAILOVER_STOP_S * 1000
        st = failover_stats(recs, t0, stop)
        out["failover"] = {"n_users": key[1], "run": key[2], "t0_utc": iso_ms(t0), "stop_utc": iso_ms(stop),
                           "errors_0_30": st["errors_0_30"], "errors_30_40": st["errors_30_40"],
                           "errors_40_90": st["errors_40_90"], "stream_broken_0_30": st["stream_broken_0_30"],
                           "stream_broken_30_40": st["stream_broken_30_40"],
                           "stream_broken_40_90": st["stream_broken_40_90"],
                           "requests_0_30": st["requests_0_30"], "requests_30_40": st["requests_30_40"],
                           "requests_40_90": st["requests_40_90"], "pass": st["pass"]}
    else:
        out["failover"] = None
    return out


# ================================================================================================
# load commands
# ================================================================================================
def load_base(args: argparse.Namespace, keepalive: bool = True) -> dict[str, Any]:
    """Items with ready request bytes (stream true) + the shared context for workers."""
    target = Target(args.url)
    key = api_key(args)
    system, user = sc.load_prompt(args.prompt) if args.prompt else sc.load_prompt()
    items = load_items(args)
    for it in items:
        it["body"] = chat_body(args.model, it.pop("url"), system, user, args.max_tokens, stream=True,
                               logprobs=not args.no_logprobs)
        it["head"] = request_head(target, key, it["name"], len(it["body"]), keepalive)
    return {"target": target, "items": items, "timeout": args.timeout, "model": args.model}


def preflight(base: dict[str, Any]) -> None:
    """One streamed request before any level: a wrong URL/key/model must not become run 1 of a level in the raw
    file (hw_checker uses run 1). Printed only, never written to loadgen_raw.jsonl."""
    async def one() -> dict[str, Any]:
        conn = Conn(base["target"])
        try:
            return await stream_request(conn, base["items"][0], base["timeout"], now_ms())
        finally:
            conn.close()

    m = asyncio.run(one())
    if m["error"] is not None:
        raise SystemExit(f"preflight failed ({m['error']}) — nothing written; check --url / key / model / serving")
    log(f"preflight ok: ttft {m['ttft_ms']} ms · {m['completion_tokens']} tokens · upstream {m['x_upstream']}")


def next_run(groups: dict[tuple[str, int, int], list], config: str, n: int) -> int:
    return max((k[2] for k in groups if k[0] == config and k[1] == n), default=0) + 1


def cmd_capacity(args: argparse.Namespace) -> int:
    check_phase("load")
    levels = [int(x) for x in args.levels.split(",")] if args.levels else list(LEVELS)
    if tuple(levels) != LEVELS or args.warmup != WARMUP_S or args.measure != MEASURE_S:
        log(f"warning: not the protocol (levels {list(LEVELS)} · {WARMUP_S}+{MEASURE_S} s) — rehearsal only")
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    groups = group_raw(out)
    results: list[dict[str, Any]] = []
    fails = 0
    if args.resume:  # continue the stop rule from what is already in the file (first runs only)
        for n in list(levels):
            key = (args.config, n, 1)
            if key not in groups:
                break
            s = level_stats(groups[key], group_start(groups[key]), args.warmup, args.measure)
            results.append(s)
            log("resume: " + fmt_level(args.config, s))
            fails = 0 if s["pass"] else fails + 1
            levels.remove(n)
        if fails >= 2:
            levels = []
    base = load_base(args)
    if levels and not args.no_preflight:
        preflight(base)
    with open(out, "a", encoding="utf-8", newline="\n") as fh:
        for i, n in enumerate(levels):
            run = next_run(groups, args.config, n)
            if run > 1:
                log(f"warning: {args.config} n={n} already has run {run - 1} in {out.name}; hw_checker uses run 1")
            recs, ls = run_level(base, args.config, n, run, args.warmup, args.measure, fh, args.procs)
            groups[(args.config, n, run)] = recs
            s = level_stats(recs, ls, args.warmup, args.measure)
            results.append(s)
            print(fmt_level(args.config, s), flush=True)
            fails = 0 if s["pass"] else fails + 1
            if fails >= 2:
                log(f"{args.config}: 2 failing levels in a row → stop")
                break
            if i + 1 < len(levels):
                time.sleep(args.gap)
    cap = max((s["n"] for s in results if s["pass"] and s["run"] == 1), default=0)
    print(json.dumps({"config": args.config, "capacity": cap,
                      "levels": [{k: s[k] for k in ("n", "run", "pass")} for s in results]}), flush=True)
    return 0


def run_shell(cmd: str, timeout: float = 60) -> int:
    log(f"$ {cmd}")
    try:
        return subprocess.run(cmd, shell=True, timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        log("command timed out")
        return -1


def cmd_failover(args: argparse.Namespace) -> int:
    check_phase("failover")
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    tl_path = Path(args.timeline).expanduser()
    cap = args.capacity
    if args.users:
        n_f = args.users
    else:
        if cap is None:
            cap = summarize(out, None)["c3"]["capacity"]
            log(f"capacity of c3 from {out.name} (first runs): {cap}")
        n_f = max(1, math.floor(cap * 0.5))
    groups = group_raw(out)
    run = next_run(groups, "failover", n_f)
    base = load_base(args)
    if not args.no_preflight:
        preflight(base)
    tl: dict[str, Any] = {"tag": TAG, "t0_utc": None, "stop_utc": None, "restart_utc": None,
                          "stopped_upstreams": args.stopped_upstream or [f"127.0.0.1:{PORT_GPU1}"],
                          "n_users": n_f, "capacity_c3": cap, "duration_s": args.duration, "stop_at_s": args.stop_at,
                          "config": "failover", "run": run}

    def on_start(ls: int) -> None:
        tl["t0_utc"] = iso_ms(ls)
        sc.write_json(tl_path, tl)

    def do_stop(ls: int) -> None:
        t = now_ms()
        tl["stop_utc"] = iso_ms(t)
        tl["stop_offset_s"] = round((t - ls) / 1000, 3)
        rc = run_shell(args.stop_cmd, 30) if args.stop_cmd else serve_stop_port(PORT_GPU1, 1)
        tl["stop_done_utc"] = iso_ms(now_ms())
        tl["stop_rc"] = rc
        sc.write_json(tl_path, tl)
        log(f"failover: upstream stopped at t+{tl['stop_offset_s']}s rc={rc}")

    with open(out, "a", encoding="utf-8", newline="\n") as fh:
        recs, ls = run_level(base, "failover", n_f, run, 0, args.duration, fh, args.procs,
                             schedule=[(0, on_start), (args.stop_at, do_stop)])
    tl["t0_utc"] = iso_ms(ls)
    tl["end_utc"] = iso_ms(now_ms())
    if args.restart_cmd:
        tl["restart_utc"] = iso_ms(now_ms())
        tl["restart_rc"] = run_shell(args.restart_cmd, 1800)
    sc.write_json(tl_path, tl)
    st = failover_stats(recs, ls, ms_of(tl["stop_utc"]), args.duration)
    print(json.dumps({"n_users": n_f, **st}, ensure_ascii=False), flush=True)
    log(f"timeline → {tl_path}")
    return 0


def cmd_summarize(args: argparse.Namespace) -> int:
    raw = Path(args.raw).expanduser()
    if not raw.exists():
        raise SystemExit(f"{raw} not found")
    tl = Path(args.timeline).expanduser() if args.timeline else None
    s = summarize(raw, tl, args.warmup, args.measure)
    sc.write_json(Path(args.out).expanduser(), s)
    for cfg in CONFIGS:
        for lv in s[cfg]["levels"]:
            print(fmt_level(cfg, lv))
        print(f"{cfg}: capacity = {s[cfg]['capacity']}")
    print("failover:", json.dumps(s["failover"], ensure_ascii=False))
    log(f"summary → {args.out}")
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    base = load_base(args, keepalive=False)

    async def main() -> None:
        conn = Conn(base["target"])
        for item in base["items"][: args.count]:
            m = await stream_request(conn, item, base["timeout"], now_ms(), keep_text=True)
            print(json.dumps({"item_id": item["id"], **m}, ensure_ascii=False), flush=True)
        conn.close()

    asyncio.run(main())
    return 0


# ================================================================================================
# hidden eval (quality) · ORDER · 4 in flight · 1 request per id · no resend
# ================================================================================================
async def json_request(conn: Conn, item: dict[str, Any], timeout: float) -> dict[str, Any]:
    st: dict[str, Any] = {"status": 0, "request_id": None, "x_upstream": None}
    chunks: list[bytes] = []
    t_send = now_ms()
    exc = None
    try:
        await asyncio.wait_for(exchange(conn, item["head"], item["body"], st, chunks.append), timeout)
    except (asyncio.TimeoutError, TimeoutError):
        exc = "timeout"
        conn.close()
    except Exception as e:  # noqa: BLE001
        exc = f"{type(e).__name__}: {e}"[:200]
        conn.close()
    t_recv = now_ms()
    raw: dict[str, Any] = {"text": None, "logprobs": [], "completion_tokens": None}
    answer, error, status = None, None, st["status"]
    body = b"".join(chunks)
    if exc == "timeout":
        status, error = 0, f"timeout_{int(timeout)}s"
    elif exc and status in (0, 200):
        error = ("body: " if status else "connect: ") + exc
    elif status != 200:
        error = f"http_{status}: " + body[:120].decode("utf-8", "replace").strip().replace("\n", " ")
    else:
        try:
            obj = json.loads(body)
            ch = obj["choices"][0]
            content = ch["message"]["content"]
            lp = (ch.get("logprobs") or {}).get("content") or []
            raw["text"] = content
            raw["completion_tokens"] = (obj.get("usage") or {}).get("completion_tokens")
            answer, raw["logprobs"], error = sc.parse_answer(content, lp)
        except (ValueError, KeyError, IndexError, TypeError) as e:
            error = f"bad response: {type(e).__name__}: {e}"[:200]
    return {"request_id": st["request_id"], "x_upstream": st["x_upstream"], "t_send": iso_ms(t_send),
            "t_recv": iso_ms(t_recv), "status": status, "raw": raw, "answer": answer, "error": error}


def cmd_eval(args: argparse.Namespace) -> int:
    check_phase("eval")
    label = "trained" if args.model == TRAINED_MODEL else "baseline"
    default_name = "predictions.jsonl" if label == "trained" else "baseline_predictions.jsonl"
    out = Path(args.out).expanduser() if args.out else QUALITY_DIR / default_name
    out.parent.mkdir(parents=True, exist_ok=True)
    target = Target(args.url)
    key = api_key(args)
    system, user = sc.load_prompt(args.prompt) if args.prompt else sc.load_prompt()
    items = load_items(args)
    written: set[str] = set()
    if out.exists() and out.stat().st_size > 0:
        if not args.resume:
            raise SystemExit(f"{out} exists — --resume continues it (ids already written are never sent again)")
        written = {str(r.get("id")) for r in iter_jsonl(out)}
        log(f"resume: {len(written)} ids already in {out.name}")
    todo = [it for it in items if it["id"] not in written]
    for it in todo:
        it["body"] = chat_body(args.model, it.pop("url"), system, user, args.max_tokens, stream=False)
        it["head"] = request_head(target, key, it["name"], len(it["body"]), keepalive=False)
    if todo:
        sc.require_gateway(args.url, key, [args.model])
    stats = {"done": 0, "errors": 0}
    t0 = time.time()

    async def main(fh) -> None:
        it_iter = iter(todo)

        async def worker() -> None:
            conn = Conn(target)
            for item in it_iter:  # shared iterator: each id is taken exactly once
                m = await json_request(conn, item, args.timeout)
                line = {"tag": TAG, "id": item["id"], "model": label, **m}
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
                fh.flush()
                stats["done"] += 1
                stats["errors"] += m["error"] is not None
                if stats["done"] % 20 == 0 or stats["done"] == len(todo):
                    log(f"eval {label}: {stats['done']}/{len(todo)} errors={stats['errors']} "
                        f"({time.time() - t0:.0f}s)")
            conn.close()

        await asyncio.gather(*(worker() for _ in range(args.concurrency)))

    with open(out, "a", encoding="utf-8", newline="\n") as fh:
        asyncio.run(main(fh))
    rows = list(iter_jsonl(out))
    ids = [str(r.get("id")) for r in rows]
    manifest_ids = {it["id"] for it in items}
    labels: dict[str, int] = {}
    for r in rows:
        lab = (r.get("answer") or {}).get("label", "null")
        labels[lab] = labels.get(lab, 0) + 1
    report = {"file": str(out), "model": label, "lines": len(rows), "unique_ids": len(set(ids)),
              "manifest": len(manifest_ids), "missing": len(manifest_ids - set(ids)),
              "extra": len(set(ids) - manifest_ids), "errors": sum(1 for r in rows if r.get("error")),
              "labels": labels}
    print(json.dumps(report, ensure_ascii=False), flush=True)
    ok = report["lines"] == report["unique_ids"] == report["manifest"] and not report["missing"]
    return 0 if ok else 1


# ================================================================================================
# vLLM replicas (DESIGN.md §7) · pid files in ~/hw/run
# ================================================================================================
LORA_RANKS = (1, 8, 16, 32, 64, 128, 256, 320, 512)


def http_ok(url: str, timeout: float = 3) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def gpu_procs(gpu: int) -> list[int]:
    try:
        outp = subprocess.run(["nvidia-smi", "-i", str(gpu), "--query-compute-apps=pid", "--format=csv,noheader"],
                              capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [int(x) for x in outp.split() if x.strip().isdigit()]


def is_vllm(pid: int) -> bool:
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").lower()
        comm = Path(f"/proc/{pid}/comm").read_bytes().lower()
    except OSError:
        return False
    return b"vllm" in cmd or b"vllm" in comm or b"enginecore" in comm


def pidfile(port: int) -> Path:
    return RUN_DIR / f"vllm_{port}.pid"


def serve_stop_port(port: int, gpu: int | None, grace_s: float = 0.0) -> int:
    """Kill the process group of the replica on port (SIGTERM + grace, then SIGKILL) and any vLLM process left
    on that GPU (VLLM::EngineCore can outlive its parent). grace_s 0 = SIGKILL at once (failover)."""
    pf = pidfile(port)
    killed = 0
    if pf.exists():
        try:
            pgid = int(pf.read_text().split()[0])
            if grace_s > 0:
                os.killpg(pgid, signal.SIGTERM)
                t_end = time.time() + grace_s
                while time.time() < t_end:
                    try:
                        os.killpg(pgid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.5)
            os.killpg(pgid, signal.SIGKILL)
            killed += 1
        except (ValueError, ProcessLookupError, PermissionError):
            pass
        pf.unlink(missing_ok=True)
    if gpu is not None:
        for _ in range(10):
            left = [p for p in gpu_procs(gpu) if is_vllm(p)]
            if not left:
                break
            for p in left:
                try:
                    os.kill(p, signal.SIGKILL)
                    killed += 1
                except ProcessLookupError:
                    pass
            time.sleep(0.5)
    log(f"port {port}: stop at {iso_ms(now_ms())} · {killed} kill(s)")
    return 0


def lora_rank(adapter: Path) -> int:
    try:
        r = int(json.loads((adapter / "adapter_config.json").read_text())["r"])
    except (OSError, ValueError, KeyError):
        return 16
    return next((x for x in LORA_RANKS if x >= r), r)


def cmd_serve(args: argparse.Namespace) -> int:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    if args.action == "status":
        for gpu, port in ((0, PORT_GPU0), (1, PORT_GPU1)):
            pid = pidfile(port).read_text().strip() if pidfile(port).exists() else None
            print(json.dumps({"gpu": gpu, "port": port, "pid": pid, "health": http_ok(f"http://127.0.0.1:{port}/health"),
                              "gpu_procs": gpu_procs(gpu)}))
        return 0
    if args.action == "stop-gpu1":
        return serve_stop_port(PORT_GPU1, 1)
    if args.action == "down":
        for gpu, port in ((0, PORT_GPU0), (1, PORT_GPU1)):
            serve_stop_port(port, gpu, grace_s=15)
        return 0
    # up c1|c2|c3
    cfg = args.config
    if cfg not in CONFIGS:
        raise SystemExit("serve up needs c1|c2|c3")
    if not args.adapter:
        raise SystemExit("serve up needs --adapter <LoRA dir>")
    adapter = Path(args.adapter).expanduser().resolve()
    if not (adapter / "adapter_config.json").is_file():
        raise SystemExit(f"{adapter} has no adapter_config.json (LoRA adapter dir expected)")
    if not shutil.which(args.vllm):
        raise SystemExit(f"{args.vllm!r} not found on PATH (pip install vllm)")
    replicas =[(0, PORT_GPU0)] + ([(1, PORT_GPU1)] if cfg == "c3" else [])
    mns = 1 if cfg == "c1" else args.max_num_seqs
    started = []
    for gpu, port in replicas:
        if http_ok(f"http://127.0.0.1:{port}/health"):
            log(f"port {port} already healthy — left as is")
            continue
        busy = gpu_procs(gpu)
        if busy and not args.force:
            raise SystemExit(f"GPU {gpu} still has processes {busy} (VLLM::EngineCore left?) — "
                             "run `serve down` or pass --force")
        cmd = [args.vllm, "serve", args.base_model, "--served-model-name", BASELINE_MODEL, "--enable-lora",
               "--lora-modules", f"{TRAINED_MODEL}={adapter}", "--max-lora-rank", str(lora_rank(adapter)),
               "--host", "127.0.0.1", "--port", str(port), "--max-num-seqs", str(mns),
               "--gpu-memory-utilization", str(args.gpu_mem), "--max-model-len", str(args.max_model_len),
               "--seed", str(sc.SEED)] + shlex.split(args.extra or "")
        env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu))
        logf = open(RUN_DIR / f"vllm_{port}.log", "ab")
        p = subprocess.Popen(cmd, env=env, stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
        pidfile(port).write_text(f"{p.pid}\n")
        info = {"config": cfg, "gpu": gpu, "port": port, "pid": p.pid, "cmd": cmd, "started_utc": iso_ms(now_ms())}
        (RUN_DIR / f"vllm_{port}.json").write_text(json.dumps(info, indent=2) + "\n")
        log(f"started GPU {gpu} → :{port} pid {p.pid} · {' '.join(shlex.quote(c) for c in cmd)}")
        started.append((port, p))
    deadline = time.time() + args.wait
    for port, p in started:
        while time.time() < deadline:
            if p.poll() is not None:
                raise SystemExit(f"vLLM on :{port} exited with {p.returncode} — see {RUN_DIR}/vllm_{port}.log")
            if http_ok(f"http://127.0.0.1:{port}/health"):
                log(f":{port} healthy")
                break
            time.sleep(3)
        else:
            raise SystemExit(f":{port} not healthy after {args.wait}s — see {RUN_DIR}/vllm_{port}.log")
    (RUN_DIR / "serving_config.json").write_text(json.dumps(
        {"config": cfg, "replicas": [p for _, p in replicas], "max_num_seqs": mns, "gpu_memory_utilization":
         args.gpu_mem, "max_model_len": args.max_model_len, "adapter": str(adapter),
         "base_model": args.base_model}, indent=2) + "\n")
    return 0


# ================================================================================================
# NGINX (DESIGN.md §3) · the key lives only in the include file
# ================================================================================================
NGINX_CONF = """# StormEye · {tag} · serving {cfg} · DESIGN.md §3 · generated by ai/loadgen/loadgen.py nginx-conf {cfg}
# API key: {key_include} (created from $AI_API_KEY by --install-key · never committed)
upstream vlm {{
    zone vlm 64k;
    least_conn;
{servers}
}}
log_format hw '$request_id|$msec|$upstream_addr|$upstream_response_time|$request_time|$status|$request_method|$uri|{tag}';
server {{
    listen {listen};
    client_max_body_size 32m;
    access_log {log_dir}/nginx_access.log hw;
    error_log  {log_dir}/nginx_error.log warn;
    add_header X-Request-Id $request_id always;
    add_header X-Upstream   $upstream_addr always;
    location /v1/ {{
        include {key_include};
        proxy_pass http://vlm;
        proxy_http_version 1.1;
        proxy_buffering off;
        proxy_next_upstream error timeout non_idempotent;
        proxy_connect_timeout 5s;
        proxy_read_timeout 60s;
        proxy_set_header Connection "";
        proxy_set_header X-Request-Id $request_id;
        proxy_set_header Authorization "";
    }}
}}
"""


def cmd_nginx_conf(args: argparse.Namespace) -> int:
    cfg = args.config
    if args.upstream:
        ups = [(u, "") for u in args.upstream]
    else:
        ups = [(f"127.0.0.1:{PORT_GPU0}", "   # GPU 0")]
        if cfg == "c3":
            ups.append((f"127.0.0.1:{PORT_GPU1}", "   # GPU 1"))
    servers = "\n".join(f"    server {a} max_fails={args.max_fails} fail_timeout={args.fail_timeout};{c}"
                        for a, c in ups)
    text = NGINX_CONF.format(tag=TAG, cfg=cfg, servers=servers, listen=args.listen, log_dir=args.log_dir,
                             key_include=args.key_include)
    out = Path(args.out).expanduser() if args.out else SERVING_DIR / ("nginx.conf" if cfg == "c3"
                                                                      else f"nginx_{cfg}.conf")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    log(f"{out} written ({len(ups)} upstream)")
    if args.install_key:
        key = api_key(args)
        if not key or '"' in key or "\n" in key:
            raise SystemExit("AI_API_KEY empty or has quote/newline")
        kp = Path(args.key_include)
        kp.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(kp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(f'if ($http_authorization != "Bearer {key}") {{ return 401; }}\n')
        log(f"{kp} written (mode 600)")
    if args.install:
        Path(args.log_dir).mkdir(parents=True, exist_ok=True)
        dest = Path(args.install_path)
        dest.write_text(text, encoding="utf-8", newline="\n")
        if subprocess.run(["nginx", "-t"]).returncode != 0:
            raise SystemExit("nginx -t failed")
        # reload works only with a live master (a zombie or a stale pid file would fool pgrep) -> else start;
        # no inherited stdio, or the daemon would keep the caller's pipe open
        quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        running = subprocess.run(["nginx", "-s", "reload"], **quiet).returncode == 0
        rc = 0 if running else subprocess.run(["nginx"], **quiet).returncode
        for _ in range(20):  # the port must really listen
            try:
                socket.create_connection(("127.0.0.1", int(str(args.listen).split(":")[-1])), timeout=1).close()
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise SystemExit(f"nginx does not listen on {args.listen} - see /var/log/nginx/error.log")
        log(f"installed {dest} · nginx {'reload' if running else 'start'} rc={rc}")
        return rc
    return 0


# ================================================================================================
# CLI
# ================================================================================================
def add_target_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--url", default=DEFAULT_URL, help="NGINX base URL (default %(default)s)")
    p.add_argument("--key-env", default="AI_API_KEY", help="env var holding the API key (never printed/stored)")
    p.add_argument("--key-file", help="file holding the API key instead of --key-env")


def add_item_args(p: argparse.ArgumentParser, model_default: str = TRAINED_MODEL) -> None:
    add_target_args(p)
    p.add_argument("--model", default=model_default, help="stormeye (trained LoRA) or base (Baseline)")
    p.add_argument("--eval-dir", default=DEFAULT_EVAL_DIR, help="hidden_eval/ folder (default %(default)s)")
    p.add_argument("--manifest", help="manifest.csv (default <eval-dir>/manifest.csv)")
    p.add_argument("--nonce", help="nonce of this problem (default $NONCE) → ORDER")
    p.add_argument("--allow-any-nonce", action="store_true", help="skip the SEED/TAG check (mock rehearsal)")
    p.add_argument("--no-verify-sha", action="store_true", help="do not check sha256 against the manifest")
    p.add_argument("--image-size", type=int, default=sc.IMAGE_SIZE,
                   help="resize to N×N PNG like the quality eval (default %(default)s · 0 = send file as is)")
    p.add_argument("--max-tokens", type=int, default=sc.MAX_TOKENS)
    p.add_argument("--prompt", help="prompt.md (default ai/train/prompt.md)")
    p.add_argument("--timeout", type=float, default=TIMEOUT_S, help="per request, to the last chunk")


def add_load_args(p: argparse.ArgumentParser) -> None:
    add_item_args(p)
    p.add_argument("--out", default=str(SERVING_DIR / "loadgen_raw.jsonl"), help="appended (default %(default)s)")
    p.add_argument("--procs", type=int, default=0, help="worker processes (0 = auto, 1 per 64 users)")
    p.add_argument("--no-logprobs", action="store_true", help="omit logprobs/top_logprobs (default: same body as the "
                                                               "Dispatcher)")
    p.add_argument("--no-preflight", action="store_true", help="skip the single check request before the run")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("capacity", help="c1|c2|c3 capacity levels → loadgen_raw.jsonl")
    add_load_args(p)
    p.add_argument("--config", required=True, choices=CONFIGS)
    p.add_argument("--levels", help=f"comma list (default {','.join(map(str, LEVELS))})")
    p.add_argument("--warmup", type=float, default=WARMUP_S)
    p.add_argument("--measure", type=float, default=MEASURE_S)
    p.add_argument("--gap", type=float, default=2.0, help="pause between levels (s)")
    p.add_argument("--resume", action="store_true", help="skip levels already in --out (run 1) and keep the stop "
                                                          "rule state")
    p.set_defaults(fn=cmd_capacity)

    p = sub.add_parser("failover", help="N_f users 90 s · stop GPU 1 at second 30 → raw + failover_timeline.json")
    add_load_args(p)
    p.add_argument("--capacity", type=int, help="capacity of c3 (default: from --out, first runs)")
    p.add_argument("--users", type=int, help="override N_f")
    p.add_argument("--duration", type=float, default=FAILOVER_S)
    p.add_argument("--stop-at", type=float, default=FAILOVER_STOP_S)
    p.add_argument("--stop-cmd", help="shell command that stops GPU 1 (default: built-in stop of :8002)")
    p.add_argument("--restart-cmd", help="shell command run after the 90 s (optional)")
    p.add_argument("--stopped-upstream", action="append", help="address(es) for the timeline (default 127.0.0.1:8002)")
    p.add_argument("--timeline", default=str(SERVING_DIR / "failover_timeline.json"))
    p.set_defaults(fn=cmd_failover)

    p = sub.add_parser("summarize", help="loadgen_raw.jsonl → summary.json")
    p.add_argument("--raw", default=str(SERVING_DIR / "loadgen_raw.jsonl"))
    p.add_argument("--timeline", default=str(SERVING_DIR / "failover_timeline.json"))
    p.add_argument("--out", default=str(SERVING_DIR / "summary.json"))
    p.add_argument("--warmup", type=float, default=WARMUP_S)
    p.add_argument("--measure", type=float, default=MEASURE_S)
    p.set_defaults(fn=cmd_summarize)

    p = sub.add_parser("eval", help="hidden eval → predictions.jsonl / baseline_predictions.jsonl")
    add_item_args(p)
    p.add_argument("--out", help="default results/quality/predictions.jsonl (stormeye) or baseline_predictions.jsonl")
    p.add_argument("--concurrency", type=int, default=EVAL_CONCURRENCY)
    p.add_argument("--resume", action="store_true", help="append; ids already in --out are not sent again")
    p.set_defaults(fn=cmd_eval)

    p = sub.add_parser("probe", help="a few streamed requests, printed only")
    add_item_args(p)
    p.add_argument("--count", type=int, default=3)
    p.add_argument("--no-logprobs", action="store_true")
    p.set_defaults(fn=cmd_probe)

    p = sub.add_parser("serve", help="vLLM replicas: up c1|c2|c3 · down · stop-gpu1 · status")
    p.add_argument("action", choices=("up", "down", "stop-gpu1", "status"))
    p.add_argument("config", nargs="?", choices=CONFIGS)
    p.add_argument("--adapter", help="LoRA adapter dir (served as model 'stormeye')")
    p.add_argument("--base-model", default=sc.BASE_MODEL)
    p.add_argument("--vllm", default="vllm")
    p.add_argument("--max-num-seqs", type=int, default=256, help="c2/c3 (c1 is always 1)")
    p.add_argument("--gpu-mem", type=float, default=0.90)
    p.add_argument("--max-model-len", type=int, default=4096)
    p.add_argument("--extra", help="extra vllm serve arguments")
    p.add_argument("--wait", type=float, default=900)
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_serve)

    p = sub.add_parser("nginx-conf", help="write nginx_c1.conf · nginx_c2.conf · nginx.conf (c3)")
    add_target_args(p)
    p.add_argument("config", choices=CONFIGS)
    p.add_argument("--out")
    p.add_argument("--upstream", action="append", help="override upstream address(es) (mock rehearsal)")
    p.add_argument("--listen", default="8080")
    p.add_argument("--log-dir", default=str(SERVING_DIR))
    p.add_argument("--key-include", default=KEY_INCLUDE)
    p.add_argument("--max-fails", type=int, default=1)
    p.add_argument("--fail-timeout", default="30s")
    p.add_argument("--install-key", action="store_true", help="write the include file from the API key")
    p.add_argument("--install", action="store_true", help="copy to --install-path, nginx -t, reload/start")
    p.add_argument("--install-path", default="/etc/nginx/conf.d/hw.conf")
    p.set_defaults(fn=cmd_nginx_conf)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
