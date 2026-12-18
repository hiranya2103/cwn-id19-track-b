"""Shared constants and helpers for StormEye training / evaluation (problem 6 · track B).

Used by ``prepare.py`` · ``train_lora.py`` · ``val_eval.py`` (and importable from ``ai/eval`` /
``ai/loadgen`` with ``sys.path.insert(0, "<app>/ai/train")``). Standard library only at import time;
Pillow is imported lazily inside the image helpers.

The ``answer`` conversion follows DESIGN.md §3 exactly (same rule as ``web/lib``):
  1. ``json.loads(content)`` must give an object with ``label`` in {damaged, undamaged} and a string ``summary_th``
  2. find the character span of the ``label`` value inside ``content`` and sum the logprob of every token that
     overlaps that span (token offsets come from concatenating the tokens in order)
  3. ``conf_pct = floor(exp(sum) * 100)`` · ``p_pct = conf_pct`` (damaged) or ``100 - conf_pct`` (undamaged) ·
     ``summary_len`` = Unicode code points of ``summary_th.strip()``
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import os
import random
import re
from pathlib import Path
from typing import Any, Iterable

# ------------------------------------------------------------------------------------------------
# Constants of this problem (DESIGN.md §7 · REQUIREMENTS FR-18 NFR-11 · problem file §2 §3)
# ------------------------------------------------------------------------------------------------
TAG = os.environ.get("STUDENT_TAG", "hw-19b-w4rzne")
SEED = 2356276125  # int(sha256(NONCE)[:8], 16) of this problem's nonce
BASE_MODEL = "Qwen/Qwen3-VL-2B-Instruct"
ADAPTER_NAME = "stormeye"  # vLLM --lora-modules stormeye=<adapter> · Baseline = model "base"
DATASET_ID = "jonathan-roberts1/Satellite-Images-of-Hurricane-Damage"
DATASET_SPLIT = "train"

LABELS = ("damaged", "undamaged")  # dataset column `label`: 0 = damaged/flooded · 1 = undamaged
LABEL_IDS = {name: i for i, name in enumerate(LABELS)}
POSITIVE = "damaged"

# 1-based ordinal of an image *within its label*, in file order
TRAIN_ORDINALS = (401, 2400)  # inclusive -> 2,000 per label = 4,000
VAL_ORDINALS = (2401, 2650)  # inclusive -> 250 per label = 500
N_TRAIN, N_VAL = 4000, 500
# forbidden for training / checkpoint selection / prompt tuning: ordinal 1-400 and >= 2651

IMAGE_SIZE = 256  # 128x128 -> 256x256 bicubic (same for train · val · hidden eval · serving)
MAX_TOKENS = 128
TEMPERATURE = 0

HERE = Path(__file__).resolve().parent
PROMPT_MD = HERE / "prompt.md"
HOME_HW = Path(os.environ.get("HW_HOME", str(Path.home() / "hw")))
RESULTS_TRAIN = HOME_HW / "results" / "train"
DATA_DIR = HOME_HW / "data" / "stormeye"

# Thai target summaries: 4 templates per label (DATA-CARD.md) · one is drawn per image with random.Random(SEED)
SUMMARY_TEMPLATES: dict[str, tuple[str, ...]] = {
    "damaged": (
        "พบอาคารที่เสียหายหรือถูกน้ำท่วมจากพายุในภาพนี้",
        "ภาพแสดงอาคารที่มีร่องรอยน้ำท่วมหรือความเสียหายหลังพายุ",
        "อาคารในภาพได้รับความเสียหายหรือมีน้ำท่วมล้อมรอบ",
        "มีสัญญาณความเสียหายหรือน้ำท่วมบริเวณอาคารในภาพดาวเทียมนี้",
    ),
    "undamaged": (
        "อาคารในภาพไม่พบร่องรอยความเสียหายหรือน้ำท่วม",
        "ภาพแสดงอาคารที่อยู่ในสภาพปกติหลังพายุและไม่มีน้ำท่วม",
        "ไม่พบความเสียหายหรือน้ำท่วมบริเวณอาคารในภาพนี้",
        "อาคารและพื้นที่โดยรอบในภาพดูปกติ ไม่มีสัญญาณความเสียหายจากพายุ",
    ),
}


# ------------------------------------------------------------------------------------------------
# Small utilities
# ------------------------------------------------------------------------------------------------
def utc_now() -> str:
    """UTC ISO-8601 with milliseconds, e.g. 2026-12-20T08:15:30.123Z."""
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | os.PathLike, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def round_half_up(num: int, den: int, places: int = 3) -> float:
    """num/den rounded half-up to `places` decimals using integer arithmetic (no float ties)."""
    if den == 0:
        return 0.0
    scale = 10 ** places
    q = (2 * num * scale + den) // (2 * den)
    return q / scale


def require_gateway(base_url: str, api_key: str, models: Iterable[str], tries: int = 4) -> None:
    """Stop before the first eval request when NGINX / key / vLLM / model is not right (GET /v1/models, no item sent).

    Every eval id may be sent once only, so a dead gateway would turn the whole set into errors for good.
    Several tries: least_conn spreads them over the upstreams, every one of them must answer.
    """
    import urllib.request

    req = urllib.request.Request(base_url.rstrip("/") + "/v1/models", headers={"Authorization": f"Bearer {api_key}"})
    for _ in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                served = {m.get("id") for m in json.loads(resp.read().decode("utf-8")).get("data", [])}
        except Exception as exc:  # noqa: BLE001
            raise SystemExit(f"gateway check failed at {base_url}/v1/models: {type(exc).__name__}: {exc} - "
                             "nothing was sent (start NGINX + vLLM, check the API key, then run again)") from None
        missing = set(models) - served
        if missing:
            raise SystemExit(f"gateway serves {sorted(served)} but {sorted(missing)} is missing - nothing was sent")


def write_json(path: str | os.PathLike, obj: Any) -> None:
    """Atomic JSON write (UTF-8 · LF · trailing newline)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def read_jsonl(path: str | os.PathLike) -> list[dict[str, Any]]:
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: str | os.PathLike, rows: Iterable[dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------------------------------------
# Prompt
# ------------------------------------------------------------------------------------------------
_SECTION_RE = re.compile(r"^##\s+(system|user)\s*$", re.MULTILINE)
_FENCE_RE = re.compile(r"```text\n(.*?)\n```", re.DOTALL)


def load_prompt(path: str | os.PathLike = PROMPT_MD) -> tuple[str, str]:
    """(system, user) = first ```text block under '## system' and '## user' of prompt.md."""
    text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    found: dict[str, str] = {}
    heads = list(_SECTION_RE.finditer(text))
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        block = _FENCE_RE.search(text, m.end(), end)
        if block and m.group(1) not in found:
            found[m.group(1)] = block.group(1).strip()
    if set(found) != {"system", "user"} or not all(found.values()):
        raise ValueError(f"{path}: need a ```text block under '## system' and '## user'")
    return found["system"], found["user"]


def prompt_sha256(system: str, user: str) -> str:
    return sha256_bytes((system + "\n" + user).encode("utf-8"))


def build_messages(system: str, user: str, image_url: str | None = None) -> list[dict[str, Any]]:
    """Chat messages. image_url=None -> HF chat-template form ({"type": "image"}), else OpenAI/vLLM form."""
    image_part: dict[str, Any] = (
        {"type": "image"} if image_url is None else {"type": "image_url", "image_url": {"url": image_url}})
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": [image_part, {"type": "text", "text": user}]},
    ]


