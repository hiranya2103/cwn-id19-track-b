# RUNBOOK · วันเช่าเครื่อง GPU (StormEye · แทร็ก B · ข้อ 6 · ป้ายเครื่อง `hw-19b-w4rzne`)

ลำดับคำสั่งตั้งแต่ก่อนเช่าจนลบเครื่อง ทำตามลำดับ ห้ามข้าม · อ้างอิง README ของโจทย์ (ระบบหลักฐาน ขั้นที่ 1–7 · ระยะ M · C · E) · เครื่องมือ AI อยู่ใน `ai/train/*.py` และ `ai/loadgen/loadgen.py` (ไฟล์เดียวทำ serve · eval · capacity · failover · summarize)

- **【R】** = พิมพ์บนเครื่องที่เช่า · **【L】** = พิมพ์บนเครื่องเรา
- ค่าที่ต้องแทน: `<NONCE>` (12 ตัว จาก Google Sheet) · `<HOST>` `<PORT>` (ssh ของ Vast.ai) · `<ID>` (instance id) · `<owner>`
- ค่าลับ (`GH_EVIDENCE_TOKEN` · `AI_API_KEY` · `HF_TOKEN`) พิมพ์ใน shell หรือใส่ใน `~/hw/.env` (mode 600) เท่านั้น ห้ามเขียนลงไฟล์ใน repository · ในเอกสารนี้ใช้ `<AI_API_KEY>`
- กฎทองของหลักฐาน: **recorder เปิดก่อนงานอื่น** · **`echo <phase> > ~/hw/PHASE` ก่อนเริ่มทุกช่วง** · ไฟล์ผลเขียนลง `~/hw/results/` ขณะรันเท่านั้น · ห้ามแก้ไฟล์ใน `results/` หลังเขียนเสร็จ · ห้าม push `evidence-live` จากเครื่องเราจนกว่า recorder จะปิด
- งบเวลา: `train` ≤ 60 นาที (`train_lora.py --max-minutes` หยุดเองที่ 40 นาที) · `eval` ≤ 60 นาที (นับจาก heartbeat แรกถึงสุดท้ายของช่วง)
- **GPU ต้องว่างก่อนเปลี่ยนแบบทุกครั้ง** (เทรน → vLLM · c1 → c2 → c3 → failover): vLLM ทิ้ง `VLLM::EngineCore` ค้างได้หลัง parent ตาย ให้ตรวจด้วย 【ตรวจ GPU ว่าง】 ด้านล่างก่อนทุกขั้นที่ระบุ
- ห้ามเปิดดูภาพในชุดวัดผลลับ (`hidden_eval/`) · ห้ามใส่ใน `results/`

【ตรวจ GPU ว่าง】 (ใช้ซ้ำหลายจุด · พิมพ์บนเครื่องที่เช่า):

```bash
python3 ~/hw/app/ai/loadgen/loadgen.py serve status          # health ของ :8001 :8002 + gpu_procs ของแต่ละ GPU
pgrep -af 'VLLM::EngineCore|vllm serve' || echo "no vllm process"
nvidia-smi --query-compute-apps=gpu_uuid,pid,used_memory --format=csv    # ต้องไม่มีแถวเลย
# ถ้ามีค้าง: serve down (SIGTERM → SIGKILL ทั้ง process group + process ค้างบน GPU นั้น) แล้วตรวจซ้ำ
python3 ~/hw/app/ai/loadgen/loadgen.py serve down
pkill -f 'VLLM::EngineCore' || true; sleep 5
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader       # ทั้ง 2 ใบ ≤ ~10 MiB
```

| ช่วง (`phase`) | งาน | ไฟล์ที่ต้องเกิดใน `~/hw/results/` |
|---|---|---|
| — (ก่อนเช่า) | ชุด T0 · branch `evidence-live` · token · storage state ของ Vast.ai | — |
| `setup` | recorder · โค้ด · ข้อมูล · dashboard + tunnel + capture | `train/split.json` |
| `train` | M2 เทรน LoRA + timelapse `train_*.jpg` | `train/train-log.csv` `val-log.csv` `train-config.json` `weights/` `curves.png` `model-card.json` |
| `eval` | M3 + C2 + timelapse `eval_*.jpg` · ทำ `train.mp4` `eval.mp4` | `train/val_predictions.jsonl` · `quality/baseline_predictions.jsonl` `predictions.jsonl` |
| `serve` | C1 ต่อเว็บโหมด GPU · `gpu-e2e.gif` | `deploy/E2E.md` (เขียนบนเครื่องเรา) |
| `load` | C3 แบบ c1 c2 c3 · `gpu-load.gif` | `serving/loadgen_raw.jsonl` `nginx_access.log` `nginx_error.log` `summary.json` |
| `failover` | C4 · `gpu-failover.gif` | `serving/failover_timeline.json` |
| `teardown` | เก็บไฟล์ · ปิด recorder · ลบเครื่อง · ปิดงาน | — |

