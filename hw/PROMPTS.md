# Prompts · ข้อ 6 StormEye

พรอมต์ที่ใช้จริงทุกขั้น เรียงตามรหัสขั้นในเกณฑ์คะแนน · คำตอบของ AI แต่ละขั้นอยู่ใน [`results/answers/`](results/answers/)

| ขั้น | เครื่องมือ · โมเดล | วันที่ (Asia/Bangkok) | ไฟล์ที่ได้ |
|---|---|---|---|
| A1–A4 | Claude Code · Claude Opus 5.5 (เซสชันเดียว ผู้ใช้สั่ง ผู้ใช้ตรวจ) | 2026-12-16 | `docs/USER-STORIES.md` · `docs/REQUIREMENTS.md` · `docs/DESIGN.md` · `docs/TEST-DATA.md` · `docs/BUGS-SECRET.md` |
| B | agent-team · Claude Code (yolo) + Codex (cyolo) | 2026-12-16 ถึง 12-17 | `plan/` · `agent-team/` · `app/` |
| D1–D2 | Claude Code · Claude Opus 5.5 | 2026-12-18 | `test/CHARTERS.md` · `test/EXPLORATION.md` · `test/TEST-PLAN.md` |
| D3 | Codex (`cyolo2`) | 2026-12-18 | `test/PLAN-REVIEW.md` |
| D4 | Claude Code · Claude Opus 5.5 | 2026-12-18 ถึง 12-19 | `test/e2e/` · `test/TEST-REPORT.md` · `evidence/gif/` |
| D5 | Codex (`cyolo2`) | 2026-12-19 | `test/BUG-HUNT.md` |
| M · C · E | Claude Code · Claude Opus 5.5 | 2026-12-19 | `results/` · `DELIVERY.md` |

## A1–A4 · Requirement และ Design

**พรอมต์ของผู้ใช้**

```text
ลองอ่าน 05_Final_Homework_Slides.html และ 05_Final_Homework/README.md … สรุปให้ฉันว่าแท้จริงแล้วเขาต้องการอะไร …
บอกแพลนเป็น ticket ว่าจะทำอะไรก่อนหลัง
เริ่มเลย
```

**พรอมต์งานที่ Claude Code ใช้ทำระยะ A** (ticket T10–T13 ของแผน)

```text
อ่านบทสัมภาษณ์หัวข้อ 1.1 ของ problems/06_stormeye.md ทั้งหมด และโจทย์กลางหัวข้อ "กติกากลาง" "ข้อกำหนดของเว็บเพื่อการตรวจ"
"การวัด Serving" "รูปแบบล็อก NGINX" "schema ของ predictions.jsonl" และเกณฑ์คะแนน A1–A4 แล้วเขียน
1. docs/USER-STORIES.md: ≥ 15 เรื่อง · ผู้ใช้เป็น 1 ใน 3 บทบาท · Must/Should/Could ทุกเรื่อง ·
   อ้างบทพูดพร้อมลิงก์บรรทัดของไฟล์โจทย์ · เกณฑ์ยอมรับที่ทดสอบได้
2. docs/REQUIREMENTS.md: FR · BR ครบ G1–G12 และ R1–R4 (16 ข้อ) ทุกกติกาที่มีตัวเลขมีค่าขอบ 3 จุดตรงโจทย์ ·
   NFR ≥ 6 ข้อที่มีค่า SLO และเกณฑ์คุณภาพตัวเลขเดียวกับไฟล์โจทย์ · ตาราง User Story → Requirement
   ที่ทุกเรื่อง Must มี Requirement · ฟังก์ชันสถานะอ้างอิงที่ทดสอบกับตารางค่าขอบจริงแล้ว
3. docs/DESIGN.md: Mermaid 4 ภาพ (Architecture · ER · Sequence · State) · API contract Dispatcher ↔ NGINX
   ตามโค้ดอ้างอิงของบทเรียน · การออกแบบ Outbox/Dispatcher ของ G3 G4 G5 G6 · ข้อกำหนดของเว็บเพื่อการตรวจครบ 5 ส่วน
4. docs/TEST-DATA.md: ข้อมูลของค่าขอบทุกจุดของ R1–R4 และ G1–G12 พร้อมวิธีสร้างไฟล์ ·
   docs/BUGS-SECRET.md: BUG_MODE=1 ทำให้ 3 กติกา (จาก R1–R4 และ G3–G6) ผิดที่ค่าขอบ
ห้ามคัดลอกเนื้อหาหรือตัวเลขจากข้อตัวอย่าง (ใช้ดูรูปแบบได้) · ตรวจทุกตัวเลขในเอกสารด้วยสคริปต์ก่อนส่ง
```