def target_text(label: str, summary_th: str) -> str:
    """The exact assistant answer used as training target (keys in the required order)."""
    if label not in LABEL_IDS:
        raise ValueError(f"bad label {label!r}")
    return json.dumps({"label": label, "summary_th": summary_th.strip()}, ensure_ascii=False)


def pick_summaries(labels: list[str], seed: int = SEED) -> list[str]:
    """One template per row, drawn in row order with random.Random(seed) (deterministic)."""
    rng = random.Random(seed)
    return [SUMMARY_TEMPLATES[lab][rng.randrange(len(SUMMARY_TEMPLATES[lab]))] for lab in labels]


# ------------------------------------------------------------------------------------------------
# Images
# ------------------------------------------------------------------------------------------------
def load_image(path_or_bytes: Any, image_size: int = IMAGE_SIZE):
    """PIL RGB image resized to image_size x image_size (bicubic); image_size <= 0 keeps the original."""
    import io

    from PIL import Image

    if isinstance(path_or_bytes, (bytes, bytearray)):
        img = Image.open(io.BytesIO(path_or_bytes))
    else:
        img = Image.open(path_or_bytes)
    img = img.convert("RGB")
    if image_size and image_size > 0 and img.size != (image_size, image_size):
        img = img.resize((image_size, image_size), Image.BICUBIC)
    return img


def png_data_url(img) -> str:
    import base64
    import io

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


# ------------------------------------------------------------------------------------------------
# answer (DESIGN.md §3)
# ------------------------------------------------------------------------------------------------
_LABEL_VALUE_RE = re.compile(r'"label"\s*:\s*"((?:[^"\\]|\\.)*)"')


def label_value_span(content: str) -> tuple[int, int] | None:
    """Character span [start, end) of the label *value* (inside the quotes) in content."""
    m = _LABEL_VALUE_RE.search(content)
    return (m.start(1), m.end(1)) if m else None


