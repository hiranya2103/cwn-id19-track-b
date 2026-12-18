#!/usr/bin/env python3
"""StormEye data preparation (phase `setup`): split · images · target summaries · split.json · prompt.md.

Rule (problem file §2): number the images *per label* in file order (first image of each label = 1).
  train      = ordinal 401-2,400 of each label  -> 4,000 images
  validation = ordinal 2,401-2,650 of each label ->   500 images
  ordinal 1-400 and >= 2,651 are never decoded, written or used (only the `label` column is read
  to compute ordinals).

id = 0-based row index in the HF split `train`, zero-padded to 5 digits (e.g. "00412") -> split.json can be
recomputed from the rule alone. sha256 = sha256 of the image file bytes exactly as stored in the dataset.

Usage (rented machine, `echo setup > ~/hw/PHASE` first):
    HF_TOKEN=... python ai/train/prepare.py                       # -> ~/hw/data/stormeye + ~/hw/results/train
    python ai/train/prepare.py --dry-run                          # offline synthetic 10,000-row dataset (CPU, seconds)
    python ai/train/prepare.py --check                            # re-verify split.json against the data dir

Outputs
  <data-dir>/images/<id>.jpg · <data-dir>/train.jsonl · <data-dir>/val.jsonl
      row = {id, row, label, label_id, ordinal, image, sha256, summary_th, target}
  <results-dir>/split.json   {"train": [{"id", "sha256"}] x 4000, "val": [{"id", "sha256"}] x 500, ...metadata}
  <results-dir>/prompt.md    copy of ai/train/prompt.md (the single prompt used everywhere)
"""

from __future__ import annotations

import argparse
import io
import os
import random
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stormeye_common as sc  # noqa: E402

ID_RULE = ("id = 0-based row index in HF split 'train' (zero-padded 5 digits); ordinal = 1-based position "
           "within its label in file order; train = ordinal 401-2400, val = ordinal 2401-2650 of each label")


# ------------------------------------------------------------------------------------------------
# Split rule (pure, testable)
# ------------------------------------------------------------------------------------------------
def ordinals_by_label(labels: list[int]) -> list[int]:
    """1-based ordinal of every row within its own label, in file order."""
    seen: dict[int, int] = {}
    out = []
    for lab in labels:
        seen[lab] = seen.get(lab, 0) + 1
        out.append(seen[lab])
    return out


def select_rows(labels: list[int]) -> tuple[list[int], list[int]]:
    """(train_rows, val_rows) as sorted 0-based row indices."""
    ords = ordinals_by_label(labels)
    lo_t, hi_t = sc.TRAIN_ORDINALS
    lo_v, hi_v = sc.VAL_ORDINALS
    train = [i for i, o in enumerate(ords) if lo_t <= o <= hi_t]
    val = [i for i, o in enumerate(ords) if lo_v <= o <= hi_v]
    return train, val


def verify_split(labels: list[int], train: list[int], val: list[int]) -> dict[str, Any]:
    """Raise SystemExit on any violation; return a small report."""
    ords = ordinals_by_label(labels)
    exp_train, exp_val = select_rows(labels)
    errors = []
    if sorted(train) != exp_train:
        errors.append("train rows differ from the ordinal rule")
    if sorted(val) != exp_val:
        errors.append("val rows differ from the ordinal rule")
    if set(train) & set(val):
        errors.append("train and val overlap")
    forbidden = [i for i in set(train) | set(val)
                 if not (sc.TRAIN_ORDINALS[0] <= ords[i] <= sc.VAL_ORDINALS[1])]
    if forbidden:
        errors.append(f"{len(forbidden)} rows with forbidden ordinal (1-400 or >= 2651)")
    if len(train) != sc.N_TRAIN or len(val) != sc.N_VAL:
        errors.append(f"sizes train={len(train)} val={len(val)} (need {sc.N_TRAIN}/{sc.N_VAL})")
    per = {}
    for name, rows in (("train", train), ("val", val)):
        for lab in range(len(sc.LABELS)):
            per[f"{name}_{sc.LABELS[lab]}"] = sum(1 for i in rows if labels[i] == lab)
    for lab in sc.LABELS:
        if per[f"train_{lab}"] != sc.N_TRAIN // 2 or per[f"val_{lab}"] != sc.N_VAL // 2:
            errors.append(f"label {lab}: train={per[f'train_{lab}']} val={per[f'val_{lab}']}")
    if errors:
        raise SystemExit("SPLIT CHECK FAILED: " + "; ".join(errors))
    rng = {name: (min(ords[i] for i in rows), max(ords[i] for i in rows)) for name, rows in
           (("train", train), ("val", val))}
    return {"rows_total": len(labels), "train": len(train), "val": len(val), "per_label": per,
            "ordinal_range": rng, "forbidden_used": 0, "overlap": 0}