---

## 0 · ก่อนเช่า (ทำให้เสร็จก่อนวันเช่า) 【L】

```bash
# 0.1 ชุด T0: recorder.py + hidden_eval/ ของข้อ 6 (ห้ามเปิดดูภาพในชุดวัดผลลับ)
sha256sum recorder.py        # ต้องได้ 954d3c36115e00a9f0d90f5f1024283e3d6addc6126e3ac0ead50517545d4f3a
# 0.2 branch evidence-live (ไม่มีประวัติร่วมกับ main) · push 1 ครั้ง
git switch --orphan evidence-live
mkdir -p evidence/live && echo "hw-19b-w4rzne" > evidence/live/TAG
git add evidence/live/TAG && git commit -m "evidence-live: init" && git push -u origin evidence-live
git switch main
# 0.3 fine-grained token `hw-evidence-19b` (repo นี้เท่านั้น · Contents: Read and write · 7 วัน) -> เก็บใน .env ของเครื่องเรา
# 0.4 Playwright + storage state ของ Vast.ai (เก็บนอก repository · ห้ามคัดลอกขึ้นเครื่องที่เช่า)
pip install playwright && python3 -m playwright install chromium
python3 app/dashboard/capture.py login          # ล็อกอินในหน้าต่างจริง -> ~/.config/stormeye/vast_state.json (mode 600)
# 0.5 ซ้อม dashboard ด้วยข้อมูลตัวอย่าง (ต้องเห็นครบ 4 ช่อง)
python3 app/dashboard/server.py sample --port 8770 &          # เปิด http://127.0.0.1:8770/
python3 app/dashboard/capture.py run --no-upload --no-vast --phase train --count 3 --interval 5
python3 app/dashboard/capture.py check                        # ทุกภาพ <= 150 KB และกว้าง 1280
mv app/dashboard/runtime /tmp/runtime-sample-$(date +%s)      # ย้ายภาพซ้อมออก ไม่งั้นเลขภาพจริงจะไม่เริ่มที่ 0001
kill %1
# 0.6 เว็บโหมดจำลองผ่าน (docker compose up -d --build · stack cwn19b-stormeye พอร์ต 3431) · นำ GPU ไปใช้เมื่อพร้อมเท่านั้น
```

## 1 · เช่าเครื่อง 【L】

```bash
# GPU รุ่นเดียวกัน 2 ใบ VRAM >= 24 GB · image pytorch/pytorch:<รุ่น>-cuda12.x-cudnn9-runtime (ไม่ใช้ vastai/pytorch)
# label = hw-19b-w4rzne · เปิดพอร์ต 8080 (NGINX สำหรับเว็บโหมด GPU) · เช่าครั้งเดียวต่อเนื่องถึงจบระยะ C
# คำสั่ง 【L】 ทุกตัวอยู่ใน ai/rent.sh (รันจาก Git Bash บน Windows ได้ ไม่ต้องมี rsync / jq) · รันที่โฟลเดอร์ hw/
export RENT_SSH=root@<HOST> RENT_SSH_PORT=<PORT> RENT_SSH_KEY=<path ของ key> VAST_ID=<ID>   # capture.py อ่าน RENT_* ชุดเดียวกัน
bash app/ai/rent.sh json start                 # vast_instance_start.json (ตัดค่าลับแล้ว) -> ~/ ของเครื่อง
bash app/ai/rent.sh put <t0_kit>/recorder.py   # recorder.py ต้องอยู่บนเครื่องก่อนข้อ 2.1 · json วางใน evidence/live หลัง clone (ข้อ 2.2)
```

## 2 · `setup` 【R】 — recorder ก่อนทุกอย่าง