def _token_char_spans(content: str, tokens: list[dict[str, Any]], upto: int
                      ) -> list[tuple[int, int]] | None:
    """Character spans of each logprob token inside content.

    First the DESIGN.md rule (concatenate token text in order); if that text does not line up with
    content up to char `upto` (e.g. a server that returns byte-tokens as "bytes:\\x.."), fall back to
    the OpenAI `bytes` field. Only the prefix up to the label value has to line up.
    """
    spans, pos = [], 0
    for t in tokens:
        s = str(t.get("token", ""))
        spans.append((pos, pos + len(s)))
        pos += len(s)
    joined = "".join(str(t.get("token", "")) for t in tokens)
    if joined[:upto] == content[:upto]:
        return spans
    if tokens and all(isinstance(t.get("bytes"), list) for t in tokens):
        raw = content.encode("utf-8")
        cat = b"".join(bytes(t["bytes"]) for t in tokens)
        upto_b = len(content[:upto].encode("utf-8"))
        if cat[:upto_b] == raw[:upto_b]:
            bspans, bpos = [], 0
            for t in tokens:
                n = len(t["bytes"])
                bspans.append((bpos, bpos + n))
                bpos += n

            def to_char(b: int) -> int:
                return len(raw[:b].decode("utf-8", errors="ignore"))

            return [(to_char(s), to_char(e)) for s, e in bspans]
    return None


def parse_answer(content: Any, logprobs_content: list[dict[str, Any]] | None = None
                 ) -> tuple[dict[str, Any] | None, list[dict[str, Any]], str | None]:
    """content (+ OpenAI logprobs.content) -> (answer | None, label-token logprobs, error | None)."""
    if not isinstance(content, str):
        return None, [], "content is not a string"
    try:
        obj = json.loads(content)
    except (ValueError, TypeError) as exc:
        return None, [], f"JSON parse failed: {exc}"[:200]
    if not isinstance(obj, dict):
        return None, [], "JSON is not an object"
    label = obj.get("label")
    summary = obj.get("summary_th")
    if label not in LABEL_IDS:
        return None, [], f"label not in {list(LABELS)}: {label!r}"[:200]
    if not isinstance(summary, str):
        return None, [], "summary_th is not a string"
    span = label_value_span(content)
    toks = list(logprobs_content or [])
    if span is None:
        return None, [], "label value span not found"
    if not toks:
        return None, [], "no logprobs in response"
    spans = _token_char_spans(content, toks, span[1])
    if spans is None:
        return None, [], "logprob tokens do not line up with content"
    picked = [t for t, (s, e) in zip(toks, spans) if s < span[1] and e > span[0]]
    if not picked:
        return None, [], "no token overlaps the label value"
    total = sum(float(t.get("logprob", 0.0)) for t in picked)
    conf_pct = max(0, min(100, math.floor(math.exp(total) * 100)))
    p_pct = conf_pct if label == "damaged" else 100 - conf_pct
    answer = {"label": label, "p_pct": int(p_pct), "summary_len": len(summary.strip())}
    raw_lp = [{"token": str(t.get("token", "")), "logprob": float(t.get("logprob", 0.0))} for t in picked]
    return answer, raw_lp, None


def parse_label_only(content: str) -> str | None:
    """Label of a generated answer under the same JSON rule as parse_answer (no logprobs needed)."""
    try:
        obj = json.loads(content)
    except (ValueError, TypeError):
        return None
    if not isinstance(obj, dict) or obj.get("label") not in LABEL_IDS or not isinstance(obj.get("summary_th"), str):
        return None
    return obj["label"]


def truth_of(label: str, summary_th: str) -> dict[str, Any]:
    """Ground truth in the same shape as `answer` (p_pct 100 = damaged, 0 = undamaged)."""
    return {"label": label, "p_pct": 100 if label == "damaged" else 0, "summary_len": len(summary_th.strip())}


# ------------------------------------------------------------------------------------------------
# Metric (problem file §6) · positive class = damaged · answer None counts as wrong
# ------------------------------------------------------------------------------------------------
def confusion(pairs: Iterable[tuple[str, str | None]]) -> dict[str, int]:
    """pairs of (truth_label, predicted_label or None)."""
    c = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "null": 0}
    for truth, pred in pairs:
        if pred is None:
            c["null"] += 1
            pred = "undamaged" if truth == "damaged" else "damaged"  # wrong by definition
        if truth == "damaged":
            c["tp" if pred == "damaged" else "fn"] += 1
        else:
            c["fp" if pred == "damaged" else "tn"] += 1
    return c


def metrics_from_confusion(c: dict[str, int]) -> dict[str, Any]:
    tp, fp, fn = c["tp"], c["fp"], c["fn"]
    return {
        **c,
        "n": c["tp"] + c["fp"] + c["fn"] + c["tn"],
        "recall_damaged": round_half_up(tp, tp + fn),
        "precision_damaged": round_half_up(tp, tp + fp),
        "f1_damaged": round_half_up(2 * tp, 2 * tp + fp + fn),
    }
