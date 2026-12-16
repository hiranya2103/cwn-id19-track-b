# Design · StormEye (ข้อ 6 · แทร็ก B)

ที่มา: [REQUIREMENTS.md](REQUIREMENTS.md) · ป้ายเครื่อง `hw-19b-w4rzne` · โค้ดอ้างอิงจากบทเรียน: ReceiptDesk (เว็บ VLM + `train_lora.py`) · LAB 2 (Qwen-VL LoRA) · LAB 7 (vLLM 2 replica + NGINX streaming + loadgen TTFT)

## 1. ภาพรวม

| ส่วน | อยู่ที่ | เทคโนโลยี | หน้าที่ |
|---|---|---|---|
| `web` | เครื่องเรา พอร์ต 3430 | Next.js + `sharp` | หน้าจอ · สิทธิ์ · G1–G3 G6 · คำนวณ S W P_px จากไฟล์จริงตอนรับ · แปลงคำตอบ → `answer` · R1–R4 G7 · รายงาน · `/telemetry` · `batch-summary` |
| Dispatcher | เครื่องเรา ใน process ของ `web` | Node.js + `pg` | หยิบตาม G4 · เรียก NGINX · G5 · บันทึกผล |
| `db` | เครื่องเรา | PostgreSQL 16 | บัญชี · Outbox · ประวัติแก้ผล · สถานะ Dispatcher · สถิติ upstream |
| `nginx` (จำลอง) | เครื่องเรา | NGINX ≥ 1.18 | `least_conn` · API key · `proxy_buffering off` · ล็อก `hw` |
| `mock-ai-0` · `mock-ai-1` | เครื่องเรา | FastAPI | API แบบ OpenAI เดียวกับ vLLM · ตอบจากชื่อไฟล์ |
| NGINX (GPU) | เครื่องที่เช่า `:8080` | NGINX | upstream `127.0.0.1:8001` (GPU 0) · `127.0.0.1:8002` (GPU 1) |
| vLLM (GPU) | เครื่องที่เช่า | vLLM + `--enable-lora` | 1 replica ต่อ GPU · `Qwen/Qwen3-VL-2B-Instruct` + adapter `stormeye` · Continuous Batching |

ค่าจาก `.env`: `AI_MODE` · `AI_BASE_URL` · `AI_API_KEY` · `AI_MODEL` (`stormeye` = adapter · `base` = Baseline) · `STUDENT_TAG` · `VAST_INSTANCE_ID`

## 2. แผนภาพ

### 2.1 Architecture

```mermaid
flowchart LR
    subgraph LOCAL["เครื่องเรา · docker compose"]
        B["เบราว์เซอร์"] -->|"HTTP :3430"| W["web · Next.js"]
        W <-->|"SQL"| DB[("db · PostgreSQL<br/>Outbox")]
        D["Dispatcher<br/>ใน process ของ web"] <-->|"FOR UPDATE SKIP LOCKED"| DB
        NM["nginx · least_conn<br/>(AI_MODE=mock)"]
        M0["mock-ai-0"]
        M1["mock-ai-1"]
        NM --> M0
        NM --> M1
    end
    subgraph GPU["เครื่องที่เช่า · 1 โหนด × 2 GPU"]
        NG["NGINX :8080<br/>API key · least_conn · proxy_buffering off"]
        V0["vLLM replica GPU 0<br/>:8001"]
        V1["vLLM replica GPU 1<br/>:8002"]
        NG --> V0
        NG --> V1
    end
    D -->|"POST /v1/chat/completions + Bearer key<br/>(AI_MODE=mock)"| NM
    D -->|"POST /v1/chat/completions + Bearer key<br/>(AI_MODE=gpu)"| NG
```

### 2.2 ER

