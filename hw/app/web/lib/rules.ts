/**
 * กติกาสถานะและค่าคงที่ของทุกกติกา (DESIGN §5 · REQUIREMENTS §2)
 *
 * - status(p_pct, S, W, P_px) ตาม R1–R4 + G7 (ฟังก์ชันเดียว ใช้ทั้งโหมดจำลองและโหมด GPU)
 * - การแปลงคำตอบ chat completions + logprobs → answer อยู่ที่ web/lib/answer.ts
 * - ค่า S W P_px จากพิกเซลจริง (sharp) อยู่ที่ web/lib/image.ts
 * - okRate() G9 ด้วยจำนวนเต็ม round_half_up(ok * 1000 / denom) / 10 · isRed() G10 เทียบ x10 < 500
 * - retryAfter(P, n) / g6Check(P, n) ของ G6 · ค่าคงที่ G1 G2 G3 G4 G5 G6 G8
 *
 * ไฟล์นี้เป็นที่เดียวที่อ่าน BUG_MODE · ห้ามอ่าน process.env.BUG_MODE ที่อื่น
 * ไฟล์นี้ไม่ import โมดูลใด เพื่อให้ใช้ได้ทั้งใน Next.js, Dispatcher และ `node --test`
 */

// ───────────────────────── BUG_MODE ─────────────────────────

export type BugMode = 0 | 1;

/** "1" (ตัดช่องว่างแล้ว) → 1 · ค่าอื่นทั้งหมด → 0 */
export function parseBugMode(v: string | undefined | null): BugMode {
  return v?.trim() === '1' ? 1 : 0;
}

export const BUG: BugMode = parseBugMode(
  typeof process !== 'undefined' ? process.env.BUG_MODE : undefined,
);

// ───────────────────────── ค่าคงที่ที่ไม่ขึ้นกับ BUG_MODE ─────────────────────────

/** G1 · ชุดละ 1–30 ภาพ */
export const G1_MIN_FILES = 1;
export const G1_MAX_FILES = 30;

/** G2 · JPG/PNG ≤ 5 MB (5,242,880 ไบต์) */
export const G2_MAX_BYTES = 5 * 1024 * 1024;
export const G2_JPG_MAGIC = [0xff, 0xd8, 0xff] as const;
export const G2_PNG_MAGIC = [0x89, 0x50, 0x4e, 0x47] as const;

/** G3 · ชุดด่วนไม่เกิน 5 ภาพ (ค่าตามโจทย์ สำหรับข้อความบนหน้าเว็บ · การตรวจจริงใช้ g3Ok()) */
export const G3_URGENT_MAX_FILES = 5;

/** G4 · เมื่อมีปกติรอ หยิบด่วนติดกันได้ไม่เกิน 4 */
export const G4_URGENT_STREAK_MAX = 4;

/** G5 · ส่งรวมไม่เกิน 3 ครั้ง · timeout 60 วินาที */
export const G5_MAX_ATTEMPTS = 3;
export const G5_TIMEOUT_MS = 60_000;

/** G6 · เพดาน P + n ตามโจทย์ (ใช้ในสูตร Retry-After) · ระบบระบายได้ 8 รายการ/นาที · Retry-After ขั้นต่ำ 60 วินาที */
export const G6_PENDING_LIMIT = 200;
export const G6_DRAIN_PER_MIN = 8;
export const G6_MIN_RETRY_S = 60;

/** G8 · เหตุผลแก้ผล ≥ 10 ตัวอักษร (Unicode code point หลังตัดช่องว่างหัวท้าย) */
export const G8_REASON_MIN_CHARS = 10;

/** G10 · อัตราปกติต่ำกว่า 50.0 → แดง (เทียบเป็นจำนวนเต็ม ×10) */
export const G10_RED_BELOW_X10 = 500;

