/**
 * Dispatcher (DESIGN §4.2 G4 · §4.3 G5 · §4.4 telemetry) · worker loop ใน process ของ web
 *
 * เริ่มตอน server boot: startDispatcher() ครั้งเดียวต่อ process (state เก็บบน globalThis
 * เพราะ Next.js แยก bundle ของ instrumentation กับ Route Handler) · worker K ตัว (DISPATCH_WORKERS ค่าเริ่ม 4
 * · 0 = ปิด) ทำงานพร้อมกัน แต่ "การหยิบ" ทำทีละครั้งใต้ lock แถว dispatcher_state เพื่อให้ seq กับ urgent_streak ถูก
 *
 * ผู้เรียก startDispatcher() คือ web/instrumentation.ts (ไฟล์ของบล็อกรวมระบบ ไม่ใช่ไฟล์นี้) · ไม่มีไฟล์นั้น = ไม่มี worker
 * และรายการค้าง QUEUED ตลอด · ต้อง import แบบ dynamic หลังตรวจ runtime เพราะไฟล์นี้ใช้ pg ซึ่งไม่มีใน edge runtime:
 *
 *   export async function register() {
 *     if (process.env.NEXT_RUNTIME !== 'nodejs') return;
 *     const { startDispatcher } = await import('./lib/dispatcher');
 *     startDispatcher();
 *   }
 *
 * 1 รอบของ worker:
 *   หยิบ (claimNext · ธุรกรรมเดียว)
 *     SELECT … FROM dispatcher_state WHERE id = 1 FOR UPDATE    ← serialize การหยิบ · paused = true → ไม่หยิบ
 *     urgent_streak ≥ 4 และมีปกติรอ → กลุ่มปกติเท่านั้น · ไม่งั้นด่วนก่อน (ไม่มีด่วน → ปกติ)
 *     SELECT … ORDER BY received_at, pos FOR UPDATE SKIP LOCKED LIMIT 1
 *     items: PROCESSING · attempts + 1 · seq = COALESCE(seq, last_seq + 1) · picked_at
 *     dispatcher_state: last_seq + (หยิบครั้งแรก) · urgent_streak = ด่วน ? +1 : 0
 *   ส่ง POST {AI_BASE_URL}/v1/chat/completions (DESIGN §3 · callAi ด้านล่าง)
 *     ภาพเป็น data URL base64 · prompt จาก lib/prompt.ts (ตรงกับ ai/train/prompt.md) · model = AI_MODEL
 *     temperature 0 · max_tokens 128 · logprobs true · top_logprobs 1 · stream false
 *     header: Authorization: Bearer AI_API_KEY · X-Item-Name = ชื่อไฟล์เดิม (encodeURIComponent · mock ใช้)
 *     คำตอบ → lib/answer.ts parseCompletion() → answer {label, p_pct, summary_len} · summary_th · raw
 *     status = rules.ts statusOf(answer, S W P_px ที่ POST /api/batches คำนวณจากภาพจริงตอนรับ)
 *     (แถวที่ไม่มี S W P_px · เช่นรับก่อนมีการคำนวณ → คำนวณจากภาพที่เก็บไว้แล้วบันทึกเพิ่มตอน DONE)
 *   บันทึกผล (ธุรกรรมเดียว · เฉพาะแถวที่ยัง PROCESSING จึงไม่ชนกับ POST /api/test/reset)
 *     200 + แปลงได้   → raw · answer · summary_th · model_status = status = rules(p_pct, S, W, P_px) · upstream (X-Upstream) · request_id (X-Request-Id) · DONE
 *     ล้มเหลว < 3 ครั้ง → QUEUED · next_try_at = now() (คงกลุ่มและ received_at เดิม จึงได้ลำดับเดิม · seq เดิม)
 *     ล้มเหลวครั้งที่ 3 → status = model_status = ERROR · DONE (ไม่มีครั้งที่ 4)
 *     upstream_stats ทุกคำตอบที่มี X-Upstream (แยก 1 แถวต่อที่อยู่ · ดู recordUpstreams)
 *
 * ล้มเหลว (G5) = HTTP ≠ 200 · เกิน 60 วินาที · เชื่อมต่อไม่ได้ · คำตอบแปลงไม่ได้หรือ label ผิด (RawParseError ของ rules.ts)
 * เริ่มใหม่: รายการค้าง PROCESSING เกิน 90 วินาทีคืนเป็น QUEUED (attempt ที่ใช้ไปแล้วยังนับ · ใช้ครบ 3 แล้ว → ERROR)
 *   ทำตอนเริ่มและทุก 30 วินาทีกับรายการที่ไม่ได้อยู่ระหว่างส่งของ process นี้
 *
 * hook ที่ Route Handler เรียก: globalThis[Symbol.for('stormeye.dispatcher.hooks')]
 *   wake()                 ← POST /api/batches · test/dispatcher (paused=false) · test/reset
 *   onReset()              ← POST /api/test/reset (หลังล้างตารางแล้ว)
 *   onPausedChange(paused) ← POST /api/test/dispatcher · test/reset
 * กติกา up/down ของ upstream (§4.4 ก/ข) คิดตอนอ่านใน lib/telemetry.ts จากค่าที่ไฟล์นี้บันทึก
 */