```mermaid
erDiagram
    USERS ||--o{ BATCHES : submits
    BATCHES ||--|{ ITEMS : contains
    ITEMS ||--o{ OVERRIDES : "has history"
    USERS ||--o{ OVERRIDES : makes
    USERS {
        int id PK
        text username UK
        text password_hash
        text role "staff reviewer admin"
        text unit "U1 U2 null"
    }
    BATCHES {
        uuid id PK
        int user_id FK
        text unit
        bool urgent
        timestamptz received_at
    }
    ITEMS {
        uuid id PK
        uuid batch_id FK
        int pos
        text filename
        bytea image
        int short_side "S"
        int white_px "W"
        int total_px "P_px"
        text unit
        bool urgent
        timestamptz received_at
        text state "QUEUED PROCESSING DONE"
        int seq
        int attempts
        timestamptz next_try_at
        text upstream
        text request_id
        jsonb raw "text logprobs completion_tokens"
        jsonb answer "label p_pct summary_len"
        text summary_th
        text model_status
        text status
        text error
    }
    OVERRIDES {
        int id PK
        uuid item_id FK
        int reviewer_id FK
        text old_status
        text new_status
        text reason
        timestamptz at
    }
    DISPATCHER_STATE {
        int id PK
        bool paused
        int last_seq
        int urgent_streak
    }
    UPSTREAM_STATS {
        text upstream PK
        int count
        bool last_ok
        timestamptz last_ok_at
    }
```

### 2.3 Sequence

```mermaid
sequenceDiagram
    actor S as ผู้ส่งงาน
    participant W as web
    participant DB as PostgreSQL
    participant D as Dispatcher
    participant N as NGINX
    participant V as vLLM (GPU 0 / GPU 1)
    S->>W: POST /api/batches (ภาพ 1-30 · urgent)
    W->>W: ตรวจ G1 G2 G3 · ถอดรหัสภาพ คำนวณ S W P_px
    W->>DB: BEGIN · advisory lock · นับ P (G6)
    alt ผิด G1 G2 G3
        W-->>S: 400 submit-error · ไม่บันทึก
    else ชุดปกติ และ P + n > 200
        W-->>S: 429 + Retry-After · ไม่บันทึก
    else ผ่าน
        W->>DB: INSERT items QUEUED · COMMIT
        W-->>S: 201 + batch id
    end
    loop ทุกรายการ
        D->>DB: หยิบตาม G4 · PROCESSING · seq · attempts + 1
        D->>N: POST /v1/chat/completions (ภาพ base64 · logprobs)
        N->>V: least_conn
        V-->>N: ข้อความ JSON + logprobs
        N-->>D: 200 + X-Upstream + X-Request-Id
        alt แปลงได้ และ label ถูกต้อง
            D->>DB: answer · p_pct · status = rules(p_pct, S, W, P_px) · DONE
        else ล้มเหลว และ attempts < 3
            D->>DB: QUEUED (ลองซ้ำ)
        else ล้มเหลวครั้งที่ 3
            D->>DB: ERROR · DONE
        end
    end
    S->>W: GET /batches/[id]
    W-->>S: batch-summary (จำนวนต่อสถานะ + 3 สรุปที่ p_pct สูงสุด)
```

### 2.4 State ของรายการ

```mermaid
stateDiagram-v2
    [*] --> QUEUED: รับชุด (ผ่าน G1-G3 G6)
    QUEUED --> PROCESSING: Dispatcher หยิบ (G4)
    PROCESSING --> OK: แปลงได้ และ rules() = OK
    PROCESSING --> WARN: rules() = WARN
    PROCESSING --> ALERT: rules() = ALERT
    PROCESSING --> INVALID: rules() = INVALID
    PROCESSING --> QUEUED: ล้มเหลว และ attempts < 3
    PROCESSING --> ERROR: ล้มเหลวครั้งที่ 3
    OK --> WARN: ผู้ตรวจทานแก้ผล (G8)
    WARN --> ALERT: ผู้ตรวจทานแก้ผล (G8)
    ALERT --> OK: ผู้ตรวจทานแก้ผล (G8)
    INVALID --> WARN: ผู้ตรวจทานแก้ผล (G8)
    OK --> [*]
    WARN --> [*]
    ALERT --> [*]
    INVALID --> [*]
    ERROR --> [*]: ผู้ส่งงานส่งภาพนั้นใหม่
```

