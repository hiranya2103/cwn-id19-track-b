# TEST.md · StormEye (ข้อ 6 · แทร็ก B · ป้ายเครื่อง `hw-19b-w4rzne`)

ผลทดสอบจริงของบล็อก B11 (รวมระบบ + ทดสอบจาก clone ใหม่) วันที่ 2026-12-18 (เวลาไทย) บนเครื่อง Linux (WSL2) · Docker Compose v5.7 · Node 22.23 · Playwright 1.66 (Chromium 1254)

## สรุปเกณฑ์เสร็จ

| เกณฑ์ | ผลจริง | ผ่าน |
|---|---|---|
| clone ใหม่ → `cp .env.example .env` → `docker compose up -d --build` → `GET /api/health` 200 ภายใน 600 วินาที | **74.91 s** (clone #2 = snapshot สุดท้าย) · **81.11 s** (clone #1) · **298.17 s** (clone #2 แบบ `build --no-cache`) | ✅ |
| smoke V1–V17 + TC-SUM-1 เมื่อ `BUG_MODE=0` | **19 passed · 0 failed** (V1–V17 · TC-SUM-1 · TC-SUM-2 · 2.8 นาที) ผ่านทั้ง clone #1 และ clone #2 | ✅ |
| `BUG_MODE=1` ไม่ผ่าน ≥ 3 กติกา | **3 failed**: V3 (R2) · V4 (R3) · V8 (G3) · 16 passed · V17 รายงานว่าตก `R2 R3 G3` | ✅ |
| ไฟล์ LF | ไฟล์ข้อความใน clone 88 ไฟล์ มี CR 0 ไฟล์ (รวม `.sh` · `Dockerfile` · `*.conf.template` · `*.yml` · `*.sql`) | ✅ |
| ไม่มี key จริงในไฟล์ | ไม่พบรูปแบบ key (sk- · ghp_ · AKIA · hf_ · private key · xox) · `AI_API_KEY` มีค่าเดียวคือ `mock-key-change-me` ใน `.env.example` · ที่อื่นใช้ `<AI_API_KEY>` | ✅ |
| `BUG_MODE` อ่านที่ `web/lib/rules.ts` ที่เดียว | `process.env.BUG_MODE` พบเฉพาะ `web/lib/rules.ts:24` | ✅ |
| ส่งชุดด้วย `fetch` → Route Handler (ไม่ใช้ Server Action) | ไม่มี `use server` ใน `web/` · V11 ได้ HTTP 429 + `Retry-After` จริงที่ `POST /api/batches` | ✅ |

ไฟล์ผลดิบอยู่ที่ [`test/evidence/`](test/evidence/): ล็อกเวลาเปิดระบบ (`01*`) · ล็อกและ JSON ของ smoke ทั้งสองโหมด (`02*` · `03*`) · unit test (`04`) · ตรวจ static (`05`) · ภาพหน้า `/batches/[id]` (`06`) · ผลตรวจซ้ำรอบ 10:03 (`07*` · ดู §7)

## 1. เปิดระบบจาก clone ใหม่

สร้างสำเนาแบบเดียวกับ `git clone` คือเอาเฉพาะไฟล์ที่ไม่ติด `.gitignore` จึงไม่มี `.env` · `node_modules` · `.next` · `test/fixtures/out` · `test/fixtures/.deps` · `logs/*.log` สำเนาอยู่ที่ `app/.fresh-clone/app` (ลบทิ้งหลังทดสอบแล้ว) จากนั้นเปิดระบบด้วย 3 คำสั่งของ DESIGN §6.1 โดยไม่แก้ไฟล์ใด ก่อนเปิดได้สั่ง `docker compose down -v` stack เดิมของเรา (`cwn19b-stormeye`) ฐานข้อมูลจึงเริ่มจากว่าง

```bash
# สร้างสำเนา (ทำใน app/ · .fresh-clone/ อยู่ใน .gitignore)
git --git-dir=.fresh-clone/src.git --work-tree=. init -q -b main
git --git-dir=.fresh-clone/src.git --work-tree=. add -A . && git --git-dir=.fresh-clone/src.git --work-tree=. commit -qm snapshot
git clone -q .fresh-clone/src.git .fresh-clone/app

# 3 คำสั่งที่จับเวลา (test/evidence/timed_up.sh <dir> 3431 จับตั้งแต่ cp จน /api/health ตอบ 200)
cd .fresh-clone/app
cp .env.example .env
WEB_PORT=3431 docker compose up -d --build      # บนเครื่องผู้ตรวจไม่ต้องใส่ WEB_PORT (ค่าเริ่ม 3430)
curl http://127.0.0.1:3431/api/health           # → 200 {"status":"ok"}
```

> **พอร์ต:** บนเครื่องนี้พอร์ต 3430 ถูก stack ของข้อ A (project `app`) ใช้อยู่ จึงส่ง `WEB_PORT=3431` เป็นตัวแปรสภาพแวดล้อมให้ `docker compose` ซึ่งไม่ได้แก้ไฟล์ใด ส่วน `.env.example` ยังเป็น `WEB_PORT=3430` ตาม DESIGN §6.1 และ compose ใช้ project `name: cwn19b-stormeye` จึงไม่ชนกับ stack ของข้อ A

| ครั้ง | สำเนา | build cache | `compose up` คืนค่า | `/api/health` 200 |
|---|---|---|---|---|
| 1 | snapshot #1 (89 ไฟล์) | มี base image และ cache บางชั้น · web build ใหม่ | 78.67 s | **81.11 s** ([ล็อก](test/evidence/01a_clone1_up.log)) |
| 2 | snapshot #2 (99 ไฟล์ · สุดท้าย · มีแก้ลำดับ `#` ใน `/batches/[id]` + evidence) | มี cache · web build ใหม่ | 73.25 s | **74.91 s** ([ล็อก](test/evidence/01_fresh_clone_up.log)) |
| 3 | snapshot #2 · `down -v` → `docker compose build --no-cache` → `up -d` | ไม่ใช้ cache ของชั้น build (base image มีในเครื่องแล้ว) | 296.41 s (build + up) | **298.17 s** ([ล็อก](test/evidence/01b_nocache_up.log)) |

หลังเปิดระบบ log ของ web มี `[migrate] schema ok · users = 4` และ `[dispatcher] starting 4 worker(s) → http://nginx:8080/v1/chat/completions` · service ครบ 5 ตัว: `db` (healthy) · `web` (healthy) · `nginx` · `mock-ai-0` · `mock-ai-1` · ล็อก NGINX ออกที่ `app/logs/nginx_access.log` และ `nginx_error.log`

## 2. Smoke test (`test/smoke.spec.ts`) · V1–V17 + TC-SUM-1 · TC-SUM-2

- ใช้ไฟล์จาก `test/fixtures/out` (64 ไฟล์ตาม TEST-DATA.md) สร้างด้วย `python3 test/fixtures/make_fixtures.py` ซึ่งต้องใช้ Pillow · เครื่องนี้ไม่มี Pillow จึงใช้ชุดที่ B07 ติดตั้งไว้ที่ `test/fixtures/.deps` (อยู่ใน `.gitignore`) และ `run-smoke.sh` จะเติม `PYTHONPATH` ให้เองถ้ามีโฟลเดอร์นี้
- ทุก test เริ่มด้วย `POST /api/test/reset` จึงรันแยกข้อได้ (`npx playwright test -g V9`) · รันทีละข้อ (workers 1)
- ส่งชุดผ่านหน้า `/submit` จริง (`submit-files` · `submit-urgent` · `submit-send`) แล้วอ่านรหัส HTTP ของ `POST /api/batches` · ถ้าได้ 201 ต้องถูกพาไป `/batches/[id]` และเห็น `batch-summary` (ทุกชุดที่ส่งสำเร็จในชุดทดสอบตรวจข้อนี้)
- อ่านค่าตาม `data-testid` และแอตทริบิวต์ของ DESIGN §6.4 · V15 อ่าน `logs/nginx_access.log` · V16 สั่ง `docker compose stop mock-ai-1` แล้ว `start` + `restart nginx` คืน · V17 สร้าง web ใหม่ด้วย `BUG_MODE=1` ชั่วคราว ตรวจค่าขอบ R1–R4 G3–G7 ผ่าน API แล้วคืนค่าเดิม

วิธีรัน (หลังเปิดระบบแล้ว):

```bash
cd app/test
npm ci                    # @playwright/test 1.66
./run-smoke.sh 0          # web ใช้ BUG_MODE=0 → คาด 19 passed
./run-smoke.sh 1          # web ใช้ BUG_MODE=1 → คาดตก ≥ 3 กติกา
# ทดสอบ stack ที่อยู่โฟลเดอร์อื่น/พอร์ตอื่น: WEB_PORT=3431 SMOKE_COMPOSE_DIR=<โฟลเดอร์ที่มี docker-compose.yml> ./run-smoke.sh 0
```

`run-smoke.sh` สร้าง fixtures ถ้ายังไม่มี · สั่ง `BUG_MODE=<mode> docker compose up -d --no-deps web` (ไม่แก้ `.env`) · รอ health · รัน Playwright · แล้วคืน web ตามค่าใน `.env` · ผลอยู่ที่ `test/test-results/smoke-bug<mode>.{log,json}`

### 2.1 ผลจริงเมื่อ `BUG_MODE=0` · 19 passed (clone #2 · `run-smoke.sh 0` · 2.8 นาที)

| รหัส | ตรวจ | ค่าที่ได้จริง | ผล |
|---|---|---|---|
| V1 | health · ล็อกอิน 4 บัญชี · รหัสผิด · `house.png` → OK | `/api/health` 200 `{"status":"ok"}` · รหัสผิดได้ `login-error` และยังอยู่ `/login` · staff1/staff2 ไป `/submit` · reviewer1 ไป `/results` · admin1 ไป `/telemetry` · `build-stamp` มี 1 ชิ้นทุกหน้า มี `hw-19b-w4rzne` และ `mock` · `house.png` → `OK` seq 1 attempts 1 upstream `172.19.0.3:8001` · request-id เลขฐาน 16 ยาว 32 ตัว · `answer` = `{"label":"undamaged","p_pct":10,"summary_len":13}` · `summary_th` = `สรุปจำลอง p10` · S 128 · W 0 · P_px 16384 | ✅ |
| V2 | R1 เส้น 40 / 70 | `p39` WARN · `p40` WARN · `p41` WARN · `p69` WARN · `p70` ALERT · `p71` ALERT | ✅ |
| V3 | R2 35–65 | `p34` OK · `p35` WARN · `p36` WARN · `p65` WARN · `p66` WARN | ✅ |
| V4 | R3 ภาพจริง | `p10_cloud59` (W 5900 / P_px 10000) OK · `p10_cloud60` (6000) **OK** · `p10_cloud61` (6100) INVALID | ✅ |
| V5 | R4 ภาพจริง | `p10_w99` (S 99) INVALID · `p10_w100` (S 100) OK · `p10_w101` (S 101) OK | ✅ |
| V6 | G7 | `p90_cloud61` INVALID · `p90_w99` INVALID · `p72_a` ALERT (TC-MOCK-2) · `p39` WARN · `house.png` OK · `data-original-status` เท่ากับ `data-status` ทุกแถว | ✅ |
| V7 | G1 0/1/29/30/31 · G2 | 0 ไฟล์ → 400 · 31 → 400 (ไม่มีแถวใหม่) · 1 → 201 · 29 → 201 · 30 → 201 เสร็จครบใน 3.9 s · 5,242,879 B → 201 · 5,242,880 B → 201 · 5,242,881 B + ภาพปกติ 2 → 400 · `notes.txt` + ภาพ 1 → 400 · `p10.jpg` → 201 OK | ✅ |
| V8 | G3 ด่วน 4/5/6 · `data-urgent` | ด่วน 4 → 201 · ด่วน 5 → 201 · ด่วน 6 → 400 (0 แถว) · `data-urgent="true"` 9 แถว · ปกติเป็น `false` | ✅ |
| V9 | G4 | หยุด Dispatcher → ส่งปกติ 10 + ด่วน 5 + ด่วน 5 → เปิด: เรียงตาม seq ได้ `UUUUNUUUUNUUNNNNNNNN` (ด่วนติดกันสูงสุด 4 · ด่วนทุกรายการได้ seq ก่อนปกติรายการที่ 3 · seq 1..20 ไม่ซ้ำ · ในกลุ่มเรียงตามเวลารับ) · ด่วนล้วน 10 → `UUUUUUUUUU` | ✅ |
| V10 | G5 | `p10_fail2` OK attempts 3 · `p10_poison` ERROR attempts 3 · `p72` ALERT attempts 1 · ปุ่ม `override-open` ของแถว ERROR ถูกปิด | ✅ |
| V11 | G6 | หยุด → 6 × 30 + 19 (P 199) + 1 → 201 · `telemetry-pending` = 200 · +1 (P+n 201) → **429 `Retry-After: 60`** (`submit-error` แสดง 60 · ไม่มีแถวใหม่) · +9 (209) → 429 `Retry-After: 120` · ชุดด่วน 5 → 201 · pending ยัง 200 | ✅ |
| V12 | G8 | `ภาพเมฆหนา` (9) → 400 `override-error` · `␠␠ภาพเมฆหนา␠␠` → 400 · `ภาพเมฆหนา1` (10) → 200 (WARN→OK · `data-original-status` WARN) · `ภาพเมฆหนา12` (11) → 200 (ALERT→WARN) · ประวัติการแก้ 1 รายการ · staff1/admin1 ไม่เห็นปุ่ม และเรียก API แก้ผลได้ 403 | ✅ |
| V13 | G9 G10 G11 | U1: OK 2 · WARN 1 · INVALID 1 → `66.7`/none (total 4) · U2: INVALID 1 · ERROR 1 → `NA` total 2 · CSV หัว `date,unit,total,ok,warn,alert,invalid,error,ok_rate` ค่าตรง `report-row` · แก้ WARN→OK → `100.0` · OK 2 WARN 3 → `40.0`/red · OK 1 WARN 7 → `12.5`/red · OK 3 WARN 3 → `50.0`/**none** · OK 3/16 → `18.8`/red (ปัดครึ่งขึ้น) · OK 3 WARN 2 → `60.0`/none · `report-date` เปิดมาเป็นวันนี้ (Asia/Bangkok) · วันก่อน → 2 แถว `NA` total 0 | ✅ |
| V14 | G12 | staff2 เห็นเฉพาะ U2 · staff1 เห็นเฉพาะ U1 · reviewer1 เห็นทุกหน่วย · staff2 เปิด `/batches/<ชุดของ U1>` ไม่เห็น `batch-summary` หรือแถว · 8 หน้า (admin1 → /submit /results /report /batches/[id] · staff1 → /telemetry /report · reviewer1 → /telemetry /submit) ถูกส่งไป `/login` · 7 API (ไม่ล็อกอิน /api/items · staff1 /api/telemetry /api/report · reviewer1 /api/telemetry · admin1 /api/items · admin1/reviewer1 POST /api/batches) ได้ 403 | ✅ |
| V15 | 30 รายการ → 2 upstream | เสร็จใน 4.2 s · `upstream-row` 2 แถว: `…:8001` = 15 up · `…:8002` = 15 up · `nginx_access.log` 30 บรรทัดของ `/v1/chat/completions` บรรทัดละ 9 ช่อง ลงท้าย `hw-19b-w4rzne` มีทั้งพอร์ต 8001 และ 8002 · request-id ของทุกรายการอยู่ในล็อก | ✅ |
| V16 | stop `mock-ai-1` | รอ 10 s แล้วส่ง 20 รายการ → OK ทั้ง 20 (ไม่มี ERROR) ใน 3.7 s · `…:8002` = `down` · `…:8001` = 20 up | ✅ |
| V17 | `BUG_MODE=1` ตก ≥ 3 กติกา | web ใหม่ด้วย BUG_MODE=1 → ตก **3 กติกา R2 R3 G3**: `p35` ได้ OK (คาด WARN) · `p10_cloud60` ได้ INVALID (คาด OK) · ด่วน 6 ได้ 201 (คาด 400) · R1 R4 G4 G5 G6 G7 ยังถูก · คืน web เป็น BUG_MODE=0 แล้ว health 200 | ✅ |
| TC-SUM-1 | `batch-summary` ของชุด `p10` `p45` `p72` `p90` | ส่งจากหน้า `/submit` แล้วถูกพาไป `/batches/<id>` เอง · จำนวนต่อสถานะ OK 1 · WARN 1 · ALERT 2 · INVALID 0 · ERROR 0 · 3 อันดับ: 1 `p90.png` (90) → 2 `p72.png` (72) → 3 `p45.png` (45) แต่ละแถวแสดง `สรุปจำลอง p<p_pct>` · ตาราง `result-row` ของชุดมี 4 แถวและแอตทริบิวต์ครบตาม §6.4 | ✅ |
| TC-SUM-2 | p_pct เท่ากันเรียงตาม seq | `p72_a` (seq 1) → `p72_b` (seq 2) → `p10` (seq 3) | ✅ |

clone #1 ก็ได้ 19 passed (2.9 นาที) ([ล็อก](test/evidence/02a_clone1_smoke_bug0.log)) และ dev stack ก่อนทำ clone ก็ได้ 19 passed (2.8 นาที)

### 2.2 ผลจริงเมื่อ `BUG_MODE=1` · 3 failed · 16 passed (clone #2 · `run-smoke.sh 1` · 2.5 นาที)

| รหัส | กติกา | ค่าที่ได้ | ค่าที่ถูก | ผล |
|---|---|---|---|---|
| V3 | R2 เส้น `p_pct` = 35 | `p35.png` → **OK** | WARN | ❌ ตก |
| V4 | R3 เส้นเมฆ 60% | `p10_cloud60.png` (W 6000 / P_px 10000) → **INVALID** | OK | ❌ ตก |
| V8 | G3 เส้นชุดด่วน 5 | ชุดด่วน 6 ภาพ → **201 รับเข้าคิว** | 400 ปฏิเสธทั้งชุด | ❌ ตก |
| V1 V2 V5–V7 V9–V16 · TC-SUM-1 · TC-SUM-2 | — | ตรงข้อกำหนด | — | ✅ |
| V17 | ตก ≥ 3 กติกา | R2 R3 G3 | ≥ 3 | ✅ |

จุดที่ยังถูกใน BUG_MODE=1 ตรงกับที่คาด: `p34` OK · `p36` WARN · `p10_cloud59` OK · `p10_cloud61` INVALID · ด่วน 4/5 → 201 · R1 R4 G4 G5 G6 · หลังจบ `run-smoke.sh 1` web กลับไปใช้ค่าใน `.env` (`docker compose exec web printenv BUG_MODE` → `0`) · clone #1 ได้ผลเหมือนกันคือ 3 failed (V3 V4 V8) และ 16 passed

## 3. Unit test ของกติกา (`web/lib/rules.test.ts`)

ไฟล์ทดสอบต้องใช้ `sharp` แต่เครื่องนี้ไม่มี `web/node_modules` จึงคัดลอก `web/lib` เข้าไปใน container `web` ที่มี `sharp` อยู่แล้ว (`/app/_ut/lib`) รันเสร็จแล้วลบออก ([ล็อก](test/evidence/04_unit_rules.log))

```text
BUG_MODE=0 node --test lib/rules.test.ts   → tests 67 · pass 67 · fail 0
BUG_MODE=1 node --test lib/rules.test.ts   → tests 67 · pass 64 · fail 3
   not ok  TC-R2-2 p35.png (128×128 ขาว 0 แถว · p35) → WARN
   not ok  TC-R3-2 p10_cloud60.png (100×100 ขาว 60 แถว · p10) → OK
   not ok  TC-G3-3 ชุดด่วน 6 ภาพ → ปฏิเสธ
```

## 4. ตรวจแบบ static ([ล็อก](test/evidence/05_static_checks.log))

| ส่วน | วิธีตรวจ | ผล |
|---|---|---|
| LF | ไฟล์ข้อความทุกไฟล์ใน clone (88 ไฟล์) นับ CR · `.gitattributes` บังคับ `eol=lf` ให้ `*.sh` `Dockerfile` `*.conf` `*.template` `*.yml` `*.sql` | ✅ CR = 0 ทุกไฟล์ |
| Python 9 ไฟล์ (`ai/train` · `ai/loadgen` · `dashboard` · `mock-ai` · `test/fixtures`) | parse ด้วย `ast` | ✅ ทุกไฟล์ |
| `*.sh` 5 ไฟล์ (`dashboard/make_mp4.sh` · `nginx/` · `web/` · `test/run-smoke.sh` · `test/evidence/timed_up.sh`) | `bash -n` | ✅ |
| secret | สแกนรูปแบบ key ทั้ง repo | ✅ ไม่พบ · มีแค่ `AI_API_KEY=mock-key-change-me` (ค่าโหมดจำลอง) |

ส่วนเครื่องเช่า (เทรน LoRA · vLLM · วัดชุดลับ · loadgen · failover · dashboard จับภาพ) **ไม่ได้รันจริง** เพราะเครื่องนี้ไม่มี GPU ตรวจได้แค่ syntax ส่วน `dashboard/capture.py` ต้องใช้ Python Playwright ซึ่งติดตั้งในเครื่องนี้ไม่ได้ (B10 บันทึกไว้) จึงต้องรันตาม `ai/RUNBOOK.md` บนเครื่องเช่า

## 5. สิ่งที่ B11 แก้/เพิ่มเพื่อรวมระบบ

| ไฟล์ | การแก้ | เหตุผล |
|---|---|---|
| `web/app/submit/SubmitForm.tsx` | ได้ 201 แล้วสั่ง `window.location.assign('/batches/<batch_id>')` | §6.4 กำหนดว่า "ส่งสำเร็จแล้วพาไป `/batches/[id]`" (B05 แจ้งไว้บนกระดาน) |
| `test/fixtures/make_fixtures.py` | เพิ่ม `p10.png` (เทา 128 × 128) ทั้งในขั้นสร้างและขั้น `--check` | TC-SUM-1 และ TC-SUM-2 ต้องใช้ (B04 แจ้งไว้) · ได้ fixture 64 ไฟล์ |
| `web/app/batches/[id]/page.tsx` | คอลัมน์ `#` แสดง `pos` ตรง ๆ (เดิมเป็น `pos + 1` แต่ `pos` เริ่มที่ 1 อยู่แล้ว จึงเริ่มนับที่ 2) · ชื่อไทยของ ALERT = `เสียหายสูง` (เดิมเป็น `เติมด่วน` ที่ติดมาจากข้อ A) | หน้าตาถูกต้อง |
| `web/app/results/ResultsTable.tsx` | ชื่อไทยของ ALERT = `เสียหายสูง` | เหมือนข้างบน |
| `nginx/nginx.conf.template` | `fail_timeout=10s` → `30s` | ให้ตรง DESIGN §3 ("โหมดจำลองใช้ไฟล์เดียวกัน") ตามที่ B03 แจ้งไว้บนกระดาน · V16 ยังผ่าน (3.7 s) |
| `.gitignore` | เพิ่ม `test/fixtures/.deps/` | ไม่ commit Pillow ที่เป็นไฟล์ binary ขนาด 22 MB |
| `test/smoke.spec.ts` (ใหม่) | V1–V17 + TC-SUM-1 + TC-SUM-2 ของ StormEye | ดัดแปลงจากชุดของข้อ A: ใช้ fixture `p<p_pct>` · R1–R4 ของข้อ 6 · พอร์ต 8001/8002 · `/v1/chat/completions` · ตรวจการพาไป `/batches/[id]` และ `batch-summary` |
| `test/run-smoke.sh` | ปรับให้ใช้กับ StormEye · `SMOKE_COMPOSE_DIR` / `WEB_PORT` / `SMOKE_BASE_URL` · ใช้ Pillow จาก `fixtures/.deps` · คืน exit code ของ Playwright จริง (`PIPESTATUS`) | รันกับ stack ที่อยู่โฟลเดอร์อื่นหรือพอร์ตอื่นได้ |
| `test/evidence/timed_up.sh` (ใหม่) | จับเวลา 3 คำสั่งตั้งแต่ `cp` จน health 200 | หลักฐานของ NFR-08 |

## 6. ข้อสังเกต

- `build-stamp` แสดงเป็น `hw-19b-w4rzne · mock · dev · <UTC> · local` · ค่า commit เป็น `dev` เพราะ build context `web/` ไม่มี `.git` · ใส่ commit จริงได้ด้วย `GIT_COMMIT=$(git rev-parse --short HEAD) docker compose up -d --build`
- `data-upstream` เป็น IP:พอร์ตภายใน docker network ตามที่ NGINX ส่งมาใน `X-Upstream` (เช่น `172.19.0.3:8001`) · พอร์ต 8001 = `mock-ai-0` (GPU 0) และ 8002 = `mock-ai-1` (GPU 1)
- เวลาเปิดระบบวัดบนเครื่องที่มี base image อยู่แล้ว (`postgres:16-alpine` · `node:22-bookworm-slim` · `nginx:1.27-alpine` · `python:3.12-slim`) · ถ้าไม่ใช้ cache เลยใช้เวลา 298 s ซึ่งยังต่ำกว่า 600 s · เครื่องที่ต้องดึง image ครั้งแรกจะใช้เวลาเพิ่มตามความเร็วเน็ต
- หลังทดสอบเสร็จ stack `cwn19b-stormeye` เปิดใหม่จากโฟลเดอร์ `app/` ที่ `http://127.0.0.1:3431` (`WEB_PORT=3431 docker compose up -d`) และลบสำเนา `.fresh-clone/` แล้ว

## 7. ตรวจซ้ำอิสระ (2026-12-18 10:03–10:12 · B11 รับต่อบนบัญชี yolo5)

รอบก่อนเขียนไฟล์นี้เสร็จตอน 10:00 แต่หมดโควตาก่อนส่งคำตอบสุดท้าย จึงทดสอบซ้ำทั้งชุดอีกครั้ง ไฟล์ต้นทางไม่มีอะไรเปลี่ยนหลัง snapshot #2 (09:44) และไม่ได้แก้โค้ดใดเพิ่มในรอบนี้

1. สั่ง `docker compose -p cwn19b-stormeye down -v` (ฐานข้อมูลเริ่มจากว่าง) → สร้างสำเนาด้วยวิธีเดียวกับ §1 (101 ไฟล์ · ไม่มี `.env` · `node_modules` · `fixtures/out` · `.deps`)
2. `test/evidence/timed_up.sh .fresh-clone/app 3431` ได้ **`/api/health` 200 ที่ 18.10 s** (`compose up` คืนค่าที่ 16.43 s) · รอบนี้ใช้ build cache ทุกชั้นเพราะโค้ดไม่เปลี่ยน ส่วนกรณีไม่ใช้ cache ดูครั้งที่ 3 ใน §1 (298.17 s) ([ล็อก](test/evidence/07_reverify_clone_up.log))
3. `WEB_PORT=3431 SMOKE_COMPOSE_DIR=.fresh-clone/app test/run-smoke.sh 0` ได้ **19 passed · 0 failed (2.4 นาที)** · exit 0 · V17 รายงาน `BUG_MODE=1 ตก 3 กติกา: R2 R3 G3` ([ล็อก](test/evidence/07_reverify_smoke_bug0.log))
4. `… test/run-smoke.sh 1` ได้ **3 failed (V3 R2 · V4 R3 · V8 G3) · 16 passed (2.8 นาที)** · exit 1 · หลังจบ web กลับเป็น `BUG_MODE=0` ([ล็อก](test/evidence/07_reverify_smoke_bug1.log))
5. ตรวจ static บนสำเนา: ไฟล์ข้อความ 99 ไฟล์ มี CR **0** · ไม่พบรูปแบบ key · `AI_API_KEY=` มีที่เดียวคือ `.env.example` (`mock-key-change-me`) · `process.env.BUG_MODE` มีเฉพาะ `web/lib/rules.ts:24` · ไม่มี `use server`
6. ลบ stack ของสำเนาและโฟลเดอร์ `.fresh-clone/` แล้วเปิด stack `cwn19b-stormeye` ใหม่จาก `app/` (`WEB_PORT=3431 docker compose up -d`) · health 200 · ไม่ได้แตะ stack ของข้อ A (project `app` · พอร์ต 3430)

ผลตรงกับ §1–§4 ทุกข้อ เกณฑ์เสร็จของ B11 ผ่านครบ