import type { PoolClient } from 'pg';
import { parseCompletion } from './answer';
import { query, withTransaction } from './db';
import { imageStats } from './image';
import { buildChatBody, imageDataUrl, type ImageMime } from './prompt';
import {
  G4_URGENT_STREAK_MAX,
  G5_MAX_ATTEMPTS,
  G5_TIMEOUT_MS,
  imageKind,
  RawParseError,
  statusOf,
  type Answer,
  type ImageStats,
  type ModelStatus,
} from './rules';

// ───────────────────────── ค่าคงที่ ─────────────────────────

/** รายการค้าง PROCESSING นานกว่านี้ถือว่าค้างจากรอบก่อน (DESIGN §4.3) */
export const STALE_PROCESSING_SECONDS = 90;
export const DEFAULT_WORKERS = 4;
const MAX_WORKERS = 32;
/** ไม่มีงาน / หยุดอยู่ → รอ wake() หรือครบเวลานี้แล้วตรวจใหม่ */
const IDLE_POLL_MS = 1_000;
/** ฐานข้อมูลผิดพลาดระหว่างหยิบ → รอก่อนลองใหม่ */
const ERROR_BACKOFF_MS = 1_000;
const SWEEP_EVERY_MS = 30_000;
const MAX_ERROR_CHARS = 500;

const STATE_KEY = Symbol.for('stormeye.dispatcher.state');
const HOOKS_KEY = Symbol.for('stormeye.dispatcher.hooks');

// ───────────────────────── ชนิดข้อมูล ─────────────────────────

export type ClaimedItem = { id: string; urgent: boolean; seq: number; attempts: number };
export type ClaimResult = { kind: 'paused' } | { kind: 'empty' } | { kind: 'item'; item: ClaimedItem };

type Common = { http: number | null; upstream: string | null; requestId: string | null; ms: number };
export type Outcome =
  | ({
      ok: true;
      raw: unknown;
      answer: Answer;
      summaryTh: string;
      status: ModelStatus;
      /** S W P_px ที่คำนวณตอนส่ง (แถวที่ยังไม่มีค่า) · null = ใช้ค่าที่บันทึกตอนรับ */
      stats?: ImageStats | null;
    } & Common)
  | ({ ok: false; error: string } & Common);

type State = {
  running: boolean;
  workers: number;
  paused: boolean;
  startedAt: string | null;
  waiters: Set<() => void>;
  /** id → เวลาเริ่มส่ง (รายการที่ process นี้กำลังส่ง · การคืนคิวข้ามรายการเหล่านี้) */
  inflight: Map<string, number>;
  sweepTimer: ReturnType<typeof setInterval> | null;
  counters: { picked: number; done: number; retried: number; errored: number; dbErrors: number };
  lastError: string | null;
};

