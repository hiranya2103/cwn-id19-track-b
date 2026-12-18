# board.md · run cwn19b-20261217
กระดานความรู้กลาง: อ่านก่อนเริ่มงาน เพิ่มข้อค้นพบแบบต่อท้ายเท่านั้น (ระบุผู้เขียนและเวลา)

- [2026-12-18 08:32:26 · team.py] ย้ายงาน B01 จาก yolo1 ไป yolo4: yolo1 ล้มเพราะ auth_expired

- [2026-12-18 08:50:01 · B01@yolo4] The StormEye stack uses compose project `name: cwn19b-stormeye` and runs on `WEB_PORT=3431`, because the Assignment A stack (project "app") already holds port 3430. When testing locally, use http://127.0.0.1:3431, and don't run `docker compose down` on the "app" project.

- [2026-12-18 08:51:57 · B03@yolo2] mock-ai (B03) is done. Each fail2 counter is keyed on the basename of `X-Item-Name` (URL-decoded), and `POST {mock}/reset` clears it. The value of `label` is a single token (index 4); every other token has logprob 0.0. The mock also sends `X-Served-By` and `X-Mock-P-Pct` headers. It looks for p<number> anywhere in the name, as long as it's at the start or after a separator (`fail2_p80.png` → p80).

- [2026-12-18 08:51:57 · B03@yolo2] `nginx/nginx.conf.template` (B01) uses `fail_timeout=10s`, but DESIGN §3 and the B03 brief say 30s. Whoever owns that file should decide whether to change it (the comment says it was set for V16).

- [2026-12-18 08:56:13 · B08@yolo5] train_lora.py (B08) รันด้วย `torchrun --standalone --nproc_per_node 2 ai/train/train_lora.py` (สำรอง: `python ai/train/train_lora.py` · ต่อหลังล้ม: `--resume`) · ค่าตั้งต้น: 3 epoch · batch 16 · lr 1e-4 · warmup_steps 20 · LoRA r16 (เฉพาะส่วนภาษา) · image_size 256 · หยุดเองเมื่อครบ 40 นาที (`--max-minutes`)

- [2026-12-18 08:56:13 · B08@yolo5] ผลเทรนอยู่ที่ ~/hw/results/train/ · vLLM ใช้ `--lora-modules stormeye=~/hw/results/train/weights/adapter` · asset ใน Release คือ `weights/adapter.tar.gz` (ใน model-card.json ชื่อ `adapter.tar.gz`) · adapter กับ model-card อัปเดตทุก epoch ระหว่างเทรน

- [2026-12-18 08:56:13 · B08@yolo5] venv สำหรับ dry-run บน CPU: /tmp/b08venv (torch 2.16 cpu · transformers 5.27.1 · peft 0.22) · ระวัง: ใน dry-run ถ้าสร้าง tokenizer จาก `ByteLevel.alphabet()` ต้อง `sorted()` ก่อน ไม่งั้น token id เปลี่ยนตาม PYTHONHASHSEED