```bash
# 2.1 recorder เป็นงานแรก (ก่อน apt · pip · ดาวน์โหลดใด ๆ)
command -v git || (apt-get update && apt-get install -y git)
export NONCE=<NONCE>
export GH_EVIDENCE_TOKEN=github_pat_...        # พิมพ์ใน shell ไม่เขียนลงไฟล์
git clone --branch evidence-live --single-branch \
  https://x-access-token:${GH_EVIDENCE_TOKEN}@github.com/<owner>/cwn-id19-track-b.git ~/evidence
mkdir -p ~/hw/results && echo setup > ~/hw/PHASE
nohup python3 ~/recorder.py --nonce "$NONCE" --examinee 19b \
  --repo ~/evidence --watch ~/hw/results --phase-file ~/hw/PHASE > ~/recorder.log 2>&1 &
echo $! > ~/recorder.pid
tail -n 3 ~/recorder.log                       # ต้องเห็น heartbeat แรก
# 2.2 ไฟล์เริ่มเครื่อง
mv ~/vast_instance_start.json ~/evidence/evidence/live/
```

【L】 คัดลอกโค้ดและชุดวัดผลลับขึ้นเครื่อง (ไม่เปิดดูภาพ · ไม่ใส่ใน `results/`):

```bash
bash app/ai/rent.sh push <โฟลเดอร์ที่แตก hidden_eval_p06_stormeye.zip> hidden_eval     # จำนวนไฟล์สองฝั่งต้องเท่ากัน
```

【R】 ติดตั้งและตรวจเครื่อง:

```bash
echo "$NONCE" > ~/hw/NONCE                     # dashboard มุมจอและ loadgen อ่านจากไฟล์/ตัวแปรนี้ (ไม่ใช่ค่าลับ)
umask 077; printf 'AI_API_KEY=%s\n' '<AI_API_KEY>' > ~/hw/.env; umask 022
apt-get update && apt-get install -y nginx ffmpeg jq curl
pip install vllm peft transformers pillow datasets matplotlib     # ใช้รุ่นที่เข้ากับ torch ของ image · ตรวจ import ก่อนไปต่อ
python3 -c "import torch;print(torch.cuda.is_available(), torch.cuda.device_count())"   # ต้องได้ True 2
nvidia-smi
cd ~/hw/app
export HF_TOKEN=...                            # พิมพ์ใน shell (ถ้าชุดข้อมูลต้องใช้)
python3 ai/train/prepare.py                    # -> ~/hw/data/stormeye + results/train/split.json
python3 ai/train/prepare.py --check
# dashboard ฝั่งเครื่องที่เช่า (อ่านอย่างเดียว · ฟังที่ 127.0.0.1 เท่านั้น)
nohup python3 dashboard/server.py remote --port 8765 > ~/dashboard-remote.log 2>&1 &
echo $! > ~/dashboard-remote.pid
```

【L】 tunnel + dashboard + capture (เปิดค้างไว้ตลอดจนจบช่วง `eval`):

```bash
bash app/ai/rent.sh tunnel    # nvidia-smi / log / phase
python3 app/dashboard/server.py local --port 8770 --remote http://127.0.0.1:8765 &
#   เปิด http://127.0.0.1:8770/ ตรวจ: ช่อง 2 อายุ <= 5 s · มุมจอมี nonce · sha ของ ~/evidence · phase = setup · tag = hw-19b-w4rzne
nohup python3 app/dashboard/capture.py run > capture.log 2>&1 &
#   ช่วง setup ยังไม่จับภาพ (log: "phase is 'setup': not capturing") · ช่อง 1 ได้ภาพ Vast.ai ทุก 60 s
#   ตรวจภาพ Vast.ai ที่ dashboard/runtime/vast_latest.jpg: อีเมล ยอดเงิน key ต้องเบลอ · ป้ายเครื่อง GPU uptime $/hr อ่านได้
```

## 3 · `train` 【R】 (≤ 60 นาที)