การแก้ผลเปลี่ยนได้ระหว่าง `OK` `WARN` `ALERT` `INVALID` ทุกคู่ · `data-original-status` คงสถานะจากโมเดล

## 3. API contract · Dispatcher ↔ NGINX

ใช้ทั้งโหมดจำลองและโหมด GPU · ผู้เรียกทุกตัว (Dispatcher · สคริปต์วัดผล · `loadgen`) เรียกผ่าน NGINX

### `POST {AI_BASE_URL}/v1/chat/completions`

| ส่วน | ค่า |
|---|---|
| Header | `Authorization: Bearer <AI_API_KEY>` · `Content-Type: application/json` |
| Body | `{"model": "stormeye" หรือ "base", "messages": [{"role": "system", "content": <system prompt>}, {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,…"}}, {"type": "text", "text": <user prompt>}]}], "temperature": 0, "max_tokens": 128, "logprobs": true, "top_logprobs": 1, "stream": false}` · prompt จาก `results/train/prompt.md` ชุดเดียวกันทุกที่ · ชื่อไฟล์เดิมส่งใน header `X-Item-Name` (mock ใช้) |
| `stream: true` | `loadgen` ใช้ (`stream_options: {"include_usage": true}`) · NGINX ไม่ buffer · ผู้เรียกจับ `t_first` ที่ chunk แรกที่มีข้อความ |
| 200 | รูปแบบ OpenAI: `choices[0].message.content` = `{"label": "damaged", "summary_th": "…"}` · `choices[0].logprobs.content` = รายการ `{token, logprob, top_logprobs}` · `usage.completion_tokens` |
| Header คำตอบ | `X-Upstream` · `X-Request-Id` (บันทึกตามที่ได้รับ) |
| 401 · 400 · 5xx · timeout 60 วินาที | นับเป็นล้มเหลว 1 ครั้งตาม G5 |

**การแปลงเป็น `answer`** (`web/lib/answer.ts` และ Python ชุดเดียวกันในสคริปต์วัดผล)
1. `JSON.parse(content)` · ต้องมี `label` ∈ {`damaged`, `undamaged`} และ `summary_th` เป็นข้อความ · ไม่ผ่าน → ล้มเหลว (G5)
2. หาช่วงตัวอักษรของค่า `label` ใน `content` แล้วรวม `logprob` ของ token ที่ทับช่วงนั้นตามลำดับ (ต่อ token เป็นข้อความเพื่อหาตำแหน่ง)
3. `conf_pct = floor(exp(sum) × 100)` · `p_pct = conf_pct` (damaged) หรือ `100 − conf_pct` (undamaged) · `summary_len` = จำนวน code point ของ `summary_th` หลังตัดช่องว่าง
4. `raw` เก็บ `text` · `logprobs` (เฉพาะ token ของค่า `label`) · `completion_tokens`

### NGINX

```nginx
upstream vlm {
    least_conn;
    server 127.0.0.1:8001 max_fails=1 fail_timeout=30s;   # GPU 0
    server 127.0.0.1:8002 max_fails=1 fail_timeout=30s;   # GPU 1
}
log_format hw '$request_id|$msec|$upstream_addr|$upstream_response_time|$request_time|$status|$request_method|$uri|hw-19b-w4rzne';
server {
    listen 8080;
    client_max_body_size 32m;
    access_log /root/hw/results/serving/nginx_access.log hw;
    error_log  /root/hw/results/serving/nginx_error.log warn;
    add_header X-Request-Id $request_id always;
    add_header X-Upstream   $upstream_addr always;
    location /v1/ {
        include /etc/nginx/hw_api_key.conf;                # ตรวจ Bearer key · ไม่ commit
        proxy_pass http://vlm;
        proxy_http_version 1.1;
        proxy_buffering off;
        proxy_next_upstream error timeout non_idempotent;
        proxy_read_timeout 60s;
        proxy_set_header Authorization "";                 # vLLM ไม่ตรวจ key ซ้ำ
    }
}
```