const g = globalThis as unknown as Record<symbol, unknown>;
const S: State = (g[STATE_KEY] as State | undefined) ??
  (g[STATE_KEY] = {
    running: false,
    workers: 0,
    paused: false,
    startedAt: null,
    waiters: new Set(),
    inflight: new Map(),
    sweepTimer: null,
    counters: { picked: 0, done: 0, retried: 0, errored: 0, dbErrors: 0 },
    lastError: null,
  } satisfies State) as State;

// ───────────────────────── เครื่องมือ ─────────────────────────

const log = (...a: unknown[]) => console.log('[dispatcher]', ...a);
const warn = (...a: unknown[]) => console.warn('[dispatcher]', ...a);
const debug = process.env.DISPATCH_DEBUG === '1' ? log : () => {};

function errMsg(e: unknown): string {
  if (e instanceof Error) {
    const cause = (e as Error & { cause?: { code?: string; message?: string } }).cause;
    const detail = cause?.code || cause?.message;
    return detail && !e.message.includes(detail) ? `${e.message} (${detail})` : e.message;
  }
  return String(e);
}

function clip(s: string, n = MAX_ERROR_CHARS): string {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}

export function workerCount(v = process.env.DISPATCH_WORKERS): number {
  if (v === undefined || v.trim() === '') return DEFAULT_WORKERS;
  const n = Number(v);
  if (!Number.isInteger(n) || n < 0) return DEFAULT_WORKERS;
  return Math.min(n, MAX_WORKERS);
}

function aiBaseUrl(): string {
  return (process.env.AI_BASE_URL || 'http://nginx:8080').trim().replace(/\/+$/, '');
}

/** รอ wake() หรือครบ ms */
function waitWake(ms: number): Promise<void> {
  return new Promise((resolve) => {
    const done = () => {
      clearTimeout(t);
      S.waiters.delete(done);
      resolve();
    };
    const t = setTimeout(done, ms);
    S.waiters.add(done);
  });
}

/** ปลุก worker ที่รออยู่ทุกตัวให้หยิบทันที */
export function wakeDispatcher(): void {
  for (const w of [...S.waiters]) w();
}

// ───────────────────────── G4 · หยิบรายการ (DESIGN §4.2) ─────────────────────────

const PICK_SQL = `
  SELECT id, urgent, seq FROM items
   WHERE state = 'QUEUED' AND next_try_at <= now() AND urgent = $1::boolean AND attempts < $2::int
   ORDER BY received_at, pos
   FOR UPDATE SKIP LOCKED
   LIMIT 1`;

async function claimIn(c: PoolClient): Promise<ClaimResult> {
  let ds = await c.query<{ paused: boolean; urgent_streak: number; last_seq: number }>(
    'SELECT paused, urgent_streak, last_seq FROM dispatcher_state WHERE id = 1 FOR UPDATE',
  );
  if (!ds.rows[0]) {
    await c.query('INSERT INTO dispatcher_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING');
    ds = await c.query('SELECT paused, urgent_streak, last_seq FROM dispatcher_state WHERE id = 1 FOR UPDATE');
  }
  const st = ds.rows[0];
  if (st.paused) return { kind: 'paused' };

  // ด่วนติดกันครบ 4 และมีปกติรอ → ต้องเป็นปกติ (ด่วนครั้งที่ 5 ติดกันเกิดได้เฉพาะเมื่อไม่มีปกติรอ)
  let groups: boolean[] = [true, false];
  if (st.urgent_streak >= G4_URGENT_STREAK_MAX) {
    const nw = await c.query<{ w: boolean }>(
      `SELECT EXISTS(SELECT 1 FROM items WHERE NOT urgent AND state = 'QUEUED' AND next_try_at <= now()
                                         AND attempts < $1::int) AS w`,
      [G5_MAX_ATTEMPTS],
    );
    if (nw.rows[0]?.w) groups = [false];
  }

  let picked: { id: string; urgent: boolean; seq: number | null } | undefined;
  for (const urgent of groups) {
    const r = await c.query<{ id: string; urgent: boolean; seq: number | null }>(PICK_SQL, [urgent, G5_MAX_ATTEMPTS]);
    if ((picked = r.rows[0])) break;
  }
  if (!picked) return { kind: 'empty' };

  const first = picked.seq === null;
  const u = await c.query<{ seq: number; attempts: number }>(
    `UPDATE items SET state = 'PROCESSING', attempts = attempts + 1,
            seq = COALESCE(seq, $2::int), picked_at = now()
      WHERE id = $1::uuid
      RETURNING seq, attempts`,
    [picked.id, st.last_seq + 1],
  );
  await c.query(
    `UPDATE dispatcher_state
        SET last_seq = last_seq + $1::int,
            urgent_streak = CASE WHEN $2::boolean THEN urgent_streak + 1 ELSE 0 END
      WHERE id = 1`,
    [first ? 1 : 0, picked.urgent],
  );
  return { kind: 'item', item: { id: picked.id, urgent: picked.urgent, seq: u.rows[0].seq, attempts: u.rows[0].attempts } };
}