```bash
# 3.0 GPU ว่าง: ทำ 【ตรวจ GPU ว่าง】 (ยังไม่เคยเปิด vLLM → ต้องไม่มีโปรเซสเลย)
echo train > ~/hw/PHASE                        # capture.py เริ่ม train_0001.jpg ภายใน 20 s
cd ~/hw/app
nohup torchrun --standalone --nproc_per_node 2 ai/train/train_lora.py > ~/train.log 2>&1 &
echo $! > ~/train.pid
tail -f ~/train.log                            # VAL epoch ... f1_damaged ทุก epoch · หยุดเองที่ 40 นาที
ls ~/evidence/evidence/live/timelapse/frames | tail -n 3       # ภาพใหม่ทุก 20 s
# ล้มกลางทาง: torchrun ... ai/train/train_lora.py --resume   (ต่อที่ระดับ epoch · นับเวลาช่วง train ต่อเนื่อง)
```

【L】 `tail -f capture.log` ต้องไม่มี `LATE` / `FAILED` (ภาพที่ถึงช้ากว่า 60 s ไม่อยู่ในโซ่) · ถ้า tunnel หลุด ให้เปิดใหม่ capture.py จับต่อได้เอง

จบเทรนเมื่อ `train.log` ขึ้นบรรทัด `selected ... adapter.tar.gz` และมี `results/train/weights/adapter/adapter_config.json` + `adapter.tar.gz` + `model-card.json` · ตรวจ `ls ~/hw/results/train/`

## 4 · `eval` 【R】 (≤ 60 นาที)

```bash
echo eval > ~/hw/PHASE                         # capture.py เปลี่ยนเป็น eval_0001.jpg เอง
cd ~/hw/app
# 4.0 หลังเทรน: ตรวจว่า GPU ว่าง (torchrun จบแล้ว ไม่มีโปรเซสค้าง) → 【ตรวจ GPU ว่าง】
export AI_API_KEY=<AI_API_KEY>  NONCE=<NONCE>
L=ai/loadgen/loadgen.py
# 4.1 vLLM 1 replica ต่อ GPU (c3: GPU0 → :8001 · GPU1 → :8002) ทั้ง base และ adapter `stormeye` + NGINX :8080
python3 $L serve up c3 --adapter ~/hw/results/train/weights/adapter
python3 $L nginx-conf c3 --install-key --install     # nginx.conf -> results/serving/ · log เขียนลง results/serving/ ขณะรัน
python3 $L serve status                              # :8001 :8002 health = true
# 4.2 M3 validation 500 รูป (Baseline + trained) -> results/train/val_predictions.jsonl
python3 ai/train/val_eval.py
# 4.3 C2 ชุดวัดผลลับ 2 รอบ · 1 คำขอต่อ id ห้ามส่งซ้ำ · ต้องใช้ nonce เต็ม (สคริปต์ตรวจกับ SEED + ป้ายเครื่อง)
python3 $L eval --model base                         # -> results/quality/baseline_predictions.jsonl
python3 $L eval --model stormeye                     # -> results/quality/predictions.jsonl
#   ล้มกลางทาง: รันคำสั่งเดิมซ้ำ (ข้าม id ที่เขียนแล้ว) · ตรวจรายงานท้ายคำสั่ง: lines = unique_ids = manifest · missing 0
```

dashboard ช่อง 4 ต้องขึ้น `ตอบแล้ว / ทั้งหมด` · error · จำนวนคำตอบต่อ upstream (`127.0.0.1:8001` กับ `:8002`) ของทั้ง 2 ไฟล์ · ช่อง 3 กราฟ loss กับ f1_damaged ของ validation

ปิด timelapse และทำวิดีโอ (ทำก่อน `teardown` เสมอ · vLLM ยังเปิดไว้ได้ ไม่เกี่ยวกับวิดีโอ):

```bash
# 【L】 หยุดจับภาพ (รอ upload ภาพสุดท้ายเสร็จเอง)
python3 app/dashboard/capture.py stop        # รอภาพสุดท้ายส่งเสร็จแล้วปิดเอง
python3 app/dashboard/capture.py check         # local copy: ทุกภาพ <= 150 KB · รวม <= 30 MB
# 【R】 รวมเป็น mp4 1 fps (ถ้าเกิน 10 MB สคริปต์ลด -crf 32 แล้วกว้าง 960 ให้เอง)
bash ~/hw/app/dashboard/make_mp4.sh            # -> ~/evidence/evidence/live/timelapse/train.mp4 eval.mp4
ls -l ~/evidence/evidence/live/timelapse/*.mp4 # แต่ละไฟล์ <= 10 MB · ยาว <= 3 นาที
```

