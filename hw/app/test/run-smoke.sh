#!/bin/bash
# StormEye · smoke test V1–V17 + TC-SUM-1/2 (DESIGN.md §6.5) · ป้ายเครื่อง hw-19b-w4rzne
#
#   test/run-smoke.sh 0   → web ใช้ BUG_MODE=0 · คาดว่าผ่านครบ 19 test (V1–V17 · TC-SUM-1 · TC-SUM-2)
#   test/run-smoke.sh 1   → web ใช้ BUG_MODE=1 · คาดว่าตก ≥ 3 กติกา
#
# ต้องเปิดระบบก่อน: cd app && cp .env.example .env && docker compose up -d --build
# สคริปต์สร้าง web ใหม่ด้วย BUG_MODE ที่เลือก (ไม่แก้ .env) รันชุดทดสอบ แล้วคืน web ตามค่าใน .env
# ผล: test/test-results/smoke-bug<MODE>.json · test/test-results/smoke-bug<MODE>.log
#
# env (ไม่บังคับ):
#   SMOKE_BASE_URL     ค่าเริ่ม http://127.0.0.1:${WEB_PORT:-3430}
#   SMOKE_COMPOSE_DIR  โฟลเดอร์ที่มี docker-compose.yml ของ stack ที่ทดสอบ (ค่าเริ่ม โฟลเดอร์แม่ของ test/)
#   WEB_PORT           ถ้าเปิด web ไว้ที่พอร์ตอื่น (เช่น 3430 ถูกใช้อยู่) ส่งค่าเดียวกันให้ docker compose
set -euo pipefail

MODE="${1:-0}"
case "$MODE" in 0|1) ;; *) echo "usage: $0 [0|1]" >&2; exit 2 ;; esac

HERE=$(cd "$(dirname "$0")" && pwd)
APP="${SMOKE_COMPOSE_DIR:-$(dirname "$HERE")}"
APP=$(cd "$APP" && pwd)
BASE="${SMOKE_BASE_URL:-http://127.0.0.1:${WEB_PORT:-3430}}"
cd "$HERE"

# fixtures (Pillow) · ถ้าเครื่องไม่มี Pillow ให้ติดตั้งไว้ที่ fixtures/.deps (pip install --target fixtures/.deps pillow)
if [ ! -f fixtures/out/p10.png ]; then
  if [ -d fixtures/.deps ]; then PYTHONPATH="$HERE/fixtures/.deps${PYTHONPATH:+:$PYTHONPATH}" python3 fixtures/make_fixtures.py
  else python3 fixtures/make_fixtures.py; fi
fi
[ -d node_modules/@playwright/test ] || npm ci --no-audit --no-fund

wait_health() {
  i=0
  until [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$BASE/api/health" || true)" = "200" ]; do
    i=$((i + 1))
    [ "$i" -gt 180 ] && { echo "[smoke] $BASE/api/health ไม่ตอบ 200 ภายใน 180 วินาที" >&2; exit 1; }
    sleep 1
  done
}

echo "[smoke] $APP · web → BUG_MODE=$MODE · $BASE"
(cd "$APP" && BUG_MODE="$MODE" docker compose up -d --no-deps web)
wait_health

mkdir -p test-results
set +e
BUG_MODE="$MODE" SMOKE_BASE_URL="$BASE" SMOKE_COMPOSE_DIR="$APP" SMOKE_JSON="test-results/smoke-bug$MODE.json" \
  npx playwright test smoke.spec.ts 2>&1 | tee "test-results/smoke-bug$MODE.log"
rc=${PIPESTATUS[0]}
set -e

echo "[smoke] คืน web ตามค่าใน .env"
(cd "$APP" && env -u BUG_MODE docker compose up -d --no-deps web)
wait_health
exit "$rc"
