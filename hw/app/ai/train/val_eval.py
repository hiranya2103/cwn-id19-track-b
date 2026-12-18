#!/usr/bin/env python3
"""StormEye · validation (500 images) through NGINX :8080 for Baseline and the trained model (phase `eval`).

    echo eval > ~/hw/PHASE
    AI_API_KEY=... python ai/train/val_eval.py                    # both models -> ~/hw/results/train/val_predictions.jsonl
    python ai/train/val_eval.py --models trained                   # only the adapter (appends with --append)
    python ai/train/val_eval.py --recompute ~/hw/results/train/val_predictions.jsonl   # metrics for COMPARE.md
    python ai/train/val_eval.py --dry-run                          # local fake vLLM server + dry-run data (no GPU)

Request = DESIGN.md §3 (same prompt.md · image_size · temperature 0 · max_tokens 128 · logprobs + top_logprobs 1)
· model "base" = Baseline (no adapter) · "stormeye" = LoRA adapter, both on the same vLLM servers behind NGINX
· 1 request per image per model, 4 in flight, never re-sent (a failure is recorded with answer = null).

One JSON line per (image, model) — README "schema ของ predictions.jsonl" + `truth`:
  tag · id · model (baseline|trained) · request_id · x_upstream · t_send · t_recv · status ·
  raw {text, logprobs (label-value tokens only), completion_tokens} · answer {label, p_pct, summary_len} | null ·
  truth {label, p_pct, summary_len} · error
f1_damaged = 2TP / (2TP + FP + FN), positive = damaged, answer null = wrong (stormeye_common.metrics_from_confusion).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stormeye_common as sc  # noqa: E402

MODEL_NAMES = {"baseline": "base", "trained": sc.ADAPTER_NAME}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-url", default=os.environ.get("VAL_BASE_URL", "http://127.0.0.1:8080"),
                   help="NGINX of the rented machine (never an upstream port directly)")
    p.add_argument("--api-key", default=os.environ.get("AI_API_KEY", ""), help="default: $AI_API_KEY")
    p.add_argument("--models", default="baseline,trained", help="comma list of baseline,trained")
    p.add_argument("--data-dir", help=f"prepare.py output (default {sc.DATA_DIR})")
    p.add_argument("--out", help=f"default {sc.RESULTS_TRAIN}/val_predictions.jsonl")
    p.add_argument("--append", action="store_true", help="append instead of overwrite")
    p.add_argument("--prompt", default=str(sc.PROMPT_MD))
    p.add_argument("--image-size", type=int, default=sc.IMAGE_SIZE)
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--timeout", type=float, default=60.0)
    p.add_argument("--limit", type=int, default=0, help="first N val rows only (smoke test)")
    p.add_argument("--recompute", metavar="JSONL", help="only print metrics of an existing predictions file")
    p.add_argument("--dry-run", action="store_true", help="fake local vLLM + dry-run data under <tmp>/stormeye-dryrun")
    a = p.parse_args(argv)
    if a.dry_run:
        root = Path(os.environ.get("TMPDIR", "/tmp")) / "stormeye-dryrun"
        a.data_dir = a.data_dir or str(root / "data")
        a.out = a.out or str(root / "results" / "train" / "val_predictions.jsonl")
    a.data_dir = a.data_dir or str(sc.DATA_DIR)
    a.out = a.out or str(sc.RESULTS_TRAIN / "val_predictions.jsonl")
    return a


# ------------------------------------------------------------------------------------------------
# One request
# ------------------------------------------------------------------------------------------------
def call_once(a: argparse.Namespace, system: str, user: str, row: dict[str, Any], model_key: str
              ) -> dict[str, Any]:
    img = sc.load_image(row["image_path"], a.image_size)
    body = {
        "model": MODEL_NAMES[model_key],
        "messages": sc.build_messages(system, user, sc.png_data_url(img)),
        "temperature": sc.TEMPERATURE, "max_tokens": sc.MAX_TOKENS,
        "logprobs": True, "top_logprobs": 1, "stream": False,
    }
    headers = {"Content-Type": "application/json", "X-Item-Name": Path(row["image"]).name}
    if a.api_key:
        headers["Authorization"] = f"Bearer {a.api_key}"
    req = urllib.request.Request(a.base_url.rstrip("/") + "/v1/chat/completions",
                                 data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    line: dict[str, Any] = {"tag": sc.TAG, "id": row["id"], "model": model_key, "request_id": None,
                            "x_upstream": None, "t_send": sc.utc_now(), "t_recv": None, "status": 0,
                            "raw": None, "answer": None,
                            "truth": sc.truth_of(row["label"], row["summary_th"]), "error": None}
    text = ""
    try:
        with urllib.request.urlopen(req, timeout=a.timeout) as resp:
            line["status"] = resp.status
            line["request_id"] = resp.headers.get("X-Request-Id")
            line["x_upstream"] = resp.headers.get("X-Upstream")
            text = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        line["status"] = exc.code
        line["request_id"] = exc.headers.get("X-Request-Id") if exc.headers else None
        line["x_upstream"] = exc.headers.get("X-Upstream") if exc.headers else None
        snippet = exc.read().decode("utf-8", errors="replace")[:160] if exc.fp else ""
        line["error"] = f"HTTP {exc.code}: {snippet}".strip()
    except Exception as exc:  # timeout / connection refused / reset
        line["status"] = 0
        line["error"] = f"{type(exc).__name__}: {exc}"[:200]
    line["t_recv"] = sc.utc_now()
    if line["error"] is None and line["status"] != 200:
        line["error"] = f"HTTP {line['status']}"
    if line["error"] is None:
        try:
            data = json.loads(text)
            choice = data["choices"][0]
            content = choice["message"]["content"]
            lp = ((choice.get("logprobs") or {}).get("content")) or []
            usage = data.get("usage") or {}
            answer, label_lp, err = sc.parse_answer(content, lp)
            line["raw"] = {"text": content, "logprobs": label_lp,
                           "completion_tokens": usage.get("completion_tokens")}
            line["answer"] = answer
            line["error"] = err
        except Exception as exc:
            line["raw"] = {"text": text[:2000], "logprobs": [], "completion_tokens": None}
            line["error"] = f"bad response: {type(exc).__name__}: {exc}"[:200]
    return line


# ------------------------------------------------------------------------------------------------
# Metrics
# ------------------------------------------------------------------------------------------------
def metrics_of(lines: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out = {}
    for model in sorted({ln["model"] for ln in lines}):
        pairs = [(ln["truth"]["label"], (ln["answer"] or {}).get("label")) for ln in lines if ln["model"] == model]
        m = sc.metrics_from_confusion(sc.confusion(pairs))
        m["errors"] = sum(1 for ln in lines if ln["model"] == model and ln["error"])
        out[model] = m
    return out


def print_metrics(ms: dict[str, dict[str, Any]]) -> None:
    for model, m in ms.items():
        print(f"{model:9s} n={m['n']:4d} TP={m['tp']} FP={m['fp']} FN={m['fn']} TN={m['tn']} null={m['null']} "
              f"errors={m['errors']} · recall_damaged={m['recall_damaged']:.3f} "
              f"precision_damaged={m['precision_damaged']:.3f} f1_damaged={m['f1_damaged']:.3f}")
    if {"baseline", "trained"} <= set(ms):
        d = ms["trained"]["f1_damaged"] - ms["baseline"]["f1_damaged"]
        print(f"f1_damaged trained - baseline = {d:+.3f} (NFR-05 needs >= +0.050)")


# ------------------------------------------------------------------------------------------------
# Fake vLLM for --dry-run (OpenAI shape · X-Upstream · X-Request-Id · logprobs with bytes)
# ------------------------------------------------------------------------------------------------
def start_fake_server() -> tuple[str, Any]:
    import hashlib
    import uuid
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n))
            name = self.headers.get("X-Item-Name", "")
            h = int(hashlib.sha256((body["model"] + name).encode()).hexdigest()[:4], 16)
            if h % 50 == 0:
                content = "not json"
            else:
                label = "damaged" if h % 2 else "undamaged"
                content = sc.target_text(label, sc.SUMMARY_TEMPLATES[label][h % 4])
            pieces, i = [], 0
            while i < len(content):  # 3-char "tokens", label value split in two
                pieces.append(content[i:i + 3])
                i += 3
            lp = [{"token": t, "logprob": -0.01 * (k % 7), "bytes": list(t.encode()),
                   "top_logprobs": [{"token": t, "logprob": -0.01 * (k % 7)}]} for k, t in enumerate(pieces)]
            data = {"id": "chatcmpl-x", "object": "chat.completion", "model": body["model"],
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                                 "logprobs": {"content": lp}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 90, "completion_tokens": len(pieces),
                              "total_tokens": 90 + len(pieces)}}
            raw = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Request-Id", uuid.uuid4().hex)
            self.send_header("X-Upstream", "127.0.0.1:800" + ("1" if h % 3 else "2"))
            self.end_headers()
            self.wfile.write(raw)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}", srv


# ------------------------------------------------------------------------------------------------
# Main
# ------------------------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    a = parse_args(argv)
    if a.recompute:
        print_metrics(metrics_of(sc.read_jsonl(a.recompute)))
        return 0
    srv = None
    if a.dry_run:
        if not Path(a.data_dir, "val.jsonl").exists():
            import prepare

            prepare.main(["--dry-run", "--data-dir", a.data_dir,
                          "--results-dir", str(Path(a.out).parent)])
        a.base_url, srv = start_fake_server()
        a.api_key = a.api_key or "dry-run-key"
    models = [m.strip() for m in a.models.split(",") if m.strip()]
    if set(models) - set(MODEL_NAMES):
        raise SystemExit(f"--models must be from {list(MODEL_NAMES)}")
    if not a.api_key:
        print("warning: no API key ($AI_API_KEY) — NGINX will answer 401", file=sys.stderr)

    system, user = sc.load_prompt(a.prompt)
    rows = sc.read_jsonl(Path(a.data_dir) / "val.jsonl")
    for r in rows:
        r["image_path"] = str(Path(a.data_dir) / r["image"])
    if a.limit:
        rows = rows[:a.limit]
    elif len(rows) != sc.N_VAL:
        raise SystemExit(f"val.jsonl has {len(rows)} rows, expected {sc.N_VAL}")

    if not a.dry_run:
        sc.require_gateway(a.base_url, a.api_key, [MODEL_NAMES[m] for m in models])
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    lines: list[dict[str, Any]] = []
    t0 = time.time()
    with open(out, "a" if a.append else "w", encoding="utf-8", newline="\n") as fh:
        for model in models:  # Baseline round first, then the trained model (same prompt / image size)
            done = 0

            def work(row, model=model):
                nonlocal done
                ln = call_once(a, system, user, row, model)
                with lock:
                    fh.write(json.dumps(ln, ensure_ascii=False) + "\n")
                    fh.flush()
                    lines.append(ln)
                    done += 1
                    if done % 50 == 0 or done == len(rows):
                        errs = sum(1 for x in lines if x["model"] == model and x["error"])
                        print(f"[{model}] {done}/{len(rows)} · errors {errs} · {time.time() - t0:.0f}s", flush=True)

            with ThreadPoolExecutor(max_workers=a.concurrency) as pool:
                list(pool.map(work, rows))
    if srv is not None:
        srv.shutdown()
    print(f"wrote {len(lines)} lines -> {out}")
    print_metrics(metrics_of(lines))
    if a.dry_run:
        bad = [ln for ln in lines if set(ln) != {"tag", "id", "model", "request_id", "x_upstream", "t_send",
                                                   "t_recv", "status", "raw", "answer", "truth", "error"}]
        okp = [ln for ln in lines if ln["answer"] and not (0 <= ln["answer"]["p_pct"] <= 100)]
        if bad or okp or len(lines) != len(rows) * len(models):
            raise SystemExit("VAL_EVAL DRY-RUN FAILED (schema)")
        print("VAL_EVAL DRY-RUN PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