## B · แผน 14 บล็อกและพรอมต์ของแต่ละบล็อก

**พรอมต์ของผู้ใช้**

```text
เริ่มเลย
แผนคุณไม่ได้ คุณต้องใช้ yolo เป็นบัญชีหลัก …
รันเลย
แต่ละ block ก็รายงานฉันเป็นระยะๆ
```

**พรอมต์งานที่ส่งให้แต่ละบล็อก** (`detail` และเกณฑ์เสร็จ `done` จาก [`plan/blocks.json`](plan/blocks.json))

### B01 · พอร์ตแกนเว็บจากข้อ A

```text
คัดลอก /workspace/plans/cwn19a/app ทั้งหมด (ยกเว้น node_modules .next ai/ dashboard/ test/fixtures/out) มาที่ app/ แล้วเปลี่ยน: ชื่อระบบ StormEye · สีหลัก #1d4ed8 · STUDENT_TAG hw-19b-w4rzne · .env.example ตาม DESIGN.md §6.1 (AI_MODEL=stormeye) · พอร์ต mock-ai-0=8001 mock-ai-1=8002 · log_format ป้าย hw-19b-w4rzne · migration เพิ่มคอลัมน์ items: short_side white_px total_px summary_th และลบคอลัมน์ที่เป็นของข้อ A · ป้ายหน่วยงาน U1 ชายฝั่ง U2 ตอนใน · ลบโค้ดที่เป็นของข้อ A (detect/answerFromRaw/a<cola>) ที่บล็อกอื่นจะเขียนแทน

เสร็จเมื่อ: docker compose config ผ่าน · web build ผ่าน · /api/health 200 · ไม่มีคำว่า CoolerCheck hw-19a หรือ 8101/8201 เหลือในโค้ด
```

### B02 · กติกา R1–R4 · p_pct จาก logprobs · ค่าจากภาพ · BUG_MODE

```text
web/lib/rules.ts: status(p_pct,S,W,P_px) ตาม REQUIREMENTS.md §2.2 · okRate/isRed เกณฑ์ 50.0 · ค่าคงที่ G · BUG_MODE ตาม BUGS-SECRET.md (R2@35 · R3 ≥ · G3 6) · web/lib/answer.ts แปลง choices[0].message.content + logprobs.content → answer {label,p_pct,summary_len} ตาม DESIGN.md §3 (รวม logprob ของ token ที่ทับช่วงค่า label · conf_pct = floor(exp(sum)*100)) · web/lib/image.ts ใช้ sharp คำนวณ S W P_px · ทดสอบหน่วยครบทุกแถวของ TEST-DATA.md §1 ทั้ง BUG_MODE=0/1

เสร็จเมื่อ: ชุดทดสอบหน่วยผ่านทุกค่าขอบเมื่อ BUG_MODE=0 · ผิดตรง 3 จุดตาม BUGS-SECRET.md เมื่อ BUG_MODE=1 · answer.ts คำนวณ p_pct ถูกจากตัวอย่าง logprobs
```

### B03 · mock-ai แบบ vLLM + nginx โหมดจำลอง

```text
แทน mock-ai ของข้อ A ด้วย FastAPI POST /v1/chat/completions ตาม DESIGN.md §6.3 (stream true/false · logprobs ของค่า label เป็น token เดียว logprob = ln(min(conf+0.5,100)/100) · usage.completion_tokens · อ่านชื่อไฟล์จาก header X-Item-Name · p<p_pct> ชื่ออื่น p10 · poison/fail2 ตัวนับร่วมบน volume · MOCK_DELAY_MS) · nginx.conf.template: upstream 8001/8002 · proxy_buffering off · proxy_http_version 1.1 · max_fails=1 fail_timeout=30s · proxy_next_upstream error timeout non_idempotent · ตรวจ Bearer key

เสร็จเมื่อ: ผ่าน nginx: p72.png ได้ label damaged และ p_pct 72 เมื่อแปลงด้วย answer.ts · stream ได้ chunk และ [DONE] · poison 500 · fail2 สำเร็จครั้งที่ 3 · ไม่มี key → 401
```

### B04 · รับชุดคำนวณภาพ + Dispatcher เรียก chat completions

