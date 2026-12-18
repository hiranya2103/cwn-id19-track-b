# StormEye · prompt (ชุดเดียว: Baseline · โมเดลที่เทรน · Serving benchmark)

ไฟล์นี้คือ prompt ชุดเดียวที่ใช้ทุกที่: เทรน (`ai/train/train_lora.py`) · validation (`ai/train/val_eval.py`) ·
ชุดวัดผลลับ (`ai/eval/`) · `loadgen` · Dispatcher ของเว็บ (`web/lib/prompt.ts` ต้องตรงกับข้อความในบล็อกด้านล่างทุกตัวอักษร)
· `prepare.py` คัดลอกไฟล์นี้ไปเป็น `results/train/prompt.md`

ข้อความจริงคือเนื้อหาในบล็อก ```` ```text ```` แรกใต้หัวข้อ `## system` และ `## user` (ไม่รวมบรรทัด ``` · ไม่มีช่องว่างหัวท้าย)

## system

```text
You are StormEye, an assistant at a disaster relief center. You look at one post-hurricane satellite image of buildings and report whether the buildings are damaged or flooded. Reply with exactly one JSON object and nothing else.
```

## user

```text
Classify this satellite image. Use "damaged" if any building is damaged or surrounded by flood water, otherwise "undamaged". Reply with JSON only, keys in this order: {"label": "damaged" or "undamaged", "summary_th": "one short Thai sentence describing the buildings"}
```

## รูปแบบข้อความที่ส่งให้โมเดล

```json
{"model": "stormeye หรือ base",
 "messages": [
   {"role": "system", "content": "<system>"},
   {"role": "user", "content": [
     {"type": "image_url", "image_url": {"url": "data:image/png;base64,<ภาพ>"}},
     {"type": "text", "text": "<user>"}]}],
 "temperature": 0, "max_tokens": 128, "logprobs": true, "top_logprobs": 1, "stream": false}
```

- ภาพมาก่อนข้อความใน `content` ของ `user` (ตอนเทรนใช้ลำดับเดียวกัน: `{"type": "image"}` แล้วตามด้วย `{"type": "text"}`)
- `image_size` = **256**: สคริปต์วัดผลและตอนเทรนขยายภาพ 128 × 128 เป็น 256 × 256 (Pillow `BICUBIC` · RGB) แล้วเข้ารหัส PNG
  ภาพขนาดอื่นก็ถูกตัวประมวลผลภาพของ Qwen3-VL ขยายให้มีอย่างน้อย 256 × 256 พิกเซลอยู่แล้ว (`min_pixels` 65,536)
- คำตอบที่คาดหวัง (JSON 1 ก้อน ช่องเรียงตามนี้): `{"label": "damaged", "summary_th": "..."}` · `label` ∈ `damaged` `undamaged`
- `answer`: `JSON.parse(content)` → `label` ถูกค่า และ `summary_th` เป็นข้อความ → `conf_pct` = ⌊exp(ผลรวม logprob ของ token ที่ทับค่า `label`) × 100⌋
  → `p_pct` = `conf_pct` (damaged) หรือ 100 − `conf_pct` (undamaged) · `summary_len` = จำนวน code point หลังตัดช่องว่างหัวท้าย
  (Python: `ai/train/stormeye_common.py` → `parse_answer`)
