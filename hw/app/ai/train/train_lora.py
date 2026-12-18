#!/usr/bin/env python3
"""StormEye · LoRA fine-tuning of Qwen/Qwen3-VL-2B-Instruct (satellite image -> {"label", "summary_th"}).

Same arguments on 2 GPUs (DDP) and 1 GPU (fallback) — only the launcher changes, the effective batch,
the sample order of every optimizer step, the LR schedule and the number of steps stay identical:

    echo train > ~/hw/PHASE
    torchrun --standalone --nproc_per_node 2 ai/train/train_lora.py      # 2 GPUs (DDP, NCCL)
    python ai/train/train_lora.py                                         # 1 GPU fallback
    python ai/train/train_lora.py --resume                                # continue after a crash (epoch granularity)
    # CPU smoke test: tiny offline random Qwen3-VL + synthetic data, a few steps, writes every result file
    python ai/train/train_lora.py --dry-run
    torchrun --nproc_per_node 2 ai/train/train_lora.py --dry-run          # 2 CPU processes (gloo DDP)

Input  : <data-dir>/train.jsonl · val.jsonl · images/ from prepare.py · prompt from ai/train/prompt.md
Output (written *while running* into <results-dir> = ~/hw/results/train):
  train-config.json  tag · base_model · method · seed · epochs · batch_size · learning_rate · image_size ·
                     lora_rank · gpus · selected_checkpoint (+ extra knobs) — rewritten after every epoch
  train-log.csv      1 row per optimizer step: tag,ts_utc,step,epoch,train_loss,lr,gpu_mem_mb
  val-log.csv        1 row per epoch:          tag,ts_utc,epoch,step,val_loss,val_metric (= f1_damaged)
  curves.png         train loss per step + val loss per epoch · val f1_damaged per epoch (refreshed per epoch)
  weights/adapter/   LoRA adapter of the selected epoch (vLLM: --lora-modules stormeye=<this dir>)
  weights/adapter.tar.gz   Release asset (folder adapter/)
  model-card.json    tag · base_model · train_seconds · best_epoch · files [{name, sha256, bytes}]
                     (weights/ + model-card.json follow the current selection after every epoch, final at the end)
Work dir (~/hw/work/train): epoch-N/adapter for every epoch · last/ (resume state) · val generations per epoch.

Checkpoint selection uses the validation set only: highest val f1_damaged, then lowest val_loss, then earliest.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import os
import random
import shutil
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stormeye_common as sc  # noqa: E402

LOG = logging.getLogger("train_lora")
LORA_MODULES = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]  # LM only
TRAIN_LOG_HEADER = ["tag", "ts_utc", "step", "epoch", "train_loss", "lr", "gpu_mem_mb"]
VAL_LOG_HEADER = ["tag", "ts_utc", "epoch", "step", "val_loss", "val_metric"]
IM_END = "<|im_end|>"


# ================================================================================================
# Arguments
# ================================================================================================
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_argument_group("paths")
    g.add_argument("--model", default=sc.BASE_MODEL, help="HF id or local path of the base VLM")
    g.add_argument("--tiny", action="store_true",
                   help="use a tiny offline random Qwen3-VL instead of --model (default with --dry-run)")
    g.add_argument("--data-dir", help=f"prepare.py output (default {sc.DATA_DIR})")
    g.add_argument("--results-dir", help=f"result files (default {sc.RESULTS_TRAIN})")
    g.add_argument("--work-dir", help="epoch checkpoints / resume state (default ~/hw/work/train)")
    g.add_argument("--prompt", default=str(sc.PROMPT_MD))

    g = p.add_argument_group("training (identical meaning on 1 or 2 GPUs)")
    g.add_argument("--epochs", type=int, default=3)
    g.add_argument("--max-steps", type=int, default=0, help=">0 caps the total number of optimizer steps")
    g.add_argument("--max-minutes", type=float, default=40.0,
                   help="stop after the step that crosses this wall time (phase `train` must stay <= 60 min)")
    g.add_argument("--global-batch-size", type=int, default=16, help="effective batch per optimizer step")
    g.add_argument("--per-device-batch-size", type=int, default=8)
    g.add_argument("--learning-rate", type=float, default=1e-4)
    g.add_argument("--weight-decay", type=float, default=0.0)
    g.add_argument("--warmup-steps", type=int, default=20, help="linear warmup in optimizer steps "
                   "(transformers 5: warmup_steps, never warmup_ratio)")
    g.add_argument("--lr-scheduler", choices=["cosine", "linear", "constant"], default="cosine")
    g.add_argument("--max-grad-norm", type=float, default=1.0)
    g.add_argument("--image-size", type=int, default=sc.IMAGE_SIZE, help="square resize before the processor")
    g.add_argument("--seed", type=int, default=sc.SEED)
    g.add_argument("--precision", choices=["auto", "bf16", "fp32"], default="auto")
    g.add_argument("--attn-implementation", default="sdpa")
    g.add_argument("--no-gradient-checkpointing", dest="gradient_checkpointing", action="store_false")
    g.add_argument("--num-workers", type=int, default=4, help="dataloader workers per process")
    g.add_argument("--train-limit", type=int, default=0, help="use only N train rows (balanced; 0 = all)")
    g.add_argument("--resume", action="store_true", help="continue from <work-dir>/last")

    g = p.add_argument_group("LoRA")
    g.add_argument("--lora-r", type=int, default=16)
    g.add_argument("--lora-alpha", type=int, default=32)
    g.add_argument("--lora-dropout", type=float, default=0.05)

    g = p.add_argument_group("validation (every epoch)")
    g.add_argument("--val-batch-size", type=int, default=25, help="per process, generation + loss")
    g.add_argument("--val-max-new-tokens", type=int, default=sc.MAX_TOKENS)
    g.add_argument("--val-limit", type=int, default=0, help="use only N val rows (balanced; 0 = all 500)")

    g = p.add_argument_group("smoke test")
    g.add_argument("--dry-run", action="store_true",
                   help="CPU · tiny model · synthetic data (prepare.py --dry-run) · 2 epochs x 2 steps")
    a = p.parse_args(argv)

    if a.dry_run:
        root = Path(os.environ.get("TMPDIR", "/tmp")) / "stormeye-dryrun"
        a.data_dir = a.data_dir or str(root / "data")
        a.results_dir = a.results_dir or str(root / "results" / "train")
        a.work_dir = a.work_dir or str(root / "work" / "train")
        if "--model" not in (argv if argv is not None else sys.argv):
            a.tiny = True
        a.epochs = 2 if a.epochs == 3 else a.epochs
        a.global_batch_size = 4 if a.global_batch_size == 16 else a.global_batch_size
        a.per_device_batch_size = 2 if a.per_device_batch_size == 8 else a.per_device_batch_size
        a.train_limit = a.train_limit or 8
        a.val_limit = a.val_limit or 6
        a.val_batch_size = 3 if a.val_batch_size == 25 else a.val_batch_size
        a.val_max_new_tokens = 12 if a.val_max_new_tokens == sc.MAX_TOKENS else a.val_max_new_tokens
        a.warmup_steps = 1 if a.warmup_steps == 20 else a.warmup_steps
        a.image_size = 64 if a.image_size == sc.IMAGE_SIZE else a.image_size
        a.precision = "fp32"
        a.num_workers = 0
        a.max_minutes = 10.0
    a.data_dir = a.data_dir or str(sc.DATA_DIR)
    a.results_dir = a.results_dir or str(sc.RESULTS_TRAIN)
    a.work_dir = a.work_dir or str(sc.HOME_HW / "work" / "train")
    if a.warmup_steps < 0:
        p.error("--warmup-steps must be >= 0")
    return a


# ================================================================================================
# Distributed helpers
# ================================================================================================
class Dist:
    def __init__(self) -> None:
        import torch

        self.world = int(os.environ.get("WORLD_SIZE", 1))
        self.rank = int(os.environ.get("RANK", 0))
        self.local_rank = int(os.environ.get("LOCAL_RANK", 0))
        self.cuda = torch.cuda.is_available() and os.environ.get("STORMEYE_FORCE_CPU") != "1"
        self.device = torch.device(f"cuda:{self.local_rank}" if self.cuda else "cpu")
        if self.cuda:
            torch.cuda.set_device(self.device)
        if self.world > 1:
            import torch.distributed as dist

            dist.init_process_group(backend="nccl" if self.cuda else "gloo")

    @property
    def main(self) -> bool:
        return self.rank == 0

    def barrier(self) -> None:
        if self.world > 1:
            import torch.distributed as dist

            dist.barrier()

    def all_sum(self, values: list[float]) -> list[float]:
        import torch

        t = torch.tensor(values, dtype=torch.float64, device=self.device)
        if self.world > 1:
            import torch.distributed as dist

            dist.all_reduce(t, op=dist.ReduceOp.SUM)
        return t.tolist()

    def all_max(self, value: float) -> float:
        import torch

        t = torch.tensor([value], dtype=torch.float64, device=self.device)
        if self.world > 1:
            import torch.distributed as dist

            dist.all_reduce(t, op=dist.ReduceOp.MAX)
        return float(t.item())

    def close(self) -> None:
        if self.world > 1:
            import torch.distributed as dist

            dist.destroy_process_group()


def grad_accum_steps(global_bs: int, per_device_bs: int, world: int) -> int:
    per_step = per_device_bs * world
    if global_bs < per_step or global_bs % per_step:
        raise SystemExit(f"--global-batch-size {global_bs} must be a multiple of per-device {per_device_bs} x "
                         f"{world} process(es) = {per_step} (16 = 8 x 2 GPUs or 8 x 2 accum on 1 GPU)")
    return global_bs // per_step


# ================================================================================================
# Data
# ================================================================================================
def balanced_subset(rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if not limit or limit >= len(rows):
        return rows
    by = {lab: [r for r in rows if r["label"] == lab] for lab in sc.LABELS}
    out = []
    for i in range(limit):
        lab = sc.LABELS[i % 2]
        k = i // 2
        if k < len(by[lab]):
            out.append(by[lab][k])
    return sorted(out, key=lambda r: r["id"])


def load_rows(data_dir: Path, name: str, limit: int) -> list[dict[str, Any]]:
    path = data_dir / f"{name}.jsonl"
    if not path.exists():
        raise SystemExit(f"{path} not found — run ai/train/prepare.py first")
    rows = sc.read_jsonl(path)
    for r in rows:
        r["image_path"] = str(data_dir / r["image"])
        if "target" not in r:
            r["target"] = sc.target_text(r["label"], r["summary_th"])
    return balanced_subset(rows, limit)


class Collator:
    """rows -> processor batch; loss only on the answer JSON + <|im_end|> (right padding)."""

    def __init__(self, processor, prompt_text: str, image_size: int):
        self.processor = processor
        self.tok = processor.tokenizer
        self.prompt_text = prompt_text
        self.image_size = image_size

    def __call__(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        import torch

        images = [sc.load_image(r["image_path"], self.image_size) for r in rows]
        suffixes = [r["target"] + IM_END for r in rows]
        enc = self.processor(text=[self.prompt_text + s for s in suffixes], images=images,
                             padding=True, return_tensors="pt")
        labels = enc["input_ids"].clone()
        labels[enc["attention_mask"] == 0] = -100
        for i, s in enumerate(suffixes):
            ids = self.tok(s, add_special_tokens=False)["input_ids"]
            length = int(enc["attention_mask"][i].sum())
            start = length - len(ids)
            if start <= 0 or enc["input_ids"][i, start:length].tolist() != ids:
                start = self.processor(text=[self.prompt_text], images=[images[i]],
                                       return_tensors="pt")["input_ids"].shape[1]
            labels[i, :start] = -100
        if not torch.any(labels != -100):
            raise ValueError("batch has no supervised tokens")
        enc["labels"] = labels
        return dict(enc)


class StepBatches:
    """Map-style dataset whose item k is the k-th micro-batch of this rank for one epoch."""

    def __init__(self, rows, micro: list[list[int]], collate):
        self.rows, self.micro, self.collate = rows, micro, collate

    def __len__(self) -> int:
        return len(self.micro)

    def __getitem__(self, k: int):
        return self.collate([self.rows[i] for i in self.micro[k]])


def epoch_plan(n_rows: int, epoch: int, seed: int, global_bs: int, per_dev: int, world: int, rank: int
               ) -> list[list[int]]:
    """Micro-batches of this rank for `epoch` (0-based). Global batch k = order[k*G:(k+1)*G] for any world size."""
    order = list(range(n_rows))
    random.Random(seed + epoch).shuffle(order)
    steps = n_rows // global_bs  # drop the remainder so every rank runs the same number of steps
    per_rank = global_bs // world
    micro = []
    for k in range(steps):
        chunk = order[k * global_bs:(k + 1) * global_bs][rank * per_rank:(rank + 1) * per_rank]
        micro.extend(chunk[j:j + per_dev] for j in range(0, per_rank, per_dev))
    return micro


# ================================================================================================
# Model
# ================================================================================================
def resolve_dtype(precision: str, cuda: bool):
    import torch

    if precision == "fp32" or not cuda:
        return torch.float32
    if precision == "bf16" or torch.cuda.is_bf16_supported():
        return torch.bfloat16
    return torch.float16


def load_processor(path: str, padding_side: str):
    from transformers import AutoProcessor

    proc = AutoProcessor.from_pretrained(path)
    proc.tokenizer.padding_side = padding_side
    if proc.tokenizer.pad_token is None:
        proc.tokenizer.pad_token = proc.tokenizer.eos_token
    return proc


def load_model(path: str, dtype, attn: str):
    from transformers import AutoModelForImageTextToText

    model = AutoModelForImageTextToText.from_pretrained(path, dtype=dtype, attn_implementation=attn)
    for cfg in (model.config, getattr(model.config, "text_config", None)):
        if cfg is not None:
            cfg.use_cache = False
    return model


def enable_checkpointing(model) -> None:
    """Non-reentrant activation checkpointing (transformers 5 name, older name as fallback)."""
    if hasattr(model, "activation_checkpointing_enable"):
        model.activation_checkpointing_enable(activation_checkpointing_kwargs={"use_reentrant": False})
    else:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()


def add_lora(model, a: argparse.Namespace):
    from peft import LoraConfig, get_peft_model

    if a.gradient_checkpointing:
        enable_checkpointing(model)
    cfg = LoraConfig(r=a.lora_r, lora_alpha=a.lora_alpha, lora_dropout=a.lora_dropout,
                     target_modules=LORA_MODULES, bias="none", task_type="CAUSAL_LM")
    model = get_peft_model(model, cfg)
    bad = [n for n, p in model.named_parameters() if p.requires_grad and ("visual" in n or "vision" in n)]
    if bad:
        raise SystemExit(f"LoRA touched the vision tower: {bad[:3]}")
    return model


def build_tiny_qwen3vl(out_dir: Path, seed: int) -> Path:
    """~1M-parameter random Qwen3-VL with a byte-level tokenizer, built fully offline (dry-run only)."""
    import torch
    from tokenizers import Tokenizer, decoders, models, pre_tokenizers
    from transformers import (PreTrainedTokenizerFast, Qwen2VLImageProcessor, Qwen3VLConfig,
                              Qwen3VLForConditionalGeneration, Qwen3VLProcessor)

    if (out_dir / "config.json").exists() and (out_dir / "tokenizer.json").exists():
        return out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    specials = ["<|endoftext|>", "<|im_start|>", "<|im_end|>", "<|vision_start|>", "<|vision_end|>",
                "<|image_pad|>", "<|video_pad|>"]
    template = (
        "{% for message in messages %}<|im_start|>{{ message['role'] }}\n"
        "{% if message['content'] is string %}{{ message['content'] }}"
        "{% else %}{% for c in message['content'] %}"
        "{% if c['type'] == 'image' or c['type'] == 'image_url' %}<|vision_start|><|image_pad|><|vision_end|>"
        "{% elif c['type'] == 'text' %}{{ c['text'] }}{% endif %}{% endfor %}{% endif %}<|im_end|>\n"
        "{% endfor %}{% if add_generation_prompt %}<|im_start|>assistant\n{% endif %}")
    # alphabet() is a set -> sort it, or token ids change with PYTHONHASHSEED (1-GPU vs 2-GPU dry-runs differ)
    vocab = {ch: i for i, ch in enumerate(sorted(pre_tokenizers.ByteLevel.alphabet()))}
    tk = Tokenizer(models.BPE(vocab=vocab, merges=[]))
    tk.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False, use_regex=True)
    tk.decoder = decoders.ByteLevel()
    tokenizer = PreTrainedTokenizerFast(tokenizer_object=tk, eos_token="<|im_end|>", pad_token="<|endoftext|>",
                                        chat_template=template)
    tokenizer.add_special_tokens({"additional_special_tokens": specials[1:]})
    ids = {t: tokenizer.convert_tokens_to_ids(t) for t in specials}

    image_processor = Qwen2VLImageProcessor(patch_size=16, merge_size=2, temporal_patch_size=2,
                                            min_pixels=32 * 32, max_pixels=128 * 128,
                                            image_mean=[0.5] * 3, image_std=[0.5] * 3)
    extra: dict[str, Any] = {}
    try:
        from transformers import Qwen3VLVideoProcessor

        extra["video_processor"] = Qwen3VLVideoProcessor(patch_size=16, merge_size=2, temporal_patch_size=2)
    except ImportError:  # pragma: no cover
        pass
    processor = Qwen3VLProcessor(image_processor=image_processor, tokenizer=tokenizer,
                                 chat_template=template, **extra)
    torch.manual_seed(seed % (2 ** 31))
    config = Qwen3VLConfig(
        text_config=dict(vocab_size=len(tokenizer), hidden_size=64, intermediate_size=128, num_hidden_layers=2,
                         num_attention_heads=4, num_key_value_heads=2, head_dim=16, max_position_embeddings=4096,
                         rope_parameters={"rope_type": "default", "rope_theta": 10000.0,
                                          "mrope_section": [2, 3, 3], "mrope_interleaved": True},
                         rope_scaling={"rope_type": "default", "mrope_section": [2, 3, 3],
                                       "mrope_interleaved": True},
                         bos_token_id=ids["<|endoftext|>"], eos_token_id=ids["<|im_end|>"],
                         pad_token_id=ids["<|endoftext|>"], tie_word_embeddings=True),
        vision_config=dict(depth=2, hidden_size=32, intermediate_size=64, num_heads=2, in_channels=3,
                           patch_size=16, spatial_merge_size=2, temporal_patch_size=2, out_hidden_size=64,
                           num_position_embeddings=64, deepstack_visual_indexes=[0]),
        image_token_id=ids["<|image_pad|>"], video_token_id=ids["<|video_pad|>"],
        vision_start_token_id=ids["<|vision_start|>"], vision_end_token_id=ids["<|vision_end|>"],
        tie_word_embeddings=True,
    )
    model = Qwen3VLForConditionalGeneration(config)
    model.generation_config.eos_token_id = ids["<|im_end|>"]
    model.generation_config.pad_token_id = ids["<|endoftext|>"]
    model.save_pretrained(out_dir)
    processor.save_pretrained(out_dir)
    return out_dir


# ================================================================================================
# Result files
# ================================================================================================
class CsvLog:
    """Append-only CSV with header; every row is flushed + fsync'd so the recorder sees it live."""

    def __init__(self, path: Path, header: list[str], fresh: bool):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        if fresh or not path.exists():
            with open(path, "w", newline="", encoding="utf-8") as fh:
                csv.writer(fh, lineterminator="\n").writerow(header)

    def write(self, row: list[Any]) -> None:
        with open(self.path, "a", newline="", encoding="utf-8") as fh:
            csv.writer(fh, lineterminator="\n").writerow(row)
            fh.flush()
            os.fsync(fh.fileno())


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def plot_curves(results: Path, n_val: int) -> None:
    """curves.png: left = loss (train per step, moving average, val per epoch) · right = val f1_damaged."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tr, va = read_csv(results / "train-log.csv"), read_csv(results / "val-log.csv")
    if not tr:
        return
    ink, ink2, grid, surface = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
    blue, blue_light, orange = "#2a78d6", "#9ec5f4", "#eb6834"
    xs = [int(r["step"]) for r in tr]
    ys = [float(r["train_loss"]) for r in tr]
    w = max(1, min(25, len(ys) // 10 or 1))
    smooth = [sum(ys[max(0, i - w + 1):i + 1]) / len(ys[max(0, i - w + 1):i + 1]) for i in range(len(ys))]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1.6, 1]})
    fig.patch.set_facecolor(surface)
    for ax in (ax1, ax2):
        ax.set_facecolor(surface)
        ax.grid(color=grid, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(ink2)
        ax.tick_params(colors=ink2, labelsize=9)

    ax1.plot(xs, ys, color=blue_light, linewidth=1.0, label="train loss (each optimizer step)")
    ax1.plot(xs, smooth, color=blue, linewidth=2.0, label=f"train loss ({w}-step moving average)")
    if va:
        vx = [int(r["step"]) for r in va]
        vy = [float(r["val_loss"]) for r in va]
        ax1.plot(vx, vy, color=orange, linewidth=2.0, marker="o", markersize=8,
                 markeredgecolor=surface, markeredgewidth=2, label="validation loss (each epoch)")
        ax1.annotate(f"{vy[-1]:.3f}", (vx[-1], vy[-1]), textcoords="offset points", xytext=(0, 10),
                     ha="center", color=ink, fontsize=9)
    ax1.set_xlabel("optimizer step", color=ink2)
    ax1.set_ylabel("cross-entropy (answer tokens)", color=ink2)
    ax1.set_ylim(bottom=0)
    ax1.set_title("Loss", loc="left", color=ink, fontsize=11)
    ax1.legend(frameon=False, fontsize=9, labelcolor=ink2)

    if va:
        ex = [float(r["epoch"]) for r in va]
        f1 = [float(r["val_metric"]) for r in va]
        ax2.plot(ex, f1, color=blue, linewidth=2.0, marker="o", markersize=8,
                 markeredgecolor=surface, markeredgewidth=2)
        for x, y in zip(ex, f1):
            ax2.annotate(f"{y:.3f}", (x, y), textcoords="offset points", xytext=(0, 10), ha="center",
                         color=ink, fontsize=9)
        ax2.set_xticks(ex)
    ax2.axhline(0.820, color=ink2, linewidth=1.0, linestyle=(0, (4, 3)))
    ax2.text(0.02, 0.820, " target 0.820", transform=ax2.get_yaxis_transform(), va="bottom", ha="left",
             color=ink2, fontsize=8)
    ax2.set_ylim(0, 1.05)
    ax2.set_xlabel("epoch", color=ink2)
    ax2.set_ylabel("f1_damaged", color=ink2)
    ax2.set_title(f"Validation f1_damaged ({n_val:,} images)", loc="left", color=ink, fontsize=11)
    fig.suptitle(f"StormEye · Qwen3-VL-2B + LoRA · {sc.TAG}", x=0.01, ha="left", color=ink, fontsize=12)
    fig.tight_layout()
    tmp = results / "curves.png.tmp.png"
    fig.savefig(tmp, dpi=110, facecolor=surface)
    plt.close(fig)
    os.replace(tmp, results / "curves.png")


def write_train_config(results: Path, a: argparse.Namespace, world: int, accum: int, n_train: int, n_val: int,
                       prompt_sha: str, selected: str | None, steps_per_epoch: int, status: str) -> None:
    cfg = {
        "tag": sc.TAG,
        "base_model": a.model_id,
        "method": "lora",
        "seed": a.seed,
        "epochs": a.epochs,
        "batch_size": a.global_batch_size,
        "learning_rate": a.learning_rate,
        "image_size": a.image_size,
        "lora_rank": a.lora_r,
        "gpus": world if a.device_type == "cuda" else 0,
        "selected_checkpoint": selected,
        # extra knobs (informational)
        "lora_alpha": a.lora_alpha,
        "lora_dropout": a.lora_dropout,
        "lora_target_modules": LORA_MODULES,
        "per_device_batch_size": a.per_device_batch_size,
        "gradient_accumulation_steps": accum,
        "processes": world,
        "warmup_steps": a.warmup_steps,
        "lr_scheduler": a.lr_scheduler,
        "weight_decay": a.weight_decay,
        "max_grad_norm": a.max_grad_norm,
        "precision": a.dtype_name,
        "max_steps": a.max_steps,
        "max_minutes": a.max_minutes,
        "steps_per_epoch": steps_per_epoch,
        "train_images": n_train,
        "val_images": n_val,
        "val_metric": "f1_damaged (greedy generation, answer rule of DESIGN.md §3, null = wrong)",
        "selection_rule": "max val f1_damaged, then min val_loss, then earliest epoch (validation only)",
        "max_tokens": sc.MAX_TOKENS,
        "prompt_sha256": prompt_sha,
        "adapter_name": sc.ADAPTER_NAME,
        "dry_run": bool(a.dry_run),
        "status": status,
    }
    sc.write_json(results / "train-config.json", cfg)


def tar_adapter(adapter_dir: Path, out: Path) -> None:
    """Deterministic tar.gz of the adapter folder (sorted entries, fixed mtime/owner)."""
    import gzip

    tmp = out.with_name(out.name + ".tmp")
    with open(tmp, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as gz, \
            tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path in [adapter_dir, *sorted(adapter_dir.rglob("*"))]:
            info = tar.gettarinfo(str(path), arcname=str(Path("adapter") / path.relative_to(adapter_dir)))
            info.mtime, info.uid, info.gid, info.uname, info.gname = 0, 0, 0, "", ""
            if path.is_file():
                with open(path, "rb") as fh:
                    tar.addfile(info, fh)
            else:
                tar.addfile(info)
    os.replace(tmp, out)


# ================================================================================================
# Validation
# ================================================================================================
def validate(model, rows, collate, gen_proc, gen_prompt: str, a, dist_: Dist, epoch: int, work: Path
             ) -> tuple[float, float, dict[str, Any]]:
    """(val_loss token-weighted, f1_damaged, metrics) over all val rows, sharded across processes."""
    import torch

    net = model.module if hasattr(model, "module") else model
    net.eval()
    shard = rows[dist_.rank::dist_.world]
    loss_sum, tok_sum = 0.0, 0.0
    conf = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "null": 0}
    gens = []
    with torch.no_grad():
        for s in range(0, len(shard), a.val_batch_size):
            chunk = shard[s:s + a.val_batch_size]
            batch = {k: v.to(dist_.device) for k, v in collate(chunk).items()}
            k = float((batch["labels"][:, 1:] != -100).sum())
            out = net(**batch)
            loss_sum += float(out.loss) * k
            tok_sum += k

            images = [sc.load_image(r["image_path"], a.image_size) for r in chunk]
            enc = gen_proc(text=[gen_prompt] * len(chunk), images=images, padding=True, return_tensors="pt")
            enc = {kk: vv.to(dist_.device) for kk, vv in enc.items()}
            ids = net.generate(**enc, max_new_tokens=a.val_max_new_tokens, do_sample=False, use_cache=True,
                               temperature=None, top_p=None, top_k=None,
                               pad_token_id=gen_proc.tokenizer.pad_token_id)
            texts = gen_proc.batch_decode(ids[:, enc["input_ids"].shape[1]:], skip_special_tokens=True)
            for r, t in zip(chunk, texts):
                pred = sc.parse_label_only(t)
                c = sc.confusion([(r["label"], pred)])
                for key in conf:
                    conf[key] += c[key]
                gens.append({"id": r["id"], "truth": r["label"], "pred": pred, "text": t})
    sc.write_jsonl(work / f"val-gen-epoch{epoch}-rank{dist_.rank}.jsonl", gens)
    keys = ["tp", "fp", "fn", "tn", "null"]
    tot = dist_.all_sum([loss_sum, tok_sum] + [float(conf[k]) for k in keys])
    val_loss = tot[0] / max(tot[1], 1.0)
    m = sc.metrics_from_confusion({k: int(round(v)) for k, v in zip(keys, tot[2:])})
    net.train()
    return val_loss, m["f1_damaged"], m


# ================================================================================================
# Main
# ================================================================================================
def lr_at(step: int, total: int, a: argparse.Namespace) -> float:
    """LR multiplier for optimizer step `step` (0-based) — warmup_steps then cosine/linear/constant."""
    if a.warmup_steps and step < a.warmup_steps:
        return (step + 1) / a.warmup_steps
    if a.lr_scheduler == "constant":
        return 1.0
    progress = (step - a.warmup_steps) / max(1, total - a.warmup_steps)
    progress = min(max(progress, 0.0), 1.0)
    if a.lr_scheduler == "linear":
        return max(0.0, 1.0 - progress)
    return 0.5 * (1.0 + math.cos(math.pi * progress))


def select_best(val_rows: list[dict[str, str]]) -> dict[str, str] | None:
    """Every validated checkpoint (incl. a partial last epoch after --max-minutes) competes on validation only."""
    if not val_rows:
        return None
    return sorted(val_rows, key=lambda r: (-float(r["val_metric"]), float(r["val_loss"]), float(r["epoch"])))[0]


def export_selected(results: Path, work: Path, a: argparse.Namespace, train_seconds: float,
                    exported: str | None) -> tuple[dict[str, str], str]:
    """Copy the selected epoch's adapter to <results>/weights/adapter (+ adapter.tar.gz) and write model-card.json.

    Called after every epoch so ~/hw/results/train is complete while training runs (a crash or the time budget
    still leaves a usable adapter); the copy + tar are redone only when the selection changes.
    """
    best = select_best(read_csv(results / "val-log.csv"))
    if best is None:
        raise SystemExit("no validation row -> nothing to select")
    sel = f"epoch-{best['epoch']}"
    weights = results / "weights"
    weights.mkdir(parents=True, exist_ok=True)
    dst, tgz = weights / "adapter", weights / "adapter.tar.gz"
    if sel != exported or not dst.exists() or not tgz.exists():
        tmp = weights / "adapter.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(work / sel / "adapter", tmp)
        shutil.rmtree(dst, ignore_errors=True)
        os.replace(tmp, dst)
        tar_adapter(dst, tgz)
    best_epoch = float(best["epoch"])
    sc.write_json(results / "model-card.json", {
        "tag": sc.TAG,
        "base_model": a.model_id,
        "train_seconds": round(train_seconds, 1),
        "best_epoch": int(best_epoch) if best_epoch.is_integer() else best_epoch,
        "files": [{"name": tgz.name, "sha256": sc.sha256_file(tgz), "bytes": tgz.stat().st_size}],
    })
    return best, sel


def main(argv: list[str] | None = None) -> int:
    a = parse_args(argv)
    dist_ = Dist()
    logging.basicConfig(level=logging.INFO if dist_.main else logging.WARNING,
                        format=f"%(asctime)s [rank{dist_.rank}] %(message)s")
    import torch
    from transformers import set_seed

    set_seed(a.seed)
    accum = grad_accum_steps(a.global_batch_size, a.per_device_batch_size, dist_.world)
    dtype = resolve_dtype(a.precision, dist_.cuda)
    a.dtype_name = str(dtype).replace("torch.", "")
    a.device_type = "cuda" if dist_.cuda else "cpu"
    results, work, data = Path(a.results_dir), Path(a.work_dir), Path(a.data_dir)
    system, user = sc.load_prompt(a.prompt)
    prompt_sha = sc.prompt_sha256(system, user)

    # ---- data + model prepared by rank 0 first (dry-run builds synthetic data and the tiny model)
    if dist_.main:
        results.mkdir(parents=True, exist_ok=True)
        work.mkdir(parents=True, exist_ok=True)
        if a.dry_run and not (data / "train.jsonl").exists():
            import prepare

            prepare.main(["--dry-run", "--data-dir", str(data), "--results-dir", str(results)])
        if a.tiny:
            build_tiny_qwen3vl(work.parent / "tiny-qwen3vl", seed=a.seed)
    dist_.barrier()
    model_path = str(work.parent / "tiny-qwen3vl") if a.tiny else a.model
    a.model_id = "tiny-random-qwen3-vl (dry-run)" if a.tiny else a.model

    train_rows = load_rows(data, "train", a.train_limit)
    val_rows = load_rows(data, "val", a.val_limit)
    if not a.dry_run and (len(train_rows) != sc.N_TRAIN or len(val_rows) != sc.N_VAL) and not (
            a.train_limit or a.val_limit):
        raise SystemExit(f"expected {sc.N_TRAIN}/{sc.N_VAL} rows, got {len(train_rows)}/{len(val_rows)}")

    proc = load_processor(model_path, "right")
    gen_proc = load_processor(model_path, "left")
    prompt_text = proc.apply_chat_template(sc.build_messages(system, user), tokenize=False,
                                           add_generation_prompt=True)
    collate = Collator(proc, prompt_text, a.image_size)

    model = load_model(model_path, dtype, a.attn_implementation)
    start_epoch, step, elapsed_before = 0, 0, 0.0
    last = work / "last"
    if a.resume and (last / "state.json").exists():
        from peft import PeftModel

        if a.gradient_checkpointing:
            enable_checkpointing(model)
        model = PeftModel.from_pretrained(model, str(last / "adapter"), is_trainable=True)
        st = json.loads((last / "state.json").read_text(encoding="utf-8"))
        start_epoch, step, elapsed_before = st["epoch"], st["step"], st["elapsed_s"]
    else:
        a.resume = False
        model = add_lora(model, a)
    model.to(dist_.device)
    n_total = sum(p.numel() for p in model.parameters())
    n_train = sum(p.numel() for p in model.parameters() if p.requires_grad)

    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=a.learning_rate, weight_decay=a.weight_decay)
    if a.resume and (last / "optim.pt").exists():
        opt.load_state_dict(torch.load(last / "optim.pt", map_location=dist_.device, weights_only=False))
    if dist_.world > 1:
        from torch.nn.parallel import DistributedDataParallel as DDP

        model = DDP(model, device_ids=[dist_.local_rank] if dist_.cuda else None,
                    find_unused_parameters=False)

    steps_per_epoch = len(train_rows) // a.global_batch_size
    if steps_per_epoch < 1:
        raise SystemExit(f"{len(train_rows)} train rows < one global batch of {a.global_batch_size}")
    total_steps = steps_per_epoch * a.epochs
    if a.max_steps > 0:
        total_steps = min(total_steps, a.max_steps)

    train_log = val_log = None
    if dist_.main:
        train_log = CsvLog(results / "train-log.csv", TRAIN_LOG_HEADER, fresh=not a.resume)
        val_log = CsvLog(results / "val-log.csv", VAL_LOG_HEADER, fresh=not a.resume)
        write_train_config(results, a, dist_.world, accum, len(train_rows), len(val_rows), prompt_sha, None,
                           steps_per_epoch, "running")
        LOG.info("base=%s dtype=%s device=%s processes=%d per-device=%d accum=%d -> global batch %d",
                 a.model_id, a.dtype_name, a.device_type, dist_.world, a.per_device_batch_size, accum,
                 a.global_batch_size)
        LOG.info("train=%d val=%d · %d steps/epoch · %d optimizer steps · warmup_steps=%d · lr=%g · LoRA r=%d "
                 "(trainable %s of %s params = %.3f%%)", len(train_rows), len(val_rows), steps_per_epoch,
                 total_steps, a.warmup_steps, a.learning_rate, a.lora_r, f"{n_train:,}", f"{n_total:,}",
                 100 * n_train / max(n_total, 1))

    t0 = time.time() - elapsed_before
    model.train()
    stop = False
    exported: str | None = None  # checkpoint currently copied to <results>/weights
    epoch = start_epoch
    for epoch in range(start_epoch, a.epochs):
        if stop or step >= total_steps:
            break
        micro = epoch_plan(len(train_rows), epoch, a.seed, a.global_batch_size, a.per_device_batch_size,
                           dist_.world, dist_.rank)
        # skip steps already done in this epoch (only with --max-steps resumes; epochs resume at a boundary)
        done_in_epoch = step - epoch * steps_per_epoch
        micro = micro[max(0, done_in_epoch) * accum:]
        loader = torch.utils.data.DataLoader(StepBatches(train_rows, micro, collate), batch_size=None,
                                             shuffle=False, num_workers=a.num_workers,
                                             pin_memory=dist_.cuda,
                                             persistent_workers=False)
        it = iter(loader)
        for _ in range(len(micro) // accum):
            batches = [next(it) for _ in range(accum)]
            ntok = [float((b["labels"][:, 1:] != -100).sum()) for b in batches]
            step_tokens = dist_.all_sum([sum(ntok)])[0]  # global supervised tokens of this optimizer step
            lr = a.learning_rate * lr_at(step, total_steps, a)
            for g in opt.param_groups:
                g["lr"] = lr
            if dist_.cuda:
                torch.cuda.reset_peak_memory_stats(dist_.device)
            loss_sum = 0.0
            for j, (b, k) in enumerate(zip(batches, ntok)):
                b = {kk: vv.to(dist_.device, non_blocking=True) for kk, vv in b.items()}
                sync_ctx = model.no_sync() if (dist_.world > 1 and j < accum - 1) else _null()
                with sync_ctx:
                    out = model(**b)
                    # DDP averages gradients over processes -> scale by world to get a global token mean
                    (out.loss * (k * dist_.world / step_tokens)).backward()
                loss_sum += float(out.loss.detach()) * k
            if a.max_grad_norm > 0:
                torch.nn.utils.clip_grad_norm_(params, a.max_grad_norm)
            opt.step()
            opt.zero_grad(set_to_none=True)
            step += 1
            g_loss = dist_.all_sum([loss_sum])[0] / max(step_tokens, 1.0)
            mem = torch.cuda.max_memory_allocated(dist_.device) / 2 ** 20 if dist_.cuda else 0.0
            mem = dist_.all_max(mem)
            if dist_.main:
                train_log.write([sc.TAG, sc.utc_now(), step, f"{step / steps_per_epoch:.4f}", f"{g_loss:.6f}",
                                 f"{lr:.6e}", int(round(mem))])
                if step % 10 == 0 or step == 1:
                    el = time.time() - t0
                    LOG.info("epoch %d step %d/%d loss %.4f lr %.2e mem %d MB · %.1f min (eta %.1f min)",
                             epoch + 1, step, total_steps, g_loss, lr, mem, el / 60,
                             el / step * (total_steps - step) / 60 if step else 0)
            over_time = (time.time() - t0) / 60 > a.max_minutes
            if dist_.all_max(1.0 if over_time else 0.0) > 0:
                LOG.warning("time budget --max-minutes %.1f reached at step %d: stopping", a.max_minutes, step)
                stop = True
                break
            if step >= total_steps:
                break
        del it, loader

        # ---- end of epoch (or early stop): validation + checkpoint
        ep_value = round(step / steps_per_epoch, 4)
        ep_label = int(ep_value) if float(ep_value).is_integer() else ep_value
        val_loss, f1, m = validate(model, val_rows, collate, gen_proc, prompt_text, a, dist_, epoch + 1, work)
        if dist_.main:
            val_log.write([sc.TAG, sc.utc_now(), ep_label, step, f"{val_loss:.6f}", f"{f1:.3f}"])
            LOG.info("VAL epoch %s step %d: val_loss %.4f f1_damaged %.3f (tp %d fp %d fn %d tn %d null %d)",
                     ep_label, step, val_loss, f1, m["tp"], m["fp"], m["fn"], m["tn"], m["null"])
            net = model.module if hasattr(model, "module") else model
            ep_dir = work / f"epoch-{ep_label}"
            shutil.rmtree(ep_dir, ignore_errors=True)
            net.save_pretrained(str(ep_dir / "adapter"))
            tmp = work / "last.tmp"
            shutil.rmtree(tmp, ignore_errors=True)
            net.save_pretrained(str(tmp / "adapter"))
            torch.save(opt.state_dict(), tmp / "optim.pt")
            sc.write_json(tmp / "state.json", {"epoch": epoch + 1, "step": step, "elapsed_s": time.time() - t0})
            shutil.rmtree(last, ignore_errors=True)
            os.replace(tmp, last)
            _, exported = export_selected(results, work, a, time.time() - t0, exported)
            write_train_config(results, a, dist_.world, accum, len(train_rows), len(val_rows), prompt_sha,
                               exported, steps_per_epoch, "running")
            plot_curves(results, len(val_rows))
        dist_.barrier()

    train_seconds = time.time() - t0
    # ---- final export of the selected adapter (rank 0)
    if dist_.main:
        best, sel = export_selected(results, work, a, train_seconds, exported)
        write_train_config(results, a, dist_.world, accum, len(train_rows), len(val_rows), prompt_sha, sel,
                           steps_per_epoch, "done")
        plot_curves(results, len(val_rows))
        dst, tgz = results / "weights" / "adapter", results / "weights" / "adapter.tar.gz"
        LOG.info("selected %s (val f1_damaged %s · val_loss %s) -> %s · adapter.tar.gz %d bytes · %.1f min",
                 sel, best["val_metric"], best["val_loss"], dst, tgz.stat().st_size, train_seconds / 60)
        if a.dry_run:
            smoke_reload(model_path, dst, dtype, gen_proc, prompt_text, val_rows[0], a)
            check_outputs(results)
    dist_.barrier()
    dist_.close()
    return 0


class _null:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def smoke_reload(model_path: str, adapter: Path, dtype, gen_proc, prompt_text: str, row, a) -> None:
    """Dry-run only: reload base + exported adapter from disk and generate once."""
    import torch
    from peft import PeftModel

    base = load_model(model_path, dtype, a.attn_implementation)
    net = PeftModel.from_pretrained(base, str(adapter)).eval()
    enc = gen_proc(text=[prompt_text], images=[sc.load_image(row["image_path"], a.image_size)],
                   return_tensors="pt")
    with torch.no_grad():
        ids = net.generate(**enc, max_new_tokens=8, do_sample=False, temperature=None, top_p=None, top_k=None,
                           pad_token_id=gen_proc.tokenizer.pad_token_id)
    text = gen_proc.batch_decode(ids[:, enc["input_ids"].shape[1]:], skip_special_tokens=True)[0]
    LOG.info("dry-run: adapter reloaded from %s and generated %r (random weights -> noise)", adapter, text[:40])


def check_outputs(results: Path) -> None:
    """Dry-run only: every result file exists and follows the README schema."""
    problems = []
    tr = read_csv(results / "train-log.csv")
    va = read_csv(results / "val-log.csv")
    if not tr or list(tr[0].keys()) != TRAIN_LOG_HEADER:
        problems.append("train-log.csv header/rows")
    if [int(r["step"]) for r in tr] != list(range(1, len(tr) + 1)):
        problems.append("train-log.csv: steps not 1..N")
    if not va or list(va[0].keys()) != VAL_LOG_HEADER:
        problems.append("val-log.csv header/rows")
    if any(r["tag"] != sc.TAG for r in tr + va):
        problems.append("tag column")
    cfg = json.loads((results / "train-config.json").read_text(encoding="utf-8"))
    need = ["tag", "base_model", "method", "seed", "epochs", "batch_size", "learning_rate", "image_size",
            "lora_rank", "gpus", "selected_checkpoint"]
    if [k for k in need if k not in cfg] or cfg["seed"] != sc.SEED or not cfg["selected_checkpoint"]:
        problems.append("train-config.json keys/seed/selected_checkpoint")
    card = json.loads((results / "model-card.json").read_text(encoding="utf-8"))
    if [k for k in ("tag", "base_model", "train_seconds", "best_epoch", "files") if k not in card]:
        problems.append("model-card.json keys")
    for f in card.get("files", []):
        p = results / "weights" / f["name"]
        if not p.exists() or sc.sha256_file(p) != f["sha256"] or p.stat().st_size != f["bytes"]:
            problems.append(f"model-card.json file {f['name']}")
    for name in ("curves.png", "weights/adapter/adapter_config.json", "weights/adapter/adapter_model.safetensors"):
        if not (results / name).exists():
            problems.append(f"missing {name}")
    if problems:
        raise SystemExit("DRY-RUN SCHEMA CHECK FAILED: " + "; ".join(problems))
    LOG.info("DRY-RUN PASSED: %d optimizer steps · %d val-log rows · files in %s: train-config.json train-log.csv "
             "val-log.csv curves.png model-card.json weights/adapter{,.tar.gz}", len(tr), len(va), results)


if __name__ == "__main__":
    sys.exit(main())
