# REPORT · cwn19b

**run:** `cwn19b-20261217` · `/workspace/.agent-team/cwn19b-20261217` · โจทย์: สร้างระบบ StormEye (การบ้าน CWN ข้อ 6 · แทร็ก B · ป้ายเครื่อง hw-19b-w4rzne) ตามเอกสาร /workspace/cwn-id19-track-b/hw/docs/ (REQUIREMENTS.md · DESIGN.md · TEST-DATA.md · BUGS-SECRET.md) และโจทย์ /workspace/_ref/spec/README.md + /workspace/_ref/spec/problems/06_stormeye.md · ประหยัดแรง: แกนเว็บ (ล็อกอิน · Outbox · Dispatcher G4 G5 · G6 · report · telemetry · build-stamp · test API) ทำเสร็จแล้วในข้อ A ที่ /workspace/plans/cwn19a/app (อ่านได้ ห้ามแก้) ให้คัดลอกมาดัดแปลงเฉพาะส่วนที่ต่าง: API แบบ vLLM chat completions + logprobs → p_pct · คำนวณ S W P_px จากภาพจริง (sharp) · R1–R4 ของข้อ 6 · หน้า /batches/[id] กับ batch-summary · mock-ai แบบ OpenAI · พอร์ต upstream 8001/8002 · ส่วนเครื่องเช่า: LoRA Qwen3-VL-2B-Instruct · vLLM 1 replica ต่อ GPU · วัดชุดลับ · loadgen TTFT/speed · failover · dashboard · โค้ดอ้างอิง /workspace/_ref/receiptdesk · /workspace/_ref/lab2_vlm · /workspace/_ref/lab7_llm_serving_lb · กติกาบังคับ: data-testid ตาม DESIGN.md §6.4 · หน้าตาตาม §6.6 (สีหลัก #1d4ed8) · LF · ห้าม key จริงในไฟล์ · ห้าม Server Action สำหรับส่งชุด · ห้ามเปิดภาพชุดวัดผลลับ · ทุกไฟล์อยู่ใต้ app/ ตามโครง hw/app

## ตารางบล็อก (แผน vs จริง)

| บล็อก | สกิล | บัญชีแผน | บัญชีจริง | นาทีแผน | นาทีจริง | tokens (ไม่รวม cache read) | ครั้ง | สถานะ | ไฟล์ผล |
|---|---|---|---|---|---|---|---|---|---|
| **B01** | 🧠 yolo | yolo1(ทำ) | yolo1(ทำ), yolo4(ทำ) | 12.50 | 0.62 | 151,708 | 2 | ok | ✅ docker-compose.yml |
| B02 | 🔍 review | yolo4(ทำ), cyolo5(ตรวจ) | yolo3(ทำ), cyolo2(ตรวจ) | 7.25 | 9.42 | 199,940 | 2 | ok | ✅ web/lib/rules.ts |
| **B03** | 🧠 yolo | yolo3(ทำ) | yolo2(ทำ) | 12.50 | 1.93 | 46,746 | 1 | ok | ✅ mock-ai/main.py |
| B04 | 🧠 yolo | yolo4(ทำ) | yolo3(ทำ) | 12.50 | 10.00 | 181,451 | 1 | ok | ✅ web/lib/dispatcher.ts |
| B05 | 🧠 yolo | yolo1(ทำ) | yolo5(ทำ) | 12.50 | 5.42 | 74,696 | 1 | ok | ✅ web/app/batches/[id]/page.tsx |
| B06 | 🏆 best_of | cyolo1(ตอบ), cyolo2(ตอบ), cyolo3(ตัดสิน) | cyolo1(ตอบ), cyolo3(ตอบ), cyolo4(ตัดสิน) | 9.75 | 0.37 | 13,238 | 3 | ok | ✅ web/public/logo.svg |
| B07 | ⚙️ cyolo | cyolo4(ทำ) | cyolo2(ทำ) | 7.50 | 2.97 | 19,223 | 1 | ok | ✅ test/fixtures/make_fixtures.py |
| B08 | 🧠 yolo | yolo2(ทำ) | yolo5(ทำ) | 25.00 | 6.82 | 112,651 | 1 | ok | ✅ ai/train/train_lora.py |
| **B09** | 🧠 yolo | yolo5(ทำ) | yolo4(ทำ) | 25.00 | 21.00 | 290,590 | 1 | ok | ✅ ai/loadgen/loadgen.py |
| **B10** | 🧠 yolo | yolo3(ทำ) | yolo1(ทำ) | 5.00 | 8.50 | 100,338 | 1 | ok | ✅ dashboard/capture.py |
| **B11** | 🧠 yolo | yolo3(ทำ) | yolo2(ทำ), yolo5(ทำ) | 25.00 | 8.72 | 349,839 | 2 | ok | ✅ TEST.md |

- tokens รวมของบล็อก **1,540,420** = ผลรวมจาก ledger ของ run (16 การเรียก) **1,540,420** ✅ ตรงกัน
- การเรียกที่ไม่ใช่บล็อก (ตรวจความพร้อม ฯลฯ): 0 ครั้ง · 0 tokens (ไม่นับในตาราง)
- เวลารวม: แผน 80.0 นาที · จริง 999.9 นาที
- บล็อกเสร็จ 11/11

## ภาพ

![Gantt จริง](gantt-actual.png)

![แผน vs จริง](compare.png)

## ความต่างระหว่างแผนกับของจริง

- B01: แผน yolo1(ทำ) → จริง yolo1(ทำ), yolo4(ทำ)
- B02: แผน yolo4(ทำ), cyolo5(ตรวจ) → จริง yolo3(ทำ), cyolo2(ตรวจ)
- B03: แผน yolo3(ทำ) → จริง yolo2(ทำ)
- B04: แผน yolo4(ทำ) → จริง yolo3(ทำ)
- B05: แผน yolo1(ทำ) → จริง yolo5(ทำ)
- B06: แผน cyolo1(ตอบ), cyolo2(ตอบ), cyolo3(ตัดสิน) → จริง cyolo1(ตอบ), cyolo3(ตอบ), cyolo4(ตัดสิน)
- B07: แผน cyolo4(ทำ) → จริง cyolo2(ทำ)
- B08: แผน yolo2(ทำ) → จริง yolo5(ทำ)
- B09: แผน yolo5(ทำ) → จริง yolo4(ทำ)
- B10: แผน yolo3(ทำ) → จริง yolo1(ทำ)
- B11: แผน yolo3(ทำ) → จริง yolo2(ทำ), yolo5(ทำ)
- (export ส่งเป็นฝั่ง yolo/cyolo ไม่ผูกบัญชี เพื่อให้ failover ของ agent-team ทำงาน → agent-team เลือกบัญชีในฝั่งเองตามโหลด/โควตา ดู references/run.md)
- event worker_switch: B01 yolo1→yolo4 yolo1 ล้มเพราะ auth_expired
- event worker_stop:  → โควตา 100% ≥ เกณฑ์ 98%

## ตัวปรับเวลา k (calib.json)

`/workspace/plans/calib.json`: {"yolo": 0.4846, "review": 1.2992, "best_of": 0.0376, "cyolo": 0.3956}

k = นาทีจริง ÷ นาทีแผน (ก่อนคูณ k) แยกตามสกิล · `plan` ครั้งถัดไปคูณเวลาแต่ละบล็อกด้วย k ของสกิลนั้น

## บล็อกที่คลาดจากแผนมากที่สุด

**B08 · สคริปต์เทรน LoRA: แผน 25.00 นาที · จริง 6.82 นาที (ต่าง −18.18 นาที)**

- ประเมินขนาดไว้ L แต่มีโค้ดอ้างอิงจาก LAB 2 ให้ดัดแปลง และเขียนผ่านในครั้งเดียว
- B11 อ่านตัวเลขต้องระวัง: ตาราง 8.72 นาทีเป็นรอบที่ 2 เท่านั้น รอบแรกทำไป 38.6 นาทีแล้วชนโควตา รวม 47.3 นาที เกินแผน 25 นาที
- บล็อกที่ช้ากว่าแผนในตาราง: B10 (5.00 → 8.50) และ B02 (7.25 → 9.42)

## ทำไมเวลารวมจริง 999.9 นาที แต่แผน 80 นาที

| ช่วง | เกิดอะไร |
|---|---|
| 17 ธ.ค. 17:30 – 18 ธ.ค. 08:32 | เครื่องเข้าโหมดพักกลางคืน B01 ค้าง 902 นาที แล้วล้มเพราะ token ล็อกอินหมดอายุ (401) ระบบย้ายไป `yolo4` เอง |
| 18 ธ.ค. 08:49–10:10 | ทำบล็อกที่เหลือจนจบ ราว 81 นาที ใกล้แผน 80 นาที |
| 18 ธ.ค. 10:00 | บัญชีเดิมชนโควตา B11 ย้ายไป `yolo5` ซึ่งเป็นบัญชี Pro ใหม่ |

บทเรียน: งานยาวข้ามคืนต้องตรวจก่อนว่าเครื่องไม่เข้าโหมดพัก และควรมีบัญชีสำรองคนละบัญชี

## หมายเหตุบัญชี

`yolo1`–`yolo4` เป็นบัญชี Claude เดียวกัน · `yolo5` เป็นบัญชี Pro อีกบัญชีตั้งแต่ 18 ธ.ค. · `cyolo1`–`cyolo5` เป็นบัญชี Codex เดียวกัน (ดู PLAN.md หัวข้อ 7)