```text
POST /api/batches เก็บ S W P_px จาก image.ts ตอนรับ (G1–G3 G6 คงเดิม) · Dispatcher ส่ง POST /v1/chat/completions (base64 data URL · prompt จาก web/lib/prompt.ts ชุดเดียวกับ ai/train/prompt.md · temperature 0 · max_tokens 128 · logprobs true · top_logprobs 1 · header X-Item-Name) · แปลงไม่ได้หรือ label ผิด = ล้มเหลวตาม G5 · บันทึก raw (text logprobs completion_tokens) answer summary_th status · GET /api/batches/[id] คืนจำนวนต่อสถานะ + 3 อันดับ p_pct DESC seq ASC

เสร็จเมื่อ: ชุด p10 p45 p72 p90 ได้สถานะ OK WARN ALERT ALERT · ภาพเมฆ 61 แถวได้ INVALID · fail2 attempts 3 · poison ERROR · /api/batches/[id] คืน top3 ถูกลำดับ
```

### B05 · หน้า results · batches/[id] · submit

```text
ปรับ /results คอลัมน์ตาม DESIGN.md §6.6 (label · p_pct · summary_th) · หน้า /batches/[id] มี data-testid batch-summary (แถวจำนวนต่อสถานะ data-status data-count · 3 อันดับ data-rank data-item data-p-pct + summary_th) และ result-row ของชุด · /submit ส่งสำเร็จแล้วพาไป /batches/[id] · ใช้โลโก้ web/public/logo.svg

เสร็จเมื่อ: batch-summary ของชุด p10 p45 p72 p90 แสดง OK 1 WARN 1 ALERT 2 และสรุป p90 p72 p45 ตามลำดับ · result-row ครบ attribute ตาม §6.4
```

### B06 · โลโก้ StormEye (SVG)

```text
ตอบเป็นเนื้อหาไฟล์ SVG ล้วน เริ่ม <svg จบ </svg> viewBox 0 0 64 64 ไม่มี script ไม่มีภาพภายนอก

เสร็จเมื่อ: SVG ถูกต้อง เป็นไอคอนดาวเทียมหรือตาพายุเหนือหลังคาบ้าน โทนน้ำเงิน #1d4ed8 อ่านชัดที่ 32 px บนพื้นเข้ม
```

### B07 · ข้อมูลทดสอบ make_fixtures

```text
Python + Pillow สร้างทุกไฟล์ใน /workspace/cwn-id19-track-b/hw/docs/TEST-DATA.md ลง test/fixtures/out/ (PNG เทา 128×128 ชื่อ p<N> · PNG 100×100 แถวขาว 59/60/61 · เทา 99/100/101×128 · ไฟล์ขนาดพอดี 5,242,879/880/881 ไบต์ด้วยการเติมไบต์หลัง IEND · notes.txt · ชุด 30/31) · มี --check

เสร็จเมื่อ: python3 make_fixtures.py && python3 make_fixtures.py --check ผ่าน และนับพิกเซลขาวของภาพเมฆได้ 5900/6000/6100
```

### B08 · สคริปต์เทรน LoRA + วัด validation

```text
ดัดแปลง /workspace/_ref/receiptdesk และ /workspace/_ref/lab2_vlm: ai/train/prepare.py โหลด jonathan-roberts1/Satellite-Images-of-Hurricane-Damage (HF_TOKEN) ให้ลำดับแยกตาม label · train = ลำดับ 401–2400 · val = 2401–2650 · ห้ามแตะลำดับอื่น · split.json (id+sha256) · summary_th จากแม่แบบ 4 แบบต่อ label (สุ่มด้วย SEED) · prompt.md (system + user prompt ชุดเดียว ตอบ JSON {label,summary_th}) · train_lora.py Qwen/Qwen3-VL-2B-Instruct + LoRA · torchrun DDP 2 GPU (สำรอง 1 GPU) · seed 2356276125 · warmup_steps (ไม่ใช้ warmup_ratio · transformers 5) · train-log.csv ทุก optimizer step · val-log.csv ทุก epoch · บันทึก adapter + train-config.json model-card.json curves.png ลง ~/hw/results/train/ ขณะรัน · ai/train/val_eval.py เรียกผ่าน NGINX :8080 (model base และ stormeye) คำนวณ f1_damaged ด้วย answer แบบเดียวกับเว็บ เขียน val_predictions.jsonl (มี truth)

เสร็จเมื่อ: prepare.py --dry-run ได้ split 4000/500 ที่ไม่ทับลำดับต้องห้าม · train_lora.py --dry-run (CPU · ไม่กี่ step · โมเดลเล็กแทนได้ด้วย flag) เขียนไฟล์ผลครบตาม schema
```

### B09 · vLLM serving c1 c2 c3 · วัดชุดลับ · loadgen TTFT · failover