/** หยิบรายการถัดไปตาม G4 ในธุรกรรมเดียว (export ไว้ทดสอบ) */
export async function claimNext(): Promise<ClaimResult> {
  return withTransaction(claimIn);
}

// ───────────────────────── เรียก AI (DESIGN §3) ─────────────────────────

/** ข้อมูลของรายการที่ส่งให้ callAi */
export type AiInput = {
  filename: string;
  image: Uint8Array;
  short_side: number | null;
  white_px: number | null;
  total_px: number | null;
};

/** ตัดข้อความ error จาก body ของคำตอบที่ไม่ใช่ 200 ให้สั้นพอเก็บใน items.error */
const MAX_BODY_SNIPPET = 200;

function aiModel(): string {
  return (process.env.AI_MODEL || '').trim() || 'stormeye';
}

function aiApiKey(): string {
  return (process.env.AI_API_KEY || '').trim();
}

function isCount(v: unknown): v is number {
  return typeof v === 'number' && Number.isInteger(v) && v >= 0;
}

/** S W P_px ที่บันทึกตอนรับ (DESIGN §5) · แถวที่ยังไม่มี → ถอดรหัสภาพที่เก็บไว้ด้วย sharp (computed = true) */
export async function statsFor(input: AiInput): Promise<{ stats: ImageStats; computed: boolean }> {
  const { short_side, white_px, total_px } = input;
  if (isCount(short_side) && isCount(white_px) && isCount(total_px)) {
    return { stats: { short_side, white_px, total_px }, computed: false };
  }
  return { stats: await imageStats(input.image), computed: true };
}

/** ข้อความสั้นจาก body ของคำตอบที่ล้มเหลว · JSON แบบ OpenAI {error:{message}} / {detail} / {error} → ข้อความนั้น */
function bodySnippet(text: string): string {
  let msg = text;
  try {
    const v = JSON.parse(text) as Record<string, unknown> | null;
    const e = v && typeof v === 'object' ? (v.error ?? v.detail ?? v.message) : undefined;
    if (typeof e === 'string') msg = e;
    else if (e && typeof e === 'object' && typeof (e as { message?: unknown }).message === 'string') {
      msg = (e as { message: string }).message;
    }
  } catch {
    /* ไม่ใช่ JSON → ใช้ข้อความเดิม */
  }
  msg = msg.replace(/\s+/g, ' ').trim();
  if (!msg) return '';
  return `: ${msg.length > MAX_BODY_SNIPPET ? `${msg.slice(0, MAX_BODY_SNIPPET - 1)}…` : msg}`;
}

function isTimeout(e: unknown): boolean {
  const name = (e as { name?: string } | null)?.name;
  return name === 'TimeoutError' || name === 'AbortError';
}