โหมดจำลองใช้ไฟล์เดียวกัน · upstream `mock-ai-0:8001` และ `mock-ai-1:8002` · ล็อกที่ `hw/app/logs/`

## 4. Outbox และ Dispatcher (G3 · G4 · G5 · G6)

เหมือนการออกแบบของข้อ A ทุกข้อ (ใช้แกนเว็บร่วมกัน) · สรุป:

- **G3** ตรวจใน `POST /api/batches` ก่อนเขียนฐานข้อมูล: `urgent` และ n > 5 → 400 ไม่บันทึก
- **G4** การหยิบ serialize ด้วย `SELECT … FROM dispatcher_state WHERE id = 1 FOR UPDATE` · `urgent_streak` ≥ 4 และมีปกติรอ → หยิบปกติ · นอกนั้นหยิบด่วนก่อน · เลือกด้วย `ORDER BY received_at, pos FOR UPDATE SKIP LOCKED LIMIT 1` · `seq` ให้ครั้งแรกเท่านั้น
- **G5** ล้มเหลว = HTTP ≠ 200 · เกิน 60 วินาที · แปลงคำตอบไม่ได้ · `attempts` < 3 → `QUEUED` · ครบ 3 → `ERROR` · ค้าง `PROCESSING` > 90 วินาทีเมื่อเริ่มใหม่ → คืนคิว
- **G6** ในธุรกรรมเดียวกับการ INSERT: `pg_advisory_xact_lock(6)` → P → P + n > 200 → 429 + `Retry-After` · ชุดด่วนข้าม · ใช้ `fetch` ไม่ใช้ Server Action
- worker 4 ตัว · `MOCK_DELAY_MS=200` → ชุด 30 รายการเสร็จในไม่กี่วินาที · มีคำขอพร้อมกันพอให้ `least_conn` กระจายทั้ง 2 upstream

## 5. กติกาสถานะและการคำนวณจากภาพ
- ตอนรับไฟล์ถอดรหัสด้วย `sharp(buf).removeAlpha().raw()` ได้พิกเซล RGB · S = min(width, height) · W = จำนวนพิกเซลที่ R G B ≥ 230 · P_px = width × height · บันทึกในแถว (ทั้งโหมดจำลองและโหมด GPU)
- `status(p_pct, S, W, P_px)` ตาม REQUIREMENTS §2.2 · ค่าคงที่ทั้งหมดอยู่ใน `web/lib/rules.ts` · `BUG_MODE=1` เปลี่ยนค่าขอบ 3 กติกา (ดู `BUGS-SECRET.md`)
- `batch-summary` (`/batches/[id]`): นับสถานะปัจจุบันของรายการในชุด · 3 รายการที่ `p_pct` สูงสุด เรียง `p_pct DESC, seq ASC` แสดง `summary_th` · รายการที่ไม่มี `p_pct` (ERROR · ยังไม่เสร็จ) ไม่ติดอันดับ
- อัตราปกติด้วยจำนวนเต็ม `round_half_up(ok * 1000 / denom) / 10` · แดงเมื่อ `ok_rate_x10 < 500`

## 6. ข้อกำหนดของเว็บเพื่อการตรวจ (5 ส่วน)

### 6.1 การเปิดระบบ
```bash
cd hw/app
cp .env.example .env
docker compose up -d --build
```
- `GET http://127.0.0.1:3430/api/health` → 200 `{"status":"ok"}` ภายใน 600 วินาที ไม่แก้ไฟล์ · migration + seed อัตโนมัติ
- `.env.example`: `AI_MODE=mock` · `ENABLE_TEST_API=1` · `TEST_KEY=hw-test-key` · `BUG_MODE=0` · `MOCK_DELAY_MS=200` · `STUDENT_TAG=hw-19b-w4rzne` · `AI_BASE_URL=http://nginx:8080` · `AI_API_KEY=mock-key-change-me` · `AI_MODEL=stormeye`
- service `web` · `db` · `nginx` · `mock-ai-0` · `mock-ai-1` · ล็อก NGINX `hw/app/logs/nginx_access.log` · ชุด 30 รายการเสร็จภายใน 60 วินาที · ไฟล์สคริปต์เป็น LF