```text
ai/serve/serve.sh up c1|c2|c3 ตาม DESIGN.md §7 (vllm serve --served-model-name base --enable-lora --lora-modules stormeye=… · c1 --max-num-seqs 1 · c3 GPU0:8001 GPU1:8002 · CUDA_VISIBLE_DEVICES) และ stop-gpu1 · nginx.conf nginx_c1.conf nginx_c2.conf ตาม DESIGN.md §3 (key ผ่าน include ไม่ commit) · ai/eval/hidden_eval.py ตาม ORDER พร้อมกัน 4 ไม่ส่งซ้ำ เขียน baseline_predictions.jsonl / predictions.jsonl (raw.text · logprobs · completion_tokens) · ai/loadgen/loadgen.py stream true · include_usage · ขั้น N 1,2,4,…,512 · warm-up 10 + 60 วินาที · SLO p95 TTFT ≤ 2000 · p5 speed ≥ 15 · error < 1% · t_first = chunk แรกที่มีข้อความ · stream_broken · loadgen_raw.jsonl · summarize.py → summary.json (nearest-rank · tokens_per_s) · failover.py N_f = max(1,floor(cap×0.5)) หยุด 8002 ที่วินาที 30 · นับ error และ stream_broken 3 ช่วง

เสร็จเมื่อ: ทดสอบกับ mock ผ่าน nginx: loadgen_raw.jsonl มี t_first completion_tokens · summary.json คำนวณซ้ำได้ตรง · hidden_eval.py เขียนครบตาม manifest ทดลอง · failover.py เขียน timeline และ stream_broken
```

### B10 · dashboard + runbook ข้อ B

```text
คัดลอก /workspace/plans/cwn19a/app/dashboard มาปรับเป็นข้อ B (ตัวชี้วัด f1_damaged · ป้าย hw-19b-w4rzne · ขวาล่าง ความคืบหน้า eval ของ baseline/trained และจำนวนต่อ upstream 8001/8002) · ai/RUNBOOK.md ลำดับคำสั่งวันเช่าข้อ B (recorder ก่อน · PHASE ทุกช่วง · ตรวจ VLLM::EngineCore ค้างก่อนเปลี่ยนแบบ · teardown kill recorder)

เสร็จเมื่อ: dashboard เปิดได้ด้วยข้อมูลตัวอย่าง · capture.py จับภาพตามเพดานขนาด · RUNBOOK ครบทุกช่วง setup→teardown
```

### B11 · รวม + ทดสอบจาก clone ใหม่

```text
แก้ให้ทุกส่วนทำงานร่วมกัน · สำเนาใหม่ cp .env.example .env && docker compose up -d --build จับเวลา /api/health (≤ 600 วินาที) · test/smoke.spec.ts (Playwright) ครอบ V1–V17 ตาม DESIGN.md §6.5 + TC-SUM-1 ด้วยไฟล์จาก test/fixtures · รัน BUG_MODE=0 (ผ่านหมด) และ BUG_MODE=1 (ไม่ผ่าน ≥ 3 กติกา) · ตรวจ LF และ secret · TEST.md บันทึกผลจริง

เสร็จเมื่อ: TEST.md แสดง health ≤ 600 วินาที · smoke V1–V17 + TC-SUM-1 ผ่านเมื่อ BUG_MODE=0 · ไม่ผ่าน ≥ 3 กติกาเมื่อ BUG_MODE=1
```

## D · Verification

**พรอมต์ของผู้ใช้**

```text
ทำ B ต่อให้เสร็จ
โอเคตามนั้น
มองด้วยตาเปล่า / ก่อนเทรนหลังเทรน / ฉันอยากเห็นด้วยตา ไม่ใช่แค่โค้ด
```

**D3 · พรอมต์ตรวจไขว้ Test Plan** (ส่งให้ Codex `cyolo2`)