/** p_pct เป็นจำนวนเต็ม 0–100 */
export const P_PCT_MAX = 100;
/** R1 · p_pct ≥ 70 → ALERT · 40–69 → WARN · < 40 → OK */
export const R1_ALERT_MIN = 70;
export const R1_WARN_MIN = 40;
/** R2 · 35 ≤ p_pct ≤ 65 → อย่างน้อย WARN (ปลายล่างอยู่ใน Rules.R2_WARN_MIN) */
export const R2_WARN_MAX = 65;
/** R3 · W × 100 > 60 × P_px → INVALID · W = พิกเซลที่ R G B ≥ 230 */
export const R3_WHITE_PCT_MAX = 60;
export const R3_WHITE_MIN_CHANNEL = 230;
/** R4 · S < 100 → INVALID */
export const R4_MIN_SHORT_SIDE = 100;

// ───────────────────────── สถานะ · G7 ─────────────────────────

export type ModelStatus = 'OK' | 'WARN' | 'ALERT' | 'INVALID';
export type FinalStatus = ModelStatus | 'ERROR';
export type ItemStatus = FinalStatus | 'QUEUED' | 'PROCESSING';

export const MODEL_STATUSES: readonly ModelStatus[] = ['OK', 'WARN', 'ALERT', 'INVALID'];

/** G7 · INVALID > ALERT > WARN > OK */
export const STATUS_PRIORITY: Readonly<Record<ModelStatus, number>> = {
  OK: 0,
  WARN: 1,
  ALERT: 2,
  INVALID: 3,
};

/** G7 · คืนสถานะที่สำคัญที่สุดจากหลายกติกา */
export function worstStatus(...list: ModelStatus[]): ModelStatus {
  let best: ModelStatus = 'OK';
  for (const s of list) if (STATUS_PRIORITY[s] > STATUS_PRIORITY[best]) best = s;
  return best;
}

export function isModelStatus(v: unknown): v is ModelStatus {
  return typeof v === 'string' && (MODEL_STATUSES as readonly string[]).includes(v);
}

export type Label = 'damaged' | 'undamaged';

/** answer ตาม DESIGN §3 (FR-06) */
export interface Answer {
  label: Label;
  p_pct: number;
  summary_len: number;
}

/** ค่าที่คำนวณจากไฟล์ภาพจริงตอนรับ (DESIGN §5) */
export interface ImageStats {
  short_side: number;
  white_px: number;
  total_px: number;
}

export type G6Result = { ok: true } | { ok: false; retryAfter: number };

/** ชุดกติกาที่ขึ้นกับ BUG_MODE */
export interface Rules {
  bug: BugMode;
  /** R2 · ปลายล่างของช่วงอย่างน้อย WARN (35) */
  R2_WARN_MIN: number;
  /** G3 · ชุดด่วนรับเมื่อ n ≤ G3_URGENT_CAP (5) */
  G3_URGENT_CAP: number;
  /** G6 · ชุดปกติรับเมื่อ P + n ≤ G6_CAP */
  G6_CAP: number;
  /** R3 · ภาพเมฆมากเกิน (W × 100 > 60 × P_px) */
  isCloudy(w: number, pPx: number): boolean;
  status(pPct: number, s: number, w: number, pPx: number): ModelStatus;
  g3Ok(urgent: boolean, n: number): boolean;
  g6Check(pending: number, n: number): G6Result;
}

function assertCount(name: string, v: number): void {
  if (!Number.isInteger(v) || v < 0) throw new RangeError(`${name} must be a non-negative integer (got ${v})`);
}

/**
 * G6 · Retry-After (วินาที) = max(60, ⌈(P + n − 200) ÷ 8⌉ × 60)
 * คิดด้วยจำนวนเต็ม · ใช้เฉพาะเมื่อชุดถูกปฏิเสธ (P + n เกินเพดาน)
 */
