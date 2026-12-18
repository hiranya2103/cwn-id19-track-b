# PLAN · cwn19b

**โจทย์:** สร้างระบบ StormEye (การบ้าน CWN ข้อ 6 · แทร็ก B · ป้ายเครื่อง hw-19b-w4rzne) ตามเอกสาร /workspace/cwn-id19-track-b/hw/docs/ (REQUIREMENTS.md · DESIGN.md · TEST-DATA.md · BUGS-SECRET.md) และโจทย์ /workspace/_ref/spec/README.md + /workspace/_ref/spec/problems/06_stormeye.md · ประหยัดแรง: แกนเว็บ (ล็อกอิน · Outbox · Dispatcher G4 G5 · G6 · report · telemetry · build-stamp · test API) ทำเสร็จแล้วในข้อ A ที่ /workspace/plans/cwn19a/app (อ่านได้ ห้ามแก้) ให้คัดลอกมาดัดแปลงเฉพาะส่วนที่ต่าง: API แบบ vLLM chat completions + logprobs → p_pct · คำนวณ S W P_px จากภาพจริง (sharp) · R1–R4 ของข้อ 6 · หน้า /batches/[id] กับ batch-summary · mock-ai แบบ OpenAI · พอร์ต upstream 8001/8002 · ส่วนเครื่องเช่า: LoRA Qwen3-VL-2B-Instruct · vLLM 1 replica ต่อ GPU · วัดชุดลับ · loadgen TTFT/speed · failover · dashboard · โค้ดอ้างอิง /workspace/_ref/receiptdesk · /workspace/_ref/lab2_vlm · /workspace/_ref/lab7_llm_serving_lb · กติกาบังคับ: data-testid ตาม DESIGN.md §6.4 · หน้าตาตาม §6.6 (สีหลัก #1d4ed8) · LF · ห้าม key จริงในไฟล์ · ห้าม Server Action สำหรับส่งชุด · ห้ามเปิดภาพชุดวัดผลลับ · ทุกไฟล์อยู่ใต้ app/ ตามโครง hw/app

วางแผนเมื่อ 17/12/2026 17:30 · MAX_AGENTS 6 · บัญชี cyolo1, cyolo2, cyolo3, cyolo4, cyolo5, yolo1, yolo2, yolo3, yolo4, yolo5 · ตัวปรับเวลา k (ยังไม่มี calib.json → k=1)

> แผนนี้ยังไม่ได้รันจริง — KC-QUEST เลือกบัญชีจากโควตา แล้วจำลองเวลาตาม dependency

## 1) โควตาของแต่ละบัญชี

| บัญชี | แพลน | ใช้ไป 5 ชม. | ใช้ไปสัปดาห์ | headroom | รีเซ็ต/หมดอายุ (ชม.) | U | slot | ที่มา |
|---|---|---|---|---|---|---|---|---|
| cyolo1 | free | 0% | 0% | **100%** | 53.8 | 0.308 | 3 | team.py quota |
| cyolo2 | free | 0% | 0% | **100%** | 53.8 | 0.308 | 3 | team.py quota |
| cyolo3 | free | 0% | 0% | **100%** | 53.8 | 0.308 | 3 | team.py quota |
| cyolo4 | free | 0% | 0% | **100%** | 53.8 | 0.308 | 3 | team.py quota |
| cyolo5 | free | 0% | 0% | **100%** | 53.8 | 0.308 | 3 | team.py quota |
| yolo1 | default | 78% | 70% | **22%** | 62.5 | 0.277 | 2 | team.py quota |
| yolo2 | default | 78% | 70% | **22%** | 62.5 | 0.277 | 2 | team.py quota |
| yolo3 | default | 78% | 70% | **22%** | 62.5 | 0.277 | 2 | team.py quota |
| yolo4 | default | 78% | 70% | **22%** | 62.5 | 0.277 | 2 | team.py quota |
| yolo5 | default | 78% | 70% | **22%** | 62.5 | 0.277 | 2 | team.py quota |


## 2) DAG + สกิล + บัญชี

![DAG](dag.png)

**สายวิกฤต:** B01 → B03 → B09 → B10 → B11 · ยาว 9.6M tok

## 3) ตารางแจกงาน (เหตุผล KC-QUEST ทุกบล็อก)

| บล็อก | สกิล | ชื่อ | ขนาด · c | รอ | rank | บัญชี (บทบาท) | เริ่ม–จบ (นาที) | เหตุผล KC-QUEST |
|---|---|---|---|---|---|---|---|---|
| **B01** | 🧠 yolo | พอร์ตแกนเว็บจากข้อ A | M · 1.5 | – | 9.6 | yolo1 (ทำ) | 0.0–12.5 | ทำ: yolo1 29.1 (U=0.277 F=0.016 S=0.181 S=1.0 L=0.0) · 1.50M ≈ 5ชม. 3.9% / สัปดาห์ 0.49% · อันดับ 2 yolo2 29.1 |
| B08 | 🧠 yolo | สคริปต์เทรน LoRA + วัด validation | L · 3 | – | 6.6 | yolo2 (ทำ) | 0.0–25.0 | ทำ: yolo2 24.2 (U=0.277 F=0.033 S=0.142 S=0.688 L=0.0) · 3.00M ≈ 5ชม. 7.8% / สัปดาห์ 0.98% · อันดับ 2 yolo3 24.2 |
| B06 | 🏆 best_of | โลโก้ StormEye (SVG) | S · 0.6 | – | 3.6 | cyolo1 (ตอบ), cyolo2 (ตอบ), cyolo3 (ตัดสิน) | 0.0–9.8 | ตอบ: cyolo1 31.1 (U=0.308 F=0.002 S=0.984 S=0.262 L=0.0) · 0.60M ≈ 5ชม. 1.56% / สัปดาห์ 0.2% · อันดับ 2 cyolo2 31.1 <br> ตอบ: cyolo2 31.1 (U=0.308 F=0.002 S=0.984 S=0.262 L=0.0) · 0.60M ≈ 5ชม. 1.56% / สัปดาห์ 0.2% · อันดับ 2 cyolo3 31.1 <br> ตัดสิน: cyolo3 31.2 (U=0.308 F=0.001 S=0.995 S=0.262 L=0.0) · 0.18M ≈ 5ชม. 0.47% / สัปดาห์ 0.06% · อันดับ 2 cyolo4 31.2 |
| B07 | ⚙️ cyolo | ข้อมูลทดสอบ make_fixtures | S · 0.6 | – | 3.6 | cyolo4 (ทำ) | 0.0–7.5 | ทำ: cyolo4 31.1 (U=0.308 F=0.002 S=0.984 S=0.262 L=0.0) · 0.60M ≈ 5ชม. 1.56% / สัปดาห์ 0.2% · อันดับ 2 cyolo5 31.1 |
| **B03** | 🧠 yolo | mock-ai แบบ vLLM + nginx โหมดจำลอง | M · 1.5 | B01 | 8.1 | yolo3 (ทำ) | 12.5–25.0 | ทำ: yolo3 26.8 (U=0.277 F=0.016 S=0.181 S=0.844 L=0.0) · 1.50M ≈ 5ชม. 3.9% / สัปดาห์ 0.49% · อันดับ 2 yolo4 26.8 |
| B02 | 🔍 review | กติกา R1–R4 · p_pct จาก logprobs · ค่าจากภาพ · BUG_MODE | S · 0.6 | B01 | 6.6 | yolo4 (ทำ), cyolo5 (ตรวจ) | 12.5–19.7 | ทำ: yolo4 24.6 (U=0.277 F=0.007 S=0.204 S=0.688 L=0.0) · 0.60M ≈ 5ชม. 1.56% / สัปดาห์ 0.2% · อันดับ 2 yolo5 24.6 <br> ตรวจ: cyolo5 34.5 (U=0.308 F=0.001 S=0.995 S=0.482 L=0.0) · 0.18M ≈ 5ชม. 0.47% / สัปดาห์ 0.06% · อันดับ 2 cyolo3 34.4 |
| **B09** | 🧠 yolo | vLLM serving c1 c2 c3 · วัดชุดลับ · loadgen TTFT · failover | L · 3 | B03 | 6.6 | yolo5 (ทำ) | 25.0–50.0 | ทำ: yolo5 24.2 (U=0.277 F=0.033 S=0.142 S=0.688 L=0.0) · 3.00M ≈ 5ชม. 7.8% / สัปดาห์ 0.98% · อันดับ 2 yolo4 23.9 |
| B04 | 🧠 yolo | รับชุดคำนวณภาพ + Dispatcher เรียก chat completions | M · 1.5 | B02, B03 | 6 | yolo4 (ทำ) | 25.0–37.5 | ทำ: yolo4 23.2 (U=0.277 F=0.016 S=0.165 S=0.625 L=0.0) · 1.50M ≈ 5ชม. 3.9% / สัปดาห์ 0.49% · อันดับ 2 yolo1 22.9 |
| B05 | 🧠 yolo | หน้า results · batches/[id] · submit | M · 1.5 | B04 | 4.5 | yolo1 (ทำ) | 37.5–50.0 | ทำ: yolo1 20.6 (U=0.277 F=0.017 S=0.142 S=0.469 L=0.0) · 1.50M ≈ 5ชม. 3.9% / สัปดาห์ 0.49% · อันดับ 2 yolo3 20.6 |
| **B10** | 🧠 yolo | dashboard + runbook ข้อ B | S · 0.6 | B08, B09 | 3.6 | yolo3 (ทำ) | 50.0–55.0 | ทำ: yolo3 19.3 (U=0.277 F=0.007 S=0.165 S=0.375 L=0.0) · 0.60M ≈ 5ชม. 1.56% / สัปดาห์ 0.2% · อันดับ 2 yolo4 19.1 |
| **B11** | 🧠 yolo | รวม + ทดสอบจาก clone ใหม่ | L · 3 | B05, B06, B07, B10 | 3 | yolo3 (ทำ) | 55.0–80.0 | ทำ: yolo3 17.7 (U=0.277 F=0.033 S=0.087 S=0.312 L=0.0) · 3.00M ≈ 5ชม. 7.8% / สัปดาห์ 0.98% · อันดับ 2 yolo4 17.7 |

## 4) Gantt แผน

![Gantt](gantt-plan.png)

## 5) รอบแจกงาน

| นาทีที่ | บล็อกที่เริ่ม |
|---|---|
| 0 | B01→yolo1, B08→yolo2, B06→cyolo1+cyolo2+cyolo3, B07→cyolo4 |
| 12.5 | B03→yolo3, B02→yolo4+cyolo5 |
| 25 | B09→yolo5, B04→yolo4 |
| 37.5 | B05→yolo1 |
| 50 | B10→yolo3 |
| 55 | B11→yolo3 |

## 6) สรุป

- บล็อก 11 · แจกได้ 11 · agent พร้อมกันสูงสุด 6/6
- เวลาประมาณ 80.0 นาที (แท่ง Gantt) · ไฟล์ผลของทีม: `/workspace/plans/cwn19b/app/`

ต่อไป: `dagplan.py export cwn19b` → `dagplan.py run cwn19b` → `dagplan.py report cwn19b`