### 6.2 บัญชีทดสอบ (รหัสผ่าน `Hw-test-pass`)

| ชื่อผู้ใช้ | บทบาท | หน่วยงาน |
|---|---|---|
| `staff1` | ผู้ส่งงาน | `U1` ชายฝั่ง |
| `staff2` | ผู้ส่งงาน | `U2` ตอนใน |
| `reviewer1` | ผู้ตรวจทาน | ทุกหน่วยงาน |
| `admin1` | ผู้ดูแลระบบ | — |

### 6.3 ตัวประมวลผลจำลองและ API ทดสอบ
- `mock-ai-0` (`:8001`) · `mock-ai-1` (`:8002`) รับ `POST /v1/chat/completions` แบบเดียวกับ §3 (ทั้ง `stream` true/false) · อ่านชื่อไฟล์จาก `X-Item-Name`
- ชื่อ `p<p_pct>` (ต่อท้ายได้ เช่น `p72_a.png`) · ชื่ออื่น = `p10` · `label` = `damaged` เมื่อ `p_pct` ≥ 50 · `conf_pct` = `p_pct` (damaged) หรือ `100 − p_pct` · ตอบ `{"label": …, "summary_th": "สรุปจำลอง p<p_pct>"}` โดยค่า `label` เป็น token เดียว `logprob = ln(min(conf_pct + 0.5, 100) / 100)` ทำให้ ⌊exp × 100⌋ = `conf_pct` พอดี
- `poison` → 500 ทุกครั้ง · `fail2` → 500 สองครั้งแรกของชื่อนั้น (ตัวนับใช้ร่วมกัน 2 ตัวผ่าน volume) · หน่วง `MOCK_DELAY_MS`
- S และ W ไม่อยู่ในชื่อไฟล์ เว็บคำนวณจากภาพจริงเสมอ
- API ทดสอบ (`X-Test-Key: hw-test-key`): `POST /api/test/reset` · `POST /api/test/dispatcher` `{"paused": true|false}`

### 6.4 หน้าเว็บและ data-testid

| หน้า | เส้นทาง | `data-testid` |
|---|---|---|
| เข้าสู่ระบบ | `/login` | `login-username` · `login-password` · `login-submit` · `login-error` |
| ส่งงาน | `/submit` | `submit-files` · `submit-urgent` · `submit-send` · `submit-error` · ส่งสำเร็จแล้วพาไป `/batches/[id]` |
| ผล | `/results` | `result-row` · `override-open` |
| รายละเอียดชุด | `/batches/[id]` | `batch-summary` · `result-row` ของชุดนั้น |
| แก้ผล | กล่องโต้ตอบ | `override-status` · `override-reason` · `override-submit` · `override-error` |
| รายงานรายวัน | `/report` | `report-date` · `report-row` · `report-export-csv` |
| สถานะระบบ | `/telemetry` | `telemetry-pending` · `upstream-row` |
| ทุกหน้า | — | `build-stamp`: `hw-19b-w4rzne` · `AI_MODE` · commit สั้น · เวลา UTC · instance id (GPU) |

| องค์ประกอบ | แอตทริบิวต์ |
|---|---|
| `result-row` | `data-item` · `data-unit` · `data-urgent` · `data-status` · `data-original-status` · `data-seq` · `data-attempts` · `data-upstream` · `data-request-id` |
| `report-row` | `data-unit` · `data-ok-rate` · `data-alert` · `data-total` · `data-n-ok` · `data-n-warn` · `data-n-alert` · `data-n-invalid` · `data-n-error` |
| `upstream-row` | `data-upstream` · `data-state` · `data-count` |
| `batch-summary` | แถวจำนวนต่อสถานะ (`data-status` · `data-count`) · รายการสรุป 3 อันดับ (`data-rank` 1–3 · `data-item` · `data-p-pct`) |