export function retryAfter(pending: number, n: number): number {
  assertCount('pending', pending);
  assertCount('n', n);
  const over = pending + n - G6_PENDING_LIMIT;
  const steps = over > 0 ? Math.floor((over + G6_DRAIN_PER_MIN - 1) / G6_DRAIN_PER_MIN) : 0;
  return Math.max(G6_MIN_RETRY_S, steps * 60);
}

/** สร้างชุดกติกาของ BUG_MODE ที่กำหนด · ส่วนอื่นของระบบใช้ export ด้านล่างที่ผูกกับ env แล้ว */
export function makeRules(bug: BugMode): Rules {
  const R2_WARN_MIN = 35 + bug; // BUG-1
  const G3_URGENT_CAP = 5 + bug; // BUG-3: ใช้ใน POST /api/batches ผ่าน g3Ok()
  const G6_CAP = G6_PENDING_LIMIT;

  /** BUG-2: BUG_MODE=1 ใช้ ≥ แทน > */
  function isCloudy(w: number, pPx: number): boolean {
    return bug ? w * 100 >= R3_WHITE_PCT_MAX * pPx : w * 100 > R3_WHITE_PCT_MAX * pPx;
  }

  /** REQUIREMENTS §2.2 · G7: INVALID (R3 R4) > ALERT (R1) > WARN (R1 R2) > OK */
  function status(pPct: number, s: number, w: number, pPx: number): ModelStatus {
    assertCount('p_pct', pPct);
    if (pPct > P_PCT_MAX) throw new RangeError(`p_pct must be 0–100 (got ${pPct})`);
    assertCount('S', s);
    assertCount('W', w);
    assertCount('P_px', pPx);
    if (w > pPx) throw new RangeError(`W must not exceed P_px (got ${w} > ${pPx})`);
    if (isCloudy(w, pPx)) return 'INVALID'; // R3
    if (s < R4_MIN_SHORT_SIDE) return 'INVALID'; // R4
    if (pPct >= R1_ALERT_MIN) return 'ALERT'; // R1
    if (pPct >= R1_WARN_MIN) return 'WARN'; // R1 40–69
    if (pPct >= R2_WARN_MIN && pPct <= R2_WARN_MAX) return 'WARN'; // R2 35–65
    return 'OK';
  }

  function g3Ok(urgent: boolean, n: number): boolean {
    return !urgent || n <= G3_URGENT_CAP;
  }

  function g6Check(pending: number, n: number): G6Result {
    assertCount('pending', pending);
    assertCount('n', n);
    if (pending + n <= G6_CAP) return { ok: true };
    return { ok: false, retryAfter: retryAfter(pending, n) };
  }

  return { bug, R2_WARN_MIN, G3_URGENT_CAP, G6_CAP, isCloudy, status, g3Ok, g6Check };
}

// ───────────────────────── export ที่ผูกกับ BUG_MODE ของ process ─────────────────────────

export const RULES: Rules = makeRules(BUG);
export const G6_CAP = RULES.G6_CAP;
export const R2_WARN_MIN = RULES.R2_WARN_MIN;

/** R3 · W × 100 > 60 × P_px */
export function isCloudy(w: number, pPx: number): boolean {
  return RULES.isCloudy(w, pPx);
}

/** R1–R4 + G7 (REQUIREMENTS §2.2) */
export function status(pPct: number, s: number, w: number, pPx: number): ModelStatus {
  return RULES.status(pPct, s, w, pPx);
}

export function statusOf(a: Pick<Answer, 'p_pct'>, img: ImageStats): ModelStatus {
  return RULES.status(a.p_pct, img.short_side, img.white_px, img.total_px);
}

/** G6 · ชุดปกติเท่านั้น (ชุดด่วนไม่เรียกฟังก์ชันนี้) */
export function g6Check(pending: number, n: number): G6Result {
  return RULES.g6Check(pending, n);
}

// ───────────────────────── G1 · G2 · G3 · G8 ─────────────────────────

/** G1 · 1 ≤ n ≤ 30 */
export function g1Ok(n: number): boolean {
  return Number.isInteger(n) && n >= G1_MIN_FILES && n <= G1_MAX_FILES;
}