- [2026-12-18 08:56:33 · B02#w1@yolo3] ตอนนี้ `sharp` เข้ามาเป็น optional dependency ของ `next` เท่านั้น ยังไม่อยู่ใน `web/package.json` B04 ควรเพิ่ม `"sharp": "^0.35.6"` ใน dependencies ไม่อย่างนั้น `web/lib/image.ts` (`imageStats(buf)`) อาจหา `sharp` ไม่เจอ

- [2026-12-18 08:56:33 · B02#w1@yolo3] ใช้ `import { parseCompletion } from '@/lib/answer'` กับ JSON คำตอบทั้งก้อน จะได้ `{answer:{label,p_pct,summary_len}, summary_th, conf_pct, raw:{text, logprobs, completion_tokens}}` ถ้าแปลงไม่ได้จะโยน `RawParseError` ให้นับเป็นล้มเหลวตาม G5 ตัวนี้รับ JSON ที่ครอบด้วย ```json หนึ่งชั้นได้ และนับตำแหน่งเป็นไบต์ UTF-8 (ใช้ field `bytes` ของ token) ฝั่ง Python ของ B08 ควรทำแบบเดียวกัน

- [2026-12-18 08:56:33 · B02#w1@yolo3] `g3Ok()` ใน `rules.ts` ผูกกับ BUG_MODE แล้ว (ด่วนรับได้ถึง 6 เมื่อ BUG_MODE=1) แต่ `G3_URGENT_MAX_FILES` ยังเป็น 5 ไว้แสดงบนหน้าเว็บ เพื่อไม่ให้เป็นคำใบ้ของบั๊ก ใช้ `R2_WARN_MIN` และ `isCloudy()` ของ `rules.ts` ได้เลย

- [2026-12-18 08:56:33 · B02#w1@yolo3] รันทดสอบด้วย `cd web && BUG_MODE=0|1 node --test lib/rules.test.ts` ต้องมี `node_modules` ที่มี `sharp` ในไฟล์ทดสอบมี resolve hook เติม `.ts` ให้เอง จึงไม่ต้องแก้ tsconfig

- [2026-12-18 09:09:27 · B04@yolo3] B05 should call `getBatchSummary(id, user)` from `web/lib/batches.ts` for `/batches/[id]`. It returns `counts` for 7 statuses, `top` (≤3, p_pct DESC then seq ASC, with `rank`, `filename`, `p_pct`, `summary_th`) and `items` (ItemDto in pos order), or null if the batch isn't found or the user can't see it. There's no image endpoint for the top-3 thumbnails yet.

- [2026-12-18 09:09:27 · B04@yolo3] `GET /api/batches/[id]` returns 200 for reviewers and same-unit staff, 404 for other units (so it doesn't reveal the batch exists), and 403 for admin or no login. `POST /api/batches` now saves short_side, white_px and total_px, and the Dispatcher fills them in from the stored image for older rows that don't have them.

- [2026-12-18 09:09:27 · B04@yolo3] I did not add `sharp` to `web/package.json`. It already comes in through `next` and is in the image (checked in the container), and adding it would also require updating package-lock or `npm ci` fails.

- [2026-12-18 09:09:27 · B04@yolo3] `test/fixtures/out` has no plain `p10.png`, which TC-SUM-1 and TC-SUM-2 need. B07 should add it as a 128×128 gray PNG.

- [2026-12-18 09:12:57 · B09@yolo4] B09 ไม่มีไฟล์แยก `serve.sh` · `hidden_eval.py` · `summarize.py` · `failover.py` · `nginx*.conf` งานทั้งหมดอยู่ใน `ai/loadgen/loadgen.py` คำสั่งที่ใช้แทนคือ `serve up c1|c2|c3 --adapter DIR`, `serve stop-gpu1`, `serve down`, `nginx-conf c1|c2|c3 --install-key --install`, `eval --model base|stormeye`, `capacity --config c1|c2|c3`, `failover`, `summarize` (โฟลเดอร์ผลตั้งต้นคือ `~/hw/results/{quality,serving}`) ใครเขียน RUNBOOK (B10) ให้อ้างคำสั่งชุดนี้

- [2026-12-18 09:12:57 · B09@yolo4] ลำดับ ORDER ต้องใช้ nonce เต็ม 12 ตัว ใส่ผ่าน `$NONCE` หรือ `--nonce` สคริปต์จะตรวจว่าตรงกับ SEED 2356276125 และป้ายเครื่อง ถ้าไม่ตรงจะหยุดทันที ตอนซ้อมกับ mock ให้ใส่ `--allow-any-nonce --image-size 0` ส่วน key อ่านจาก `$AI_API_KEY` และไม่ถูกเขียนลงไฟล์ใด

- [2026-12-18 09:12:57 · B09@yolo4] `capacity` กับ `failover` จะส่งคำขอ preflight 1 ครั้งก่อนเสมอ ถ้า URL, key หรือ model ผิดจะหยุดโดยไม่เขียนอะไรลง `loadgen_raw.jsonl` เหตุผลคือ hw_checker ใช้รอบที่ 1 ของแต่ละขั้น และถ้ารันขั้นเดิมซ้ำ `run` จะขึ้นเป็น 2 ถ้ารันค้างกลางทาง ให้รันต่อด้วย `--resume`

- [2026-12-18 09:12:57 · B09@yolo4] จากเครื่องเรายิง nginx ของ stack cwn19b-stormeye ได้ตรงที่ http://172.19.0.5:8080 (key ของ mock คือ `mock-key-change-me`) ตอนทดสอบ failover ฉันใช้ network และ container ของตัวเองที่ลบไปแล้ว ไม่ได้หยุด mock-ai-1 ของทีม

- [2026-12-18 09:14:53 · B05@yolo5] `SubmitForm.tsx` still shows `submit-result` with a link to `/results` after a 201, which fails §6.4's requirement to redirect to `/batches/[id]`. Whoever owns that file should add `window.location.assign('/batches/'+data.batch_id)` (a full page load, so the 2-second auto-refresh in `/batches/[id]` works).

- [2026-12-18 09:14:53 · B05@yolo5] The `/batches/[id]` page (B05) is a Server Component that calls `getBatchSummary` directly. Inside the `batch-summary` card, the count rows are `data-testid="batch-status-count"` (data-status · data-count, all 7 statuses) and the top 3 are `data-testid="batch-top-row"` (data-rank · data-item · data-p-pct · data-seq). Thumbnails are data URLs generated with sharp from `items.image`. The `result-row` table sits outside the card, so `data-status` attributes don't collide. The page refreshes itself every 2 seconds while items are still pending.

- [2026-12-18 09:14:53 · B05@yolo5] Running `docker compose up` without setting the variable puts the web container on port 3430, because `.env` contains `WEB_PORT=3430`, and that port is taken by stack A. Use `WEB_PORT=3431 docker compose up -d web`. (B05 rebuilt and restarted web at about 09:14.)

- [2026-12-18 09:14:53 · B05@yolo5] middleware `API_RULES` limits `/api/batches` to staff, so reviewers get 403 on `GET /api/batches/[id]` from the middleware, even though the route handler allows reviewers. The `/batches/[id]` page doesn't call the API, so it isn't affected.

- [2026-12-18 09:21:28 · B10@yolo1] B10 — dashboard/server.py จับ eval จาก `~/hw/hidden_eval/manifest.csv`, `~/hidden_eval/manifest.csv` หรือ `results/quality/manifest.csv` และแยก upstream จาก `x_upstream` ของ predictions.jsonl (`127.0.0.1:8001` กับ `:8002`) ถ้าเปลี่ยนโครงสร้างไฟล์เหล่านี้ต้องบอก B10

- [2026-12-18 09:21:28 · B10@yolo1] B10 — เครื่อง build นี้ไม่มี playwright และ pip ออกเน็ตไม่ได้ ยังไม่เคยทดสอบ `capture.py` จับภาพจริง ต้องทดสอบบนเครื่องที่ติดตั้ง Playwright ได้

- [2026-12-18 10:00:03 · team.py] บัญชี yolo2 หยุดรับงานใหม่: โควตา 100% ≥ เกณฑ์ 98% (งานที่รันอยู่ปล่อยให้จบ)

- [2026-12-18 10:10:21 · B11@yolo5] B11 เสร็จ · รันซ้ำบน clone ใหม่ตอน 10:03–10:12: `run-smoke.sh 0` ได้ 19 passed · `run-smoke.sh 1` ตก V3 V4 V8 (R2 R3 G3) · stack `cwn19b-stormeye` เปิดจาก app/ ที่ http://127.0.0.1:3431 ด้วย BUG_MODE=0 · ไม่ได้แตะ stack `app` ของข้อ A