/**
 * ส่งภาพ 1 รายการไป POST {AI_BASE_URL}/v1/chat/completions แล้วแปลงเป็น answer + status (DESIGN §3 · §5)
 * ไม่โยน error · ล้มเหลวทุกแบบตาม G5 คืนเป็น ok: false
 *   HTTP ≠ 200 (401 · 400 · 5xx) · เกิน 60 วินาที (รวมการอ่าน body) · เชื่อมต่อไม่ได้
 *   คำตอบแปลงไม่ได้ / label ไม่ใช่ damaged·undamaged / logprobs ไม่ครอบค่า label (RawParseError)
 * X-Upstream และ X-Request-Id บันทึกตามที่ได้รับ (ทั้งสำเร็จและล้มเหลว)
 */
export async function callAi(input: AiInput): Promise<Outcome> {
  const t0 = Date.now();
  let http: number | null = null;
  let upstream: string | null = null;
  let requestId: string | null = null;
  const fail = (error: string): Outcome => ({ ok: false, error: clip(error), http, upstream, requestId, ms: Date.now() - t0 });

  let stats: ImageStats;
  let computed: boolean;
  try {
    ({ stats, computed } = await statsFor(input));
  } catch (e) {
    return fail(`ถอดรหัสภาพไม่ได้: ${errMsg(e)}`);
  }

  const image = input.image instanceof Uint8Array ? input.image : new Uint8Array(input.image);
  const mime: ImageMime = imageKind(image.subarray(0, 8)) === 'jpg' ? 'image/jpeg' : 'image/png';
  const body = JSON.stringify(buildChatBody({ model: aiModel(), imageUrl: imageDataUrl(image, mime) }));
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'application/json',
    'X-Item-Name': encodeURIComponent(input.filename),
  };
  const key = aiApiKey();
  if (key) headers.Authorization = `Bearer ${key}`;

  let text: string;
  try {
    const res = await fetch(`${aiBaseUrl()}/v1/chat/completions`, {
      method: 'POST',
      headers,
      body,
      signal: AbortSignal.timeout(G5_TIMEOUT_MS), // ครอบทั้งการรอ header และการอ่าน body
      cache: 'no-store',
    });
    http = res.status;
    upstream = res.headers.get('x-upstream') || null;
    requestId = res.headers.get('x-request-id') || null;
    text = await res.text();
    if (res.status !== 200) return fail(`HTTP ${res.status}${bodySnippet(text)}`);
  } catch (e) {
    if (isTimeout(e)) return fail(`เกิน ${Math.round(G5_TIMEOUT_MS / 1000)} วินาที (timeout)`);
    return fail(`เชื่อมต่อ AI ไม่ได้: ${errMsg(e)}`);
  }

  let parsed: ReturnType<typeof parseCompletion>;
  try {
    parsed = parseCompletion(text);
  } catch (e) {
    return fail(`แปลงคำตอบไม่ได้: ${e instanceof RawParseError ? e.message : errMsg(e)}`);
  }

  let status: ModelStatus;
  try {
    status = statusOf(parsed.answer, stats);
  } catch (e) {
    return fail(`คิดสถานะไม่ได้: ${errMsg(e)}`);
  }

  return {
    ok: true,
    raw: parsed.raw,
    answer: parsed.answer,
    summaryTh: parsed.summary_th.trim(),
    status,
    stats: computed ? stats : null,
    http,
    upstream,
    requestId,
    ms: Date.now() - t0,
  };
}

// ───────────────────────── บันทึกผล · G5 · telemetry (DESIGN §4.3 · §4.4) ─────────────────────────

/**
 * แยก X-Upstream เป็นที่อยู่ host:port · NGINX คั่นการลองซ้ำด้วยจุลภาค (และ " : " เมื่อมี internal redirect)
 * ค่าที่ไม่ใช่ที่อยู่ เช่นชื่อกลุ่ม "vlm" ตอนไม่มี upstream ที่ใช้ได้ ถูกข้าม
 */
export function splitUpstreams(header: string | null | undefined): string[] {
  if (!header) return [];
  return header
    .split(/\s*,\s*|\s+:\s+/)
    .map((s) => s.trim())
    .filter((s) => /^(\[[0-9a-fA-F:.]+\]|[^\s:,[\]]+):\d+$/.test(s));
}

