#!/bin/bash
# จับเวลา 3 คำสั่งของ DESIGN §6.1 บนสำเนาใหม่ (ตั้งแต่ cp จน GET /api/health ตอบ 200)
#   ใช้: test/evidence/timed_up.sh <โฟลเดอร์สำเนา> [พอร์ตเว็บ]
#   พอร์ต: ค่าเริ่ม 3430 · ถ้า 3430 ถูกใช้อยู่ ส่งพอร์ตอื่น (ส่งเป็น env WEB_PORT ให้ docker compose · ไม่แก้ไฟล์ใด)
set -uo pipefail
DIR="${1:?usage: $0 <clone-dir> [port]}"
PORT="${2:-3430}"
cd "$DIR" || exit 2
ms() { echo $(( $(date +%s%N) / 1000000 )); }
secs() { local d=$(( $2 - $1 )); printf '%d.%02d' $((d / 1000)) $(((d % 1000) / 10)); }
t0=$(ms)
echo "[timed_up] $(date -u +%FT%TZ) start · $DIR · port $PORT"
cp .env.example .env
if [ "$PORT" = "3430" ]; then docker compose up -d --build; else WEB_PORT="$PORT" docker compose up -d --build; fi
rc=$?
t1=$(ms)
echo "[timed_up] compose up rc=$rc · $(secs "$t0" "$t1") s"
until [ "$(curl -s -o /tmp/timed_up_health.json -w '%{http_code}' --max-time 3 "http://127.0.0.1:$PORT/api/health")" = "200" ]; do
  if [ $(( $(ms) - t0 )) -gt 600000 ]; then echo "[timed_up] FAIL: no 200 within 600 s"; exit 1; fi
  sleep 0.5
done
t2=$(ms)
echo "[timed_up] /api/health 200 $(cat /tmp/timed_up_health.json) · $(secs "$t0" "$t2") s since cp"