def make_id(row: int) -> str:
    return f"{row:05d}"


# ------------------------------------------------------------------------------------------------
# Sources
# ------------------------------------------------------------------------------------------------
class HFSource:
    """The real dataset. Images stay undecoded (bytes) and only selected rows are ever read."""

    def __init__(self, token: str | None):
        import datasets

        self.ds = datasets.load_dataset(sc.DATASET_ID, split=sc.DATASET_SPLIT, token=token or None)
        img_col = "image" if "image" in self.ds.column_names else next(
            c for c, f in self.ds.features.items() if type(f).__name__ == "Image")
        self.img_col = img_col
        self.ds = self.ds.cast_column(img_col, datasets.Image(decode=False))
        names = getattr(self.ds.features["label"], "names", None)
        print(f"dataset {sc.DATASET_ID}: {len(self.ds)} rows · label names {names} "
              f"(problem file: 0 -> damaged/flooded, 1 -> undamaged)")
        self.labels = [int(x) for x in self.ds["label"]]

    def image_bytes(self, row: int) -> bytes:
        rec = self.ds[row][self.img_col]
        if rec.get("bytes"):
            return bytes(rec["bytes"])
        if rec.get("path") and os.path.exists(rec["path"]):
            return Path(rec["path"]).read_bytes()
        raise SystemExit(f"row {row}: image has neither bytes nor a readable path")