/**
 * แถว upstream_stats ที่ต้องอัปเดตจาก 1 คำตอบ
 *   ที่อยู่สุดท้าย = ตัวที่ตอบคำขอนี้ → count + 1 · last_ok = ok
 *   ที่อยู่ก่อนหน้า = NGINX ลองแล้วล้มเหลว (error/timeout) จึงย้ายไปตัวถัดไป → last_ok = false · ไม่นับเป็นคำตอบ
 * เรียงตามที่อยู่ เพื่อให้หลายธุรกรรมล็อกแถวลำดับเดียวกัน (ไม่ deadlock)
 */
export function upstreamUpdates(header: string | null | undefined, ok: boolean) {
  const parts = splitUpstreams(header);
  if (parts.length === 0) return [];
  const last = parts[parts.length - 1];
  const out = new Map<string, { upstream: string; count: number; ok: boolean }>();
  for (const p of parts.slice(0, -1)) if (p !== last) out.set(p, { upstream: p, count: 0, ok: false });
  out.set(last, { upstream: last, count: 1, ok });
  return [...out.values()].sort((a, b) => (a.upstream < b.upstream ? -1 : a.upstream > b.upstream ? 1 : 0));
}

async function recordUpstreams(c: PoolClient, header: string | null, ok: boolean): Promise<void> {
  for (const u of upstreamUpdates(header, ok)) {
    await c.query(
      `INSERT INTO upstream_stats (upstream, count, last_ok, last_ok_at, last_at)
       VALUES ($1::text, $2::int, $3::boolean, CASE WHEN $3::boolean THEN now() END, now())
       ON CONFLICT (upstream) DO UPDATE
          SET count      = upstream_stats.count + EXCLUDED.count,
              last_ok    = EXCLUDED.last_ok,
              last_ok_at = COALESCE(EXCLUDED.last_ok_at, upstream_stats.last_ok_at),
              last_at    = EXCLUDED.last_at`,
      [u.upstream, u.count, u.ok],
    );
  }
}

type Final = 'DONE' | 'RETRY' | 'ERROR' | 'GONE';

/** บันทึกผล 1 ครั้งของรายการ · คืน GONE เมื่อแถวไม่อยู่หรือไม่ได้ PROCESSING แล้ว (เช่นถูก reset) */
export async function recordOutcome(item: ClaimedItem, o: Outcome): Promise<Final> {
  return withTransaction(async (c) => {
    let kind: Final;
    let r;
    if (o.ok) {
      kind = 'DONE';
      r = await c.query(
        `UPDATE items SET state = 'DONE', raw = $2::jsonb, answer = $3::jsonb,
                model_status = $4::text, status = $4::text, upstream = $5::text, request_id = $6::text,
                summary_th = $7::text, error = NULL, done_at = now(),
                short_side = COALESCE(short_side, $8::int), white_px = COALESCE(white_px, $9::int),
                total_px = COALESCE(total_px, $10::int)
          WHERE id = $1::uuid AND state = 'PROCESSING'`,
        [
          item.id,
          JSON.stringify(o.raw),
          JSON.stringify(o.answer),
          o.status,
          o.upstream,
          o.requestId,
          o.summaryTh,
          o.stats?.short_side ?? null,
          o.stats?.white_px ?? null,
          o.stats?.total_px ?? null,
        ],
      );
    } else if (item.attempts >= G5_MAX_ATTEMPTS) {
      kind = 'ERROR';
      r = await c.query(
        `UPDATE items SET state = 'DONE', model_status = 'ERROR', status = 'ERROR',
                upstream = COALESCE($3::text, upstream), request_id = COALESCE($4::text, request_id),
                error = $2::text, done_at = now()
          WHERE id = $1::uuid AND state = 'PROCESSING'`,
        [item.id, o.error, o.upstream, o.requestId],
      );
    } else {
      kind = 'RETRY';
      r = await c.query(
        `UPDATE items SET state = 'QUEUED', next_try_at = now(),
                upstream = COALESCE($3::text, upstream), request_id = COALESCE($4::text, request_id),
                error = $2::text
          WHERE id = $1::uuid AND state = 'PROCESSING'`,
        [item.id, o.error, o.upstream, o.requestId],
      );
    }
    if (!r.rowCount) return 'GONE'; // ไม่บันทึก upstream_stats ของรอบที่ถูกล้างไปแล้ว
    await recordUpstreams(c, o.upstream, o.ok);
    return kind;
  });
}

