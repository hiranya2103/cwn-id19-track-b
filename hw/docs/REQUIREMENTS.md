# Requirements · StormEye (ข้อ 6 · แทร็ก B)

ที่มา: [USER-STORIES.md](USER-STORIES.md) · [โจทย์กลาง](https://github.com/Tuchsanai/Teaching_CWN2026/blob/main/05_Final_Homework/README.md) · [ไฟล์โจทย์ข้อ 6](https://github.com/Tuchsanai/Teaching_CWN2026/blob/main/05_Final_Homework/problems/06_stormeye.md) · ป้ายเครื่อง `hw-19b-w4rzne`

**คำที่ใช้:** `conf` = exp(ผลรวม `logprob` ของ token ที่ประกอบเป็นค่า `label`) · `conf_pct` = ⌊`conf` × 100⌋ · `p_pct` = `conf_pct` เมื่อ `label` = `damaged` และ 100 − `conf_pct` เมื่อ `undamaged` · S = ด้านสั้นของภาพ · W = พิกเซลที่ R ≥ 230 และ G ≥ 230 และ B ≥ 230 · P_px = พิกเซลทั้งภาพ · P (G6) = รายการ **ปกติ** ที่ `QUEUED` + `PROCESSING` · ตัวอักษรนับเป็น code point หลังตัดช่องว่างหัวท้าย · ค่าขอบทศนิยมเทียบด้วยจำนวนเต็ม

## 1. Functional Requirements (FR)

| รหัส | ความต้องการ | User Story |
|---|---|---|
| FR-01 | ล็อกอินด้วยชื่อผู้ใช้และรหัสผ่าน · ผิด → `login-error` ไม่สร้างเซสชัน | US-01 |
| FR-02 | `/submit` อัปโหลดหลายภาพ (`submit-files`) · ด่วน (`submit-urgent`) · ส่ง (`submit-send`) · ตรวจ G1 G2 G3 G6 ก่อนบันทึก · ผิด → ปฏิเสธทั้งชุด `submit-error` | US-02 · US-03 · US-04 · US-06 |
| FR-03 | บันทึก 1 แถวต่อ 1 ภาพใน Outbox (`QUEUED`) พร้อมหน่วยงาน ด่วน เวลารับ และค่า S W P_px ที่คำนวณจากไฟล์จริงตอนรับ | US-02 · US-10 · US-11 |
| FR-04 | Dispatcher หยิบตาม G4 (`FOR UPDATE SKIP LOCKED`) · ให้ `seq` ครั้งแรกที่หยิบ | US-05 |
| FR-05 | Dispatcher เรียก `POST /v1/chat/completions` ผ่าน NGINX พร้อม `Authorization: Bearer <AI_API_KEY>` · `temperature 0` · `max_tokens 128` · `logprobs true` · `top_logprobs 1` · prompt จาก `results/train/prompt.md` · timeout 60 วินาที · ลองซ้ำ G5 · เก็บ `X-Upstream` `X-Request-Id` | US-07 · US-20 |
| FR-06 | แปลงคำตอบเป็น `answer` `{label, p_pct, summary_len}` จาก JSON ในข้อความและ logprobs ของ `label` · JSON แปลงไม่ได้ หรือ `label` ไม่ใช่ `damaged`/`undamaged` → ล้มเหลวตาม G5 | US-07 · US-08 · US-20 |
| FR-07 | คิดสถานะตาม R1–R4 และ G7 ด้วยโค้ดชุดเดียวทั้งโหมดจำลองและโหมด GPU · R3 R4 ใช้ค่าจากไฟล์ภาพจริงเสมอ | US-08 · US-09 · US-10 · US-11 · US-12 |
| FR-08 | `/results` ทุกรายการที่มีสิทธิ์เห็นในหน้าเดียว (≥ 300 แถว) ใหม่อยู่บน · แสดง label `p_pct` `summary_th` สถานะ | US-07 · US-17 |
| FR-09 | หน้ารายละเอียดชุด `/batches/<id>` มี `batch-summary`: จำนวนต่อสถานะ + `summary_th` ของ 3 รายการที่ `p_pct` สูงสุด (มากไปน้อย · เท่ากันเรียง `data-seq`) | US-13 |
| FR-10 | ผู้ตรวจทานแก้ผลตาม G8 (`override-open` → `override-status` · `override-reason` · `override-submit`) · เก็บประวัติ | US-14 |
| FR-11 | `/report` (`report-date` วันนี้ Asia/Bangkok) 1 แถวต่อหน่วยงาน ตาม G9 G10 · `report-export-csv` ตาม G11 | US-15 · US-16 |
| FR-12 | `/telemetry`: `telemetry-pending` · `upstream-row` (`up`/`down` · จำนวนคำตอบ) | US-18 · US-23 |
| FR-13 | ตรวจสิทธิ์ตาม G12 ทั้งหน้าและ API · ไม่มีสิทธิ์ → `/login` หรือ 403 | US-17 · US-18 |
| FR-14 | `GET /api/health` → `{"status":"ok"}` · `build-stamp` ทุกหน้า | — |
| FR-15 | โหมดจำลอง: `mock-ai-0` `mock-ai-1` ใช้ API เดียวกับ vLLM · ชื่อไฟล์ `p<p_pct>` (ชื่ออื่น = `p10`) · `label` = `damaged` เมื่อ `p_pct` ≥ 50 · `summary_th` = `สรุปจำลอง p<p_pct>` · logprobs ที่ทำให้ได้ `p_pct` ตามชื่อ · `poison` → 500 · `fail2` → 500 สองครั้งแรก · รองรับ `stream: true` | US-20 |
| FR-16 | API ทดสอบ (`ENABLE_TEST_API=1` + `X-Test-Key`): `POST /api/test/reset` · `POST /api/test/dispatcher` | — |
| FR-17 | ฝั่ง GPU: vLLM 1 replica ต่อ GPU (`8001` GPU 0 · `8002` GPU 1) โหลด `Qwen/Qwen3-VL-2B-Instruct` + LoRA adapter · NGINX `least_conn` `:8080` ตรวจ API key · `proxy_buffering off` | US-19 · US-23 |
| FR-18 | LoRA บน `Qwen/Qwen3-VL-2B-Instruct` ด้วยชุดเทรนลำดับ 401–2,400 ต่อ label (4,000 ภาพ) · validation ลำดับ 2,401–2,650 (500 ภาพ) · สร้าง `summary_th` เป้าหมายจากแม่แบบ · 1 ภาพเรียกโมเดล 1 ครั้ง | US-21 |

## 2. Business Rules (BR) · ค่าขอบ 3 จุด

### 2.1 กติกากลาง G1–G12

| รหัส | กติกา | ค่าขอบ 3 จุด |
|---|---|---|
| BR-G1 | ชุดละ 1–30 ภาพ | 29 → รับ · 30 → รับ · 31 → ปฏิเสธ · (0 → ปฏิเสธ · 1 → รับ) |
| BR-G2 | JPG หรือ PNG ≤ 5 MB · มีภาพใดผิด → ปฏิเสธทั้งชุด | 5,242,879 ไบต์ → รับ · 5,242,880 → รับ · 5,242,881 → ปฏิเสธ · `.txt` → ปฏิเสธ |
| BR-G3 | ชุดด่วน ≤ 5 ภาพ | 4 → รับ · 5 → รับ · 6 → ปฏิเสธ |
| BR-G4 | ด่วนก่อน · มีปกติรอ → ด่วนติดกัน ≤ 4 · กลุ่มเดียวกันเรียงเวลารับ | ด่วนติดกัน 3 → ถัดไปด่วนได้ · 4 → ถัดไปต้องปกติ · 5 → ห้าม · ไม่มีปกติรอ → ไม่จำกัด |
| BR-G5 | ไม่สำเร็จ (HTTP ≠ 200 · เกิน 60 วินาที · คำตอบแปลงไม่ได้) ส่งรวม ≤ 3 ครั้ง · ครบ 3 → `ERROR` | ล้ม 2 แล้วสำเร็จ → ผลปกติ attempts 3 · ล้ม 3 → `ERROR` attempts 3 · ไม่มีครั้งที่ 4 |
| BR-G6 | ชุดปกติ n รับเมื่อ P + n ≤ 200 · เกิน → 429 + `Retry-After` = max(60, ⌈(P + n − 200) ÷ 8⌉ × 60) · ชุดด่วนไม่นับ ไม่ถูกปฏิเสธ | 199 → รับ · 200 → รับ · 201 → 429 `Retry-After: 60` · (209 → 120) |
| BR-G7 | `INVALID` > `ALERT` > `WARN` > `OK` | `p90` + เมฆ 61 แถว → `INVALID` · `p90` + 99 × 128 → `INVALID` · `p39` (R1 OK · R2 WARN) → `WARN` |
| BR-G8 | แก้ผลเฉพาะผู้ตรวจทาน · เหตุผล ≥ 10 ตัวอักษร (ไม่นับช่องว่างหัวท้าย) · เก็บสถานะเดิม ผู้แก้ เวลา | 9 → ปฏิเสธ · 10 → รับ · 11 → รับ |
| BR-G9 | OK ÷ (OK + WARN + ALERT) × 100 ปัดครึ่งขึ้น 1 ตำแหน่ง · หลังแก้ผล · ไม่นับ INVALID ERROR · ตัวหาร 0 → `NA` · วันตามวันที่ส่ง Asia/Bangkok | 2 ÷ 3 → 66.7 · 1 ÷ 8 → 12.5 · 3 ÷ 16 → 18.8 · 23:59:59 ไทย → วันนั้น · 00:00:00 → วันถัดไป |
| BR-G10 | อัตราปกติ **ต่ำกว่า** 50.0 → แดง | 49.9 → `red` · 50.0 → `none` · 50.1 → `none` |
| BR-G11 | CSV `date,unit,total,ok,warn,alert,invalid,error,ok_rate` | — |
| BR-G12 | ผู้ส่งงาน: ส่ง/ดูเฉพาะหน่วยตัวเอง · ผู้ตรวจทาน: ดูทุกหน่วย แก้ผล รายงาน · ผู้ดูแลระบบ: `/telemetry` อย่างเดียว | — |

### 2.2 กติกาเฉพาะข้อ R1–R4

| รหัส | กติกา | ค่าขอบ 3 จุด |
|---|---|---|
| BR-R1 | `p_pct` < 40 → `OK` · 40–69 → `WARN` · ≥ 70 → `ALERT` | เส้น 40: `p39` → `WARN` (จาก R2) · `p40` → `WARN` · `p41` → `WARN` · เส้น 70: `p69` → `WARN` · `p70` → `ALERT` · `p71` → `ALERT` |
| BR-R2 | 35 ≤ `p_pct` ≤ 65 → อย่างน้อย `WARN` (มีผลจริงช่วง 35–39) | `p34` → `OK` · `p35` → `WARN` · `p36` → `WARN` · (ปลายบน: `p65` → `WARN` · `p66` → `WARN` จาก R1) |
| BR-R3 | W × 100 > 60 × P_px → `INVALID` | PNG 100 × 100 แถวขาว (255,255,255) 59 แถว ที่เหลือเทา (128,128,128) `p10` → `OK` · 60 แถว → `OK` · 61 แถว → `INVALID` |
| BR-R4 | S < 100 → `INVALID` | ภาพเทา 99 × 128 → `INVALID` · 100 × 128 → `OK` · 101 × 128 → `OK` (`p10`) |

ฟังก์ชันอ้างอิง (ตรวจกับทุกค่าขอบข้างบนแล้ว)

```python
def status(p_pct, s, w, p_px):
    if w * 100 > 60 * p_px or s < 100:
        return "INVALID"                      # R3 · R4
    if p_pct >= 70:
        return "ALERT"                        # R1
    if p_pct >= 35:
        return "WARN"                         # R1 40–69 · R2 35–65
    return "OK"
```

## 3. Non-Functional Requirements (NFR)

| รหัส | ความต้องการ | ค่า | ที่มา |
|---|---|---|---|
| NFR-01 | Time to first token | p95 ของ `ttft_ms` ≤ **2,000 ms** ต่อขั้นโหลดที่ผ่าน | ไฟล์โจทย์ §8 · US-19 |
| NFR-02 | ความเร็วสตรีม | p5 ของ `speed_tps` ≥ **15.0** token ต่อวินาที | ไฟล์โจทย์ §8 · US-19 |
| NFR-03 | Error rate | **< 1%** ของคำขอที่นับ (ถึง 1% = ไม่ผ่าน) | ไฟล์โจทย์ §8 · L130 |
| NFR-04 | คุณภาพบนชุดวัดผลลับ | `f1_damaged` ≥ **0.820** | ไฟล์โจทย์ §7 · US-21 |
| NFR-05 | เทรนแล้วดีกว่า Baseline | `f1_damaged` (trained) − (baseline) ≥ **0.050** | ไฟล์โจทย์ §7 · US-21 |
| NFR-06 | ความยาวคำตอบ | `max_tokens` = **128** · `temperature` 0 · prompt เดียวกันทั้ง Baseline · trained · Serving | ไฟล์โจทย์ §3 |
| NFR-07 | Failover | หยุดกลุ่ม GPU 1 ที่วินาทีที่ 30 → error ช่วง [40, 90) = **0** | README การวัด Serving · US-23 |
| NFR-08 | การเปิดระบบ | clone ใหม่ → 3 คำสั่ง → `/api/health` 200 ภายใน **600 วินาที** | README |
| NFR-09 | ความเร็วคิวโหมดจำลอง | ชุด 30 รายการได้สถานะสุดท้ายครบภายใน **60 วินาที** | README |
| NFR-10 | ความปลอดภัยและข้อมูลลับ | API key ทุกคำขอ · ไม่มี key จริงใน repository · ภาพชุดลับไม่ออกนอกเครื่องที่เช่าและไม่ถูก commit · เบลอ key ในหลักฐาน | L142 · US-22 |
| NFR-11 | การเทรน | ช่วง `train` ≤ **60 นาที** · seed `2356276125` · ไม่ใช้ลำดับ 1–400 และ ≥ 2,651 | ไฟล์โจทย์ §2 §3 |

## 4. ตาราง User Story → Requirement

| User Story | ลำดับ | Requirement |
|---|---|---|
| US-01 | Must | FR-01 · FR-13 · BR-G12 |
| US-02 | Must | FR-02 · FR-03 · BR-G1 |
| US-03 | Must | FR-02 · BR-G2 |
| US-04 | Must | FR-02 · BR-G3 |
| US-05 | Must | FR-04 · BR-G4 |
| US-06 | Must | FR-02 · BR-G6 |
| US-07 | Must | FR-05 · FR-06 · FR-08 |
| US-08 | Must | FR-06 · FR-07 · BR-R1 |
| US-09 | Must | FR-07 · BR-R2 |
| US-10 | Must | FR-03 · FR-07 · BR-R3 |
| US-11 | Must | FR-03 · FR-07 · BR-R4 |
| US-12 | Must | FR-07 · BR-G7 |
| US-13 | Must | FR-09 |
| US-14 | Must | FR-10 · BR-G8 |
| US-15 | Must | FR-11 · BR-G9 · BR-G10 |
| US-16 | Should | FR-11 · BR-G11 |
| US-17 | Must | FR-08 · FR-13 · BR-G12 |
| US-18 | Must | FR-12 · FR-13 · BR-G12 |
| US-19 | Should | FR-17 · NFR-01 · NFR-02 · NFR-03 |
| US-20 | Must | FR-05 · FR-06 · FR-15 · BR-G5 |
| US-21 | Should | FR-18 · NFR-04 · NFR-05 · NFR-11 |
| US-22 | Should | NFR-10 |
| US-23 | Could | FR-12 · FR-17 · NFR-07 |

ทุกเรื่องที่เป็น Must (18 เรื่อง) มี Requirement อย่างน้อย 1 ข้อ