- `/results` ไม่แบ่งหน้า (≥ 300 แถว) ใหม่อยู่บน · `/report` เปิดเป็นวันนี้ Asia/Bangkok · `total` = OK + WARN + ALERT + INVALID + ERROR
- ปฏิเสธ → `submit-error` / `override-error` ไม่บันทึกรายการใด · G6 ตอบ 429 + `Retry-After` ที่ `POST /api/batches` · ไม่มีสิทธิ์ → `/login` หรือ 403

### 6.5 สิ่งที่ชุดทดสอบของผู้สอนตรวจ (หมวด V)

| รหัส | ตรวจ | รองรับด้วย |
|---|---|---|
| V1 | เปิดระบบ · health · ล็อกอิน 4 บัญชี · รหัสผิด · ปกติได้ `OK` | §6.1 §6.2 · `house.png` เทา 128 × 128 → `p10` → `OK` |
| V2–V5 | R1–R4 ค่าขอบ 3 จุด (R3 R4 ใช้ภาพจริง) | §5 · REQUIREMENTS §2.2 |
| V6 | G7 | §5 |
| V7 | G1 · G2 | §4 |
| V8 | G3 · `data-urgent` | §4 · §6.4 |
| V9 | G4 | §4 |
| V10 | G5 | §4 · §6.3 |
| V11 | G6 | §4 |
| V12 | G8 | §6.4 |
| V13 | G9 G10 G11 | §5 |
| V14 | G12 | FR-13 |
| V15 | 30 รายการ → 2 upstream | worker 4 ตัว + `least_conn` |
| V16 | stop `mock-ai-1` → 20 รายการไม่ ERROR | `proxy_next_upstream` + `max_fails` + G5 |
| V17 | `BUG_MODE=1` ตก ≥ 3 กติกา | `BUGS-SECRET.md` |

### 6.6 หน้าจอ (แนวทางให้ทุกบล็อกทำหน้าตาเหมือนกัน)

ยึดโครงและสไตล์ของ SiteSafe Inspect ในบทเรียน (`03_week03/03_Agent_Team_End_to_End/01_sitesafe_inspect/code_reference/app/`) · ไม่ทำ dark mode · ไม่ทำ responsive มือถือ · ข้อความภาษาไทย