## 5 · `serve` 【R】+【L】 (C1)

```bash
# 【R】 ใช้ c3 ที่เปิดอยู่จากข้อ 4 ได้เลย ถ้า `serve status` health ครบ 2 ใบ · ถ้าไม่: 【ตรวจ GPU ว่าง】 แล้ว serve up c3 ใหม่
echo serve > ~/hw/PHASE
cd ~/hw/app && python3 ai/loadgen/loadgen.py serve status
python3 ai/loadgen/loadgen.py probe             # คำขอ stream ไม่กี่รายการ พิมพ์อย่างเดียว ไม่เขียนไฟล์
# 【L】 .env ของเว็บ: AI_MODE=gpu · AI_BASE_URL=http://<HOST>:<พอร์ตภายนอกที่ map ไป 8080> · AI_API_KEY=<AI_API_KEY> · VAST_INSTANCE_ID=<ID>
docker compose up -d --build                    # project cwn19b-stormeye · เว็บ http://127.0.0.1:3431 (ห้าม down project "app" ของข้อ A)
#   ส่ง 10 รายการผ่านเว็บ · อัด evidence/gif/gpu-e2e.gif (build-stamp + /telemetry 2 กลุ่ม GPU = up)
#   เขียน results/deploy/E2E.md (request_id ของ 10 รายการต้องพบใน nginx_access.log)
```

## 6 · `load` 【R】 (C3 · c1 → c2 → c3 ตามลำดับ)

```bash
echo load > ~/hw/PHASE
cd ~/hw/app; L=ai/loadgen/loadgen.py; AD=~/hw/results/train/weights/adapter
# ทุกครั้งก่อนเปลี่ยนแบบ: serve down → 【ตรวจ GPU ว่าง】 (ต้องไม่มี VLLM::EngineCore ค้าง) → nginx-conf ของแบบถัดไป → serve up
python3 $L serve down;                  # ตรวจ GPU ว่าง ตามกรอบด้านบนจนเกลี้ยง
python3 $L nginx-conf c1 --install      # nginx_c1.conf (upstream :8001 อย่างเดียว)
python3 $L serve up c1 --adapter $AD && python3 $L capacity --config c1

python3 $L serve down;                  # ตรวจ GPU ว่าง อีกครั้ง
python3 $L nginx-conf c2 --install
python3 $L serve up c2 --adapter $AD && python3 $L capacity --config c2

python3 $L serve down;                  # ตรวจ GPU ว่าง อีกครั้ง
python3 $L nginx-conf c3 --install      # nginx.conf (upstream :8001 + :8002)
python3 $L serve up c3 --adapter $AD && python3 $L capacity --config c3   # 【L】 อัด gpu-load.gif หน้า /telemetry ระหว่างนี้
ls ~/hw/results/serving/                # loadgen_raw.jsonl nginx_access.log nginx_error.log nginx*.conf
```

`capacity` ส่ง preflight 1 คำขอก่อน (URL · key · model ผิดจะหยุดโดยไม่เขียนอะไร) · รอบที่ 1 ของแต่ละขั้นคือรอบที่ hw_checker ใช้ · ห้ามรันขั้นเดิมซ้ำถ้าไม่จำเป็น (รันซ้ำ = run 2) · ถ้าค้างกลางทางใช้ `--resume`

## 7 · `failover` 【R】 (C4)

```bash
# ต้องมี c3 เปิดอยู่ทั้ง 2 ใบ (ตรวจ serve status) และมี capacity c3 ใน loadgen_raw.jsonl
echo failover > ~/hw/PHASE
cd ~/hw/app; L=ai/loadgen/loadgen.py
python3 $L failover                             # 【L】 อัด gpu-failover.gif หน้า /telemetry วินาทีที่ 25–45 · หยุด GPU 1 (:8002) เองที่วินาที 30
python3 $L summarize                            # -> results/serving/summary.json (+ failover_timeline.json)
python3 $L serve down                           # ปิด vLLM ทั้ง 2 ใบ แล้ว 【ตรวจ GPU ว่าง】 ก่อนเข้า teardown
```

## 8 · `teardown` (ขั้นที่ 7 ของระบบหลักฐาน ตามลำดับ)