```text
คุณเป็นผู้ตรวจไขว้ Test Plan (ขั้น D3) ผู้เขียนแผนคือ Claude คุณคือ Codex ซึ่งเป็นคนละค่าย
อ่านเฉพาะไฟล์ใน /workspace/_devtool/d3/b: TEST-PLAN.md (สิ่งที่ตรวจ) · REQUIREMENTS.md · TEST-DATA.md · PROBLEM.md (หัวข้อ 4 5 9) · HOMEWORK.md (กติกากลาง G1–G12 · ข้อกำหนดของเว็บเพื่อการตรวจ · เกณฑ์ D1–D5) · EXPLORATION.md
ห้ามเปิดโฟลเดอร์อื่น โดยเฉพาะไฟล์ BUGS-SECRET.md ห้ามค้นหรืออ่านเด็ดขาด
ตรวจ: (1) ค่าที่คาดผิดจากโจทย์หรือไม่ ทุกแถว (2) Test Case ขั้นต่ำหัวข้อ 9 ขาดหรือไม่ (3) ค่าขอบ 3 จุดของ G1–G10 และ R1–R4 ขาดจุดใด (4) FR หรือ BR ที่อ้าง Test Case ซึ่งไม่ได้ทดสอบสิ่งนั้นจริง (5) Exit Criteria วัดได้จริงหรือไม่ (6) ข้อที่ผ่านได้ทั้งที่เว็บผิด
อย่าชมเชย อย่ารายงานเรื่องถ้อยคำ รายงานเฉพาะปัญหาที่มีหลักฐานจากไฟล์ ถ้าไม่พบในข้อใดให้บอกว่าไม่พบ
เขียนผลลงไฟล์ /workspace/_devtool/d3/b/REVIEW.md ภาษาไทย เป็นตาราง Markdown คอลัมน์: ลำดับ | ความรุนแรง (สูง/กลาง/ต่ำ) | Test Case หรือหัวข้อ | ปัญหาและหลักฐาน | ข้อเสนอ  เรียงจากรุนแรงสูง แล้วปิดท้ายด้วยสรุป 1 บรรทัดว่าแผนใช้ได้หรือไม่
นิยาม สูง = ค่าที่คาดผิดจากโจทย์ ขาดข้อขั้นต่ำ หรือทำให้จับข้อผิดพลาดของกติกาไม่ได้
ตอบสั้น ๆ 1 บรรทัดเมื่อเขียนไฟล์เสร็จ
```

**D5 · พรอมต์ตัดสินการจับบั๊ก** (ส่งให้ Codex `cyolo2`)

```text
คุณคือ Codex ผู้ตัดสินการจับบั๊ก (ขั้น D5) ของแทร็ก B ผู้เขียนชุดทดสอบคือ Claude
อ่านเฉพาะไฟล์ใน /workspace/_devtool/d5/b: results.json (ผลรันกับเว็บ BUG_MODE=1) · normal.md (ผลรันกับเว็บปกติ) · TEST-PLAN.md · REQUIREMENTS.md · PROBLEM.md · HOMEWORK.md
ห้ามเปิดโฟลเดอร์อื่น โดยเฉพาะ BUGS-SECRET.md และโค้ดเว็บ ห้ามค้นหรืออ่านเด็ดขาด
เว็บ BUG_MODE=1 มีบั๊กฝังไว้ 3 ข้อ ตัดสินจากผลรันว่าจับได้กี่ข้อจาก 3: ข้อที่ไม่ผ่านแต่ละข้อเป็นอาการของบั๊กใด เทียบกฎข้อใด ตัดข้อที่ไม่ผ่านในเว็บปกติด้วย (ไม่ใช่บั๊กที่ฝัง) และรวมข้อที่มาจากบั๊กเดียวกัน ถ้าจับได้ไม่ครบให้บอกสาเหตุและ Test Case ที่ควรเพิ่ม
เขียนลง /workspace/_devtool/d5/b/VERDICT.md ภาษาไทย สั้น: บรรทัดแรก "จับได้ N จาก 3" แล้วตาราง Markdown คอลัมน์: บั๊ก | Test Case ที่จับได้ | อาการ (ผลที่คาด → ผลที่ได้) | กฎที่ผิด | ค่าขอบที่ชี้ตำแหน่ง ปิดท้ายด้วยรายการที่จับไม่ได้ (หรือ "ไม่มี")
```

## M · C · E · เครื่องเช่าและรายงาน

**พรอมต์ของผู้ใช้**

```text
ฉันคิดว่า 5$ น่าจะพอสำหรับ 2 เครื่องปะ … เช่า 2 ใบ แบบ data parallel ใช่ไหม
โอเคตามนั้น เดี๋ยวเติมให้
เวลาทดสอบ หรือจะให้ล็อกอินอะไรก็เปิดหน้าจอให้ดูด้วยได้ไหม
```

ขั้นตอนบนเครื่องเช่าทำตาม [`app/ai/RUNBOOK.md`](app/ai/RUNBOOK.md) ทีละช่วง (`setup` ถึง `teardown`) · รายการภาพที่โมเดลตอบผิดใน `COMPARE.md` มาจากผู้ใช้ดูด้วยตาเอง AI ใช้เพียงค่าความมั่นใจช่วยเรียงลำดับ