| ส่วน | กำหนด |
|---|---|
| แถบบน (ทุกหน้า หลังล็อกอิน) | พื้นเข้ม `#111827` · ชื่อระบบ **StormEye** + ป้ายโหมด (`MOCK` / `GPU`) · เมนูตามบทบาท · มุมขวาแสดงชื่อผู้ใช้ บทบาท หน่วยงาน และปุ่มออกจากระบบ |
| สีหลัก | น้ำเงินพายุ `#1d4ed8` (ปุ่มหลัก ลิงก์ ไฮไลต์) |
| เมนูตามบทบาท | ผู้ส่งงาน: ส่งงาน · ผล · ผู้ตรวจทาน: ผล · รายงานรายวัน · ผู้ดูแลระบบ: สถานะระบบ (เมนูที่ไม่มีสิทธิ์ไม่แสดง) |
| ป้ายสถานะ | `OK` เขียว `#16a34a` · `WARN` เหลือง `#ca8a04` · `ALERT` แดง `#dc2626` · `INVALID` เทา `#6b7280` · `ERROR` ม่วง `#7c3aed` · `QUEUED`/`PROCESSING` ฟ้าอ่อน |
| `/login` | การ์ดกลางจอ · ชื่อระบบ · ช่องชื่อผู้ใช้ รหัสผ่าน ปุ่มเข้าสู่ระบบ · ข้อความผิดสีแดงใต้ปุ่ม |
| `/submit` | หัวข้อ + คำอธิบายกติกา (1–30 ภาพ · JPG/PNG ≤ 5 MB · ด่วน ≤ 5) · ปุ่มเลือกไฟล์หลายไฟล์ · จำนวนที่เลือก · checkbox ด่วน · ปุ่มส่ง · กล่อง error สีแดง (แสดง `Retry-After` เป็นวินาทีเมื่อได้ 429) |
| `/results` | ตารางเดียวไม่แบ่งหน้า ใหม่อยู่บน · คอลัมน์: ไฟล์ · หน่วยงาน · ด่วน · label · โอกาสเสียหาย `p_pct` % · สรุป `summary_th` · สถานะ (ป้าย) · สถานะเดิม (ถ้าแก้) · seq · ครั้งที่ส่ง · upstream · ปุ่ม "แก้ผล" ท้ายแถว (ผู้ตรวจทาน) · รีเฟรชเองทุก 2 วินาทีขณะมีรายการค้าง |
| กล่องแก้ผล | modal · เลือกสถานะใหม่ · ช่องเหตุผล (แสดงจำนวนตัวอักษร / 10) · ปุ่มบันทึก · ข้อความผิดสีแดง · ใต้กล่องแสดงประวัติการแก้ |
| `/report` | ช่องวันที่ + ปุ่มวันก่อน/ถัดไป · การ์ดสรุป 3 ใบ · ตาราง 1 แถวต่อหน่วยงาน (ยอดรวม · OK · WARN · ALERT · INVALID · ERROR · อัตราปกติ) · แถวที่ต่ำกว่าเกณฑ์ 50.0 พื้นแดงอ่อนและตัวเลขแดง · ปุ่มดาวน์โหลด CSV |
| `/telemetry` | การ์ด `telemetry-pending` · ตาราง upstream (ที่อยู่ · ป้าย up เขียว / down แดง · จำนวนคำตอบ · เวลาคำตอบล่าสุด) · รีเฟรชทุก 2 วินาที |
| `/batches/[id]` | หลังส่งสำเร็จพาไปหน้านี้ · การ์ด `batch-summary`: ป้ายจำนวนต่อสถานะ + รายการ 3 อันดับ (อันดับ · ภาพย่อ · `p_pct` · `summary_th`) · ตารางรายการของชุด |
| `build-stamp` | แถบท้ายทุกหน้า ตัวอักษร monospace เล็ก สีเทา: `hw-19b-w4rzne · AI_MODE · commit · UTC เวลา · instance` · ต้องเห็นในทุกเฟรมของ GIF |

## 7. โหมด GPU (ระยะ M และ C)
- เครื่อง 1 เครื่อง GPU รุ่นเดียวกัน 2 ใบ VRAM ≥ 24 GB · label `hw-19b-w4rzne` · image `pytorch/pytorch:*-cuda12.x-cudnn9-runtime` · ติดตั้ง vLLM แล้วใช้ `warmup_steps` แทน `warmup_ratio` (transformers รุ่น 5) · ตรวจ `nvidia-smi` ว่าไม่มี `VLLM::EngineCore` ค้างก่อนเทรนหรือเปลี่ยนแบบ
- เทรน: LoRA DDP 2 GPU (`torchrun --nproc_per_node 2`) · สำรอง 1 GPU · seed `2356276125` · ช่วง `train` ≤ 45 นาทีตามแผน · `summary_th` เป้าหมายจากแม่แบบ 4 แบบต่อ label (อธิบายใน `DATA-CARD.md`)
- Serving แบบที่ 3: `vllm serve Qwen/Qwen3-VL-2B-Instruct --served-model-name base --enable-lora --lora-modules stormeye=<adapter>` 1 replica ต่อ GPU (`CUDA_VISIBLE_DEVICES=0` → `8001` · `=1` → `8002`) · `--max-num-seqs 256` · `--gpu-memory-utilization 0.90` · Baseline เรียกด้วย `model: "base"` (ไม่ใส่ adapter) ผ่าน server เดียวกัน
- แบบที่ 1: replica เดียวบน GPU 0 `--max-num-seqs 1` · แบบที่ 2: replica เดียวบน GPU 0 Continuous Batching