```bash
# 8.0 【R】 ตรวจก่อนเปลี่ยนช่วง: weights อยู่ใน results · mp4 ครบ · summary.json มี · GPU ว่าง
ls -l ~/hw/results/train/weights/ ~/evidence/evidence/live/timelapse/*.mp4 ~/hw/results/serving/summary.json
# 8.1 【R】 เข้าช่วง teardown + vast_instance_end.json (ลบค่าลับ)
echo teardown > ~/hw/PHASE
# 【L】 bash app/ai/rent.sh json end            # -> ~/evidence/evidence/live/
# 8.2 【L】 คัดลอกผลกลับ (ห้ามแก้ไฟล์แม้ 1 ไบต์)
bash app/ai/rent.sh pull                       # เทียบ sha256 ทุกไฟล์ให้เอง ต้องขึ้น pull OK
# 8.3 【R】 ปิด dashboard ฝั่งเครื่องที่เช่า แล้วปิด recorder ด้วย SIGTERM (ไม่ใช้ kill -9)  ← kill recorder
kill $(cat ~/dashboard-remote.pid)
kill $(cat ~/recorder.pid)
tail -f ~/recorder.log                          # รอบรรทัด: exit on signal ... final_push=ok
# 8.4 【L】 GitHub: commit ล่าสุดของ evidence-live มี heartbeat phase=teardown · ปิด tunnel และ server.py local
python3 app/dashboard/capture.py stop; bash app/ai/rent.sh untunnel; kill %1 2>/dev/null
# 8.5 【L】 ลบเครื่อง แล้วเก็บผล
vastai destroy instance <ID>
{ date -u +%Y-%m-%dT%H:%M:%SZ; vastai show instances; } > instances_empty.txt
# 8.6 【L】 ภายใน 60 นาทีหลังลบ: vast_backcheck.mp4 (Playwright + storage state · เบลออีเมล ยอดเงิน key ·
#      Billing ที่เห็นรายการของ hw-19b-w4rzne -> Instances ว่าง · นาฬิกา UTC + nonce มุมจอ · <= 60 s · <= 10 MB)
# 8.7 【L】 หลังลบ 1–24 ชั่วโมง: export vast_billing.csv จากหน้า Billing
# 8.8 【L】 push commit ปิดงาน (instances_empty.txt · vast_backcheck.mp4 · vast_billing.csv) ขึ้น evidence-live (ห้าม force push)
# 8.9 【L】 ลบ token hw-evidence-19b · เขียน results/cost.md · git tag hw-final && git push origin main hw-final
#      gh release create hw-final hw/results/train/weights/adapter.tar.gz --title hw-final --notes "weights"
```

### ถ้ามีปัญหา

| อาการ | ทำอย่างไร |
|---|---|
| `serve up` ขึ้น `GPU n still has processes (VLLM::EngineCore left?)` | `serve down` → `pkill -f VLLM::EngineCore` → ตรวจ `nvidia-smi --query-compute-apps` ว่างจึงเปิดใหม่ (อย่าใช้ `--force` ถ้ายังมีโปรเซสค้าง) |
| ช่อง 2 ขอบเหลือง (อายุ > 5 s) | tunnel หลุด → เปิด `rent.sh tunnel` ใหม่ · ดู `~/dashboard-remote.log` |
| `capture.log` มี `LATE` หรือ `FAILED` | ตรวจ ssh ไปเครื่องที่เช่า · ภาพนั้นไม่อยู่ในโซ่ ไม่ต้องส่งซ้ำ |
| `vast shot dropped` | มีข้อความอีเมล/คีย์ที่ยังไม่เบลอ → ช่อง 1 ใช้ภาพเดิม · ตรวจหน้า Vast.ai แล้วเพิ่ม selector ใน `BLUR_CSS` |
| `LOGGED_OUT` | storage state หมดอายุ → `capture.py login` ใหม่ (เครื่องเรา) |
| ภาพเกิน 150 KB | capture.py ลด quality ทีละ 5 ให้เองและบันทึกใน `dashboard/runtime/capture-log.csv` |
| mp4 เกิน 10 MB | `make_mp4.sh` ลอง `-crf 32` แล้วกว้าง 960 ให้เอง |
| `eval`/`capacity` หยุดทันทีเรื่อง nonce | ใส่ nonce เต็ม 12 ตัวผ่าน `$NONCE` (ซ้อมกับ mock เท่านั้นที่ใช้ `--allow-any-nonce --image-size 0`) |