async function processItem(item: ClaimedItem): Promise<void> {
  S.inflight.set(item.id, Date.now());
  try {
    const rows = await query<AiInput & { image: Buffer }>(
      'SELECT filename, image, short_side, white_px, total_px FROM items WHERE id = $1::uuid AND state = $2',
      [item.id, 'PROCESSING'],
    );
    const row = rows[0];
    if (!row) return; // ถูก reset ระหว่างหยิบ

    const o = await callAi(row);
    let result: Final;
    try {
      result = await recordOutcome(item, o);
    } catch (e) {
      // บันทึกไม่ได้ (ฐานข้อมูลขัดข้อง) → ลองอีกครั้งเดียว · ยังไม่ได้ = ปล่อยให้การคืนคิว 90 วินาทีจัดการ
      warn(`record ${item.id} failed: ${errMsg(e)} · retrying once`);
      result = await recordOutcome(item, o);
    }

    const tag = `${row.filename} seq=${item.seq} attempt=${item.attempts}/${G5_MAX_ATTEMPTS}`;
    if (result === 'DONE') {
      S.counters.done++;
      debug(`${tag} → ${o.ok ? o.status : ''} via ${o.upstream ?? '-'} ${o.ms}ms`);
    } else if (result === 'RETRY') {
      S.counters.retried++;
      log(`${tag} failed (${!o.ok ? o.error : ''}) via ${o.upstream ?? '-'} → retry`);
      wakeDispatcher();
    } else if (result === 'ERROR') {
      S.counters.errored++;
      log(`${tag} failed (${!o.ok ? o.error : ''}) via ${o.upstream ?? '-'} → ERROR`);
    }
  } finally {
    S.inflight.delete(item.id);
  }
}

// ───────────────────────── คืนรายการค้าง (DESIGN §4.3) ─────────────────────────

/**
 * PROCESSING นานกว่า 90 วินาทีและไม่ได้อยู่ระหว่างส่งของ process นี้
 *   attempts < 3 → QUEUED (attempt ที่ใช้ไปแล้วยังนับ) · attempts ครบ 3 → ERROR (ไม่มีครั้งที่ 4)
 */
export async function requeueStale(seconds = STALE_PROCESSING_SECONDS): Promise<{ requeued: number; errored: number }> {
  const skip = [...S.inflight.keys()];
  return withTransaction(async (c) => {
    const q = await c.query(
      `UPDATE items SET state = 'QUEUED', next_try_at = now(),
              error = 'คืนคิว: ค้าง PROCESSING เกิน ' || $1::int || ' วินาที'
        WHERE state = 'PROCESSING' AND attempts < $3::int
          AND COALESCE(picked_at, received_at) < now() - make_interval(secs => $1::int)
          AND NOT (id = ANY($2::uuid[]))`,
      [seconds, skip, G5_MAX_ATTEMPTS],
    );
    const e = await c.query(
      `UPDATE items SET state = 'DONE', model_status = 'ERROR', status = 'ERROR', done_at = now(),
              error = COALESCE(error, 'ส่งครบ ' || $3::int || ' ครั้งแล้วยังไม่ได้ผล')
        WHERE NOT (id = ANY($2::uuid[])) AND attempts >= $3::int
          AND (state = 'QUEUED'
               OR (state = 'PROCESSING' AND COALESCE(picked_at, received_at) < now() - make_interval(secs => $1::int)))`,
      [seconds, skip, G5_MAX_ATTEMPTS],
    );
    return { requeued: q.rowCount ?? 0, errored: e.rowCount ?? 0 };
  });
}