/** G3 · ชุดด่วน n ≤ 5 (ชุดปกติผ่านเสมอ) */
export function g3Ok(urgent: boolean, n: number): boolean {
  return RULES.g3Ok(urgent, n);
}

function startsWith(bytes: ArrayLike<number>, magic: readonly number[]): boolean {
  if (bytes.length < magic.length) return false;
  for (let i = 0; i < magic.length; i++) if (bytes[i] !== magic[i]) return false;
  return true;
}

export type ImageKind = 'jpg' | 'png';

/** G2 · ตรวจ magic bytes ของ JPG (FF D8 FF) หรือ PNG (89 50 4E 47) · ไม่ใช่ทั้งคู่ → null */
export function imageKind(head: ArrayLike<number>): ImageKind | null {
  if (startsWith(head, G2_JPG_MAGIC)) return 'jpg';
  if (startsWith(head, G2_PNG_MAGIC)) return 'png';
  return null;
}

/** G2 · ขนาด ≤ 5,242,880 ไบต์ และเป็น JPG/PNG */
export function g2Ok(size: number, head: ArrayLike<number>): boolean {
  return size >= 0 && size <= G2_MAX_BYTES && imageKind(head) !== null;
}

/** จำนวนตัวอักษร = Unicode code point หลังตัดช่องว่างหัวท้าย */
export function charCount(s: string): number {
  return Array.from(s.trim()).length;
}

/** G8 · เหตุผล ≥ 10 ตัวอักษร */
export function g8ReasonOk(reason: unknown): boolean {
  return typeof reason === 'string' && charCount(reason) >= G8_REASON_MIN_CHARS;
}

// ───────────────────────── G9 · G10 ─────────────────────────

export interface OkRate {
  /** อัตราปกติ ×10 เป็นจำนวนเต็ม (667 = 66.7) · ตัวหาร 0 → null */
  x10: number | null;
  /** ข้อความสำหรับ data-ok-rate และ CSV: "66.7" · "100.0" · "NA" */
  text: string;
}

/**
 * G9 · OK ÷ (OK + WARN + ALERT) × 100 ปัดครึ่งขึ้น 1 ตำแหน่ง · ไม่นับ INVALID ERROR · ตัวหาร 0 → NA
 * round_half_up(ok * 1000 / denom) = floor((2 * ok * 1000 + denom) / (2 * denom)) — จำนวนเต็มล้วน
 */
export function okRate(ok: number, warn: number, alert: number): OkRate {
  assertCount('ok', ok);
  assertCount('warn', warn);
  assertCount('alert', alert);
  const denom = ok + warn + alert;
  if (denom === 0) return { x10: null, text: 'NA' };
  const x10 = Math.floor((2 * ok * 1000 + denom) / (2 * denom));
  return { x10, text: formatX10(x10) };
}

export function formatX10(x10: number): string {
  return `${Math.floor(x10 / 10)}.${x10 % 10}`;
}

/** G10 · อัตราปกติต่ำกว่า 50.0 → แดง · NA → ไม่แดง · รับค่า x10 (จำนวนเต็ม) หรือผลของ okRate() */
export function isRed(rate: number | null | OkRate): boolean {
  const x10 = rate !== null && typeof rate === 'object' ? rate.x10 : rate;
  return x10 !== null && x10 < G10_RED_BELOW_X10;
}

export function alertAttr(rate: number | null | OkRate): 'red' | 'none' {
  return isRed(rate) ? 'red' : 'none';
}

// ───────────────────────── คำตอบแปลงไม่ได้ (FR-06 · G5) ─────────────────────────

/** คำตอบแปลงเป็น answer ไม่ได้ → Dispatcher นับเป็นล้มเหลว 1 ครั้งตาม G5 (web/lib/answer.ts โยน) */
export class RawParseError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'RawParseError';
  }
}