class SyntheticSource:
    """--dry-run: 10,000 rows, labels interleaved at random, tiny JPGs made only for selected rows."""

    def __init__(self, seed: int, n: int = 10000):
        rng = random.Random(seed)
        labels = [0] * (n // 2) + [1] * (n - n // 2)
        rng.shuffle(labels)
        self.labels = labels
        self.seed = seed

    def image_bytes(self, row: int) -> bytes:
        from PIL import Image, ImageDraw

        rng = random.Random(self.seed * 31 + row)
        damaged = self.labels[row] == 0
        base = (70, 90, 140) if damaged else (90, 120, 80)  # flood-blue vs vegetation-green
        img = Image.new("RGB", (128, 128), tuple(min(255, c + rng.randint(-15, 15)) for c in base))
        d = ImageDraw.Draw(img)
        for _ in range(rng.randint(2, 5)):  # "buildings"
            x, y = rng.randint(0, 100), rng.randint(0, 100)
            d.rectangle([x, y, x + rng.randint(10, 26), y + rng.randint(10, 26)],
                        fill=(200, 200, 195) if not damaged else (150, 130, 120))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        return buf.getvalue()


# ------------------------------------------------------------------------------------------------
# Main
# ------------------------------------------------------------------------------------------------
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-dir", help=f"images + jsonl (default {sc.DATA_DIR})")
    p.add_argument("--results-dir", help=f"split.json + prompt.md (default {sc.RESULTS_TRAIN})")
    p.add_argument("--prompt", default=str(sc.PROMPT_MD))
    p.add_argument("--seed", type=int, default=sc.SEED)
    p.add_argument("--hf-token", default=os.environ.get("HF_TOKEN"), help="default: $HF_TOKEN")
    p.add_argument("--dry-run", action="store_true",
                   help="offline synthetic dataset; outputs default to <tmp>/stormeye-dryrun/")
    p.add_argument("--check", action="store_true", help="only re-verify split.json + jsonl in the given dirs")
    a = p.parse_args(argv)
    if a.dry_run:
        root = Path(tempfile.gettempdir()) / "stormeye-dryrun"
        a.data_dir = a.data_dir or str(root / "data")
        a.results_dir = a.results_dir or str(root / "results" / "train")
    a.data_dir = a.data_dir or str(sc.DATA_DIR)
    a.results_dir = a.results_dir or str(sc.RESULTS_TRAIN)
    return a


def check_existing(a: argparse.Namespace) -> int:
    split = __import__("json").loads(Path(a.results_dir, "split.json").read_text(encoding="utf-8"))
    data = Path(a.data_dir)
    for name, n in (("train", sc.N_TRAIN), ("val", sc.N_VAL)):
        rows = sc.read_jsonl(data / f"{name}.jsonl")
        ids = [r["id"] for r in rows]
        if len(split[name]) != n or len(rows) != n or len(set(ids)) != n:
            raise SystemExit(f"{name}: expected {n} unique rows")
        if [s["id"] for s in split[name]] != ids:
            raise SystemExit(f"{name}: ids in split.json differ from {name}.jsonl")
        bad = [r["id"] for r in rows if sc.sha256_file(data / r["image"]) != r["sha256"]]
        if bad:
            raise SystemExit(f"{name}: sha256 mismatch for {bad[:5]}")
        lo, hi = sc.TRAIN_ORDINALS if name == "train" else sc.VAL_ORDINALS
        if any(not (lo <= r["ordinal"] <= hi) for r in rows):
            raise SystemExit(f"{name}: ordinal outside {lo}-{hi}")
    print(f"CHECK OK: split.json {sc.N_TRAIN}/{sc.N_VAL} matches data in {data} (sha256 + ordinals)")
    return 0


def main(argv: list[str] | None = None) -> int:
    a = parse_args(argv)
    if a.check:
        return check_existing(a)
    system, user = sc.load_prompt(a.prompt)  # fail early on a malformed prompt.md

    src = SyntheticSource(a.seed) if a.dry_run else HFSource(a.hf_token)
    labels = src.labels
    if set(labels) - {0, 1}:
        raise SystemExit(f"unexpected label values {sorted(set(labels))}")
    train_rows, val_rows = select_rows(labels)
    report = verify_split(labels, train_rows, val_rows)
    ords = ordinals_by_label(labels)

    data = Path(a.data_dir)
    img_dir = data / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    selected = sorted(train_rows + val_rows)
    summaries = dict(zip(selected, sc.pick_summaries([sc.LABELS[labels[i]] for i in selected], a.seed)))

    out: dict[str, list[dict[str, Any]]] = {"train": [], "val": []}
    for name, rows in (("train", train_rows), ("val", val_rows)):
        for i in rows:  # only allowed ordinals are ever read
            blob = src.image_bytes(i)
            ext = ".png" if blob[:4] == b"\x89PNG" else ".jpg"
            rid = make_id(i)
            rel = f"images/{rid}{ext}"
            (data / rel).write_bytes(blob)
            lab = sc.LABELS[labels[i]]
            out[name].append({
                "id": rid, "row": i, "label": lab, "label_id": labels[i], "ordinal": ords[i], "image": rel,
                "sha256": sc.sha256_bytes(blob), "summary_th": summaries[i],
                "target": sc.target_text(lab, summaries[i]),
            })
        sc.write_jsonl(data / f"{name}.jsonl", out[name])

    res = Path(a.results_dir)
    res.mkdir(parents=True, exist_ok=True)
    split = {
        "tag": sc.TAG,
        "dataset": sc.DATASET_ID if not a.dry_run else "synthetic (dry-run)",
        "dataset_split": sc.DATASET_SPLIT,
        "id_rule": ID_RULE,
        "seed": a.seed,
        "train": [{"id": r["id"], "sha256": r["sha256"]} for r in out["train"]],
        "val": [{"id": r["id"], "sha256": r["sha256"]} for r in out["val"]],
    }
    sc.write_json(res / "split.json", split)
    if Path(a.prompt).resolve() != (res / "prompt.md").resolve():
        shutil.copyfile(a.prompt, res / "prompt.md")

    tmpl_use = {lab: [0] * 4 for lab in sc.LABELS}
    for r in out["train"]:
        tmpl_use[r["label"]][sc.SUMMARY_TEMPLATES[r["label"]].index(r["summary_th"])] += 1
    print(f"rows in dataset: {report['rows_total']} · per label: "
          f"{ {sc.LABELS[k]: labels.count(k) for k in (0, 1)} }")
    print(f"train {report['train']} · val {report['val']} · per label {report['per_label']}")
    print(f"ordinal ranges used: {report['ordinal_range']} · forbidden used: 0 · overlap: 0")
    print(f"summary template use (train): {tmpl_use}")
    print(f"prompt sha256: {sc.prompt_sha256(system, user)[:16]}")
    print(f"wrote {data}/train.jsonl val.jsonl images/ · {res}/split.json prompt.md")
    print("PREPARE OK" + (" (dry-run)" if a.dry_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