async function sweep(reason: string): Promise<void> {
  try {
    const r = await requeueStale();
    if (r.requeued || r.errored) {
      log(`${reason}: requeued ${r.requeued} stale PROCESSING item(s), ${r.errored} → ERROR`);
      if (r.requeued) wakeDispatcher();
    }
  } catch (e) {
    warn(`${reason}: requeue stale failed: ${errMsg(e)}`);
  }
}

// ───────────────────────── worker loop ─────────────────────────

async function workerLoop(n: number): Promise<void> {
  while (S.running) {
    if (S.paused) await waitWake(IDLE_POLL_MS); // ยังตรวจ paused จากฐานข้อมูลใน claimNext ทุกครั้ง
    if (!S.running) break;
    let res: ClaimResult;
    try {
      res = await claimNext();
    } catch (e) {
      S.counters.dbErrors++;
      S.lastError = errMsg(e);
      warn(`worker ${n}: claim failed: ${S.lastError}`);
      await waitWake(ERROR_BACKOFF_MS);
      continue;
    }
    if (res.kind === 'paused') {
      S.paused = true;
      continue;
    }
    S.paused = false;
    if (res.kind === 'empty') {
      await waitWake(IDLE_POLL_MS);
      continue;
    }
    S.counters.picked++;
    try {
      await processItem(res.item);
    } catch (e) {
      S.counters.dbErrors++;
      S.lastError = errMsg(e);
      warn(`worker ${n}: item ${res.item.id}: ${S.lastError}`);
      await waitWake(ERROR_BACKOFF_MS);
    }
  }
}

// ───────────────────────── hooks · start/stop ─────────────────────────

function registerHooks(): void {
  g[HOOKS_KEY] = {
    wake: wakeDispatcher,
    onReset: () => {
      // ตารางถูกล้างแล้ว · คำขอที่กำลังส่งอยู่บันทึกไม่ได้ (แถวหาย) จึงไม่กระทบรอบใหม่
      S.paused = false;
      S.counters = { picked: 0, done: 0, retried: 0, errored: 0, dbErrors: 0 };
      S.lastError = null;
    },
    onPausedChange: (paused: boolean) => {
      S.paused = paused;
      if (!paused) wakeDispatcher();
    },
  };
}

/** เริ่ม worker loop (เรียกจาก register() ใน web/instrumentation.ts · ดูหัวไฟล์) · เรียกซ้ำได้ ไม่เริ่มซ้ำ */
export function startDispatcher(opts: { workers?: number } = {}): void {
  registerHooks();
  if (S.running) return;
  if (process.env.NEXT_PHASE === 'phase-production-build') return;
  const k = opts.workers ?? workerCount();
  if (k <= 0) {
    log('disabled (DISPATCH_WORKERS=0)');
    return;
  }
  if (!process.env.DATABASE_URL) {
    warn('DATABASE_URL is not set · not started');
    return;
  }
  S.running = true;
  S.workers = k;
  S.startedAt = new Date().toISOString();
  log(`starting ${k} worker(s) → ${aiBaseUrl()}/v1/chat/completions`);
  void (async () => {
    await sweep('startup'); // คืนรายการค้างจากรอบก่อนก่อนเริ่มหยิบ
    for (let i = 1; i <= k && S.running; i++) {
      void workerLoop(i).catch((e) => warn(`worker ${i} stopped: ${errMsg(e)}`));
    }
  })();
  S.sweepTimer = setInterval(() => void sweep('sweep'), SWEEP_EVERY_MS);
  S.sweepTimer.unref?.();
}

/** หยุดหยิบรายการใหม่ (รายการที่กำลังส่งจะบันทึกผลให้จบ) */
export function stopDispatcher(): void {
  S.running = false;
  if (S.sweepTimer) clearInterval(S.sweepTimer);
  S.sweepTimer = null;
  wakeDispatcher();
}

/** สถานะภายในของ Dispatcher ใน process นี้ (ใช้ดูปัญหา) */
export function dispatcherInfo() {
  return {
    running: S.running,
    workers: S.workers,
    paused: S.paused,
    started_at: S.startedAt,
    inflight: S.inflight.size,
    ...S.counters,
    last_error: S.lastError,
    ai_base_url: aiBaseUrl(),
  };
}

