/**
 * ทดสอบหน่วยของ web/lib/rules.ts · answer.ts · image.ts กับทุกค่าขอบใน TEST-DATA.md
 *
 * รัน (Node ≥ 22.18 ตัด type เองได้ · ต้องมี node_modules/sharp):
 *   cd web && BUG_MODE=0 node --test lib/rules.test.ts   → ผ่านทั้งหมด
 *   cd web && BUG_MODE=1 node --test lib/rules.test.ts   → ไม่ผ่าน 3 ข้อพอดี: TC-R2-2 · TC-R3-2 · TC-G3-3
 *
 * กลุ่ม "spec" ใช้ export ที่ผูกกับ BUG_MODE ของ process (แบบที่ระบบใช้จริง) จึงจับบั๊กได้เมื่อ BUG_MODE=1
 *   แถวของ TEST-DATA §1 สร้างภาพ PNG จริงด้วย sharp → imageStats() → status() ในข้อเดียว (1 แถว = 1 test)
 * กลุ่ม "bug-mode" ใช้ makeRules(0|1) ตรวจว่าทั้งสองโหมดต่างจากโจทย์ตรง 3 จุดพอดี (ผ่านทุกโหมด)
 */
import { before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import * as nodeModule from 'node:module';

// โค้ดในแอป import แบบไม่มีนามสกุล ('./rules') ตาม moduleResolution bundler · ให้ node เติม .ts เองตอนทดสอบ
type ResolveFn = (spec: string, ctx: unknown) => unknown;
(nodeModule as unknown as { registerHooks(h: { resolve(s: string, c: unknown, next: ResolveFn): unknown }): void }).registerHooks({
  resolve(spec, ctx, next) {
    try {
      return next(spec, ctx);
    } catch (e) {
      if (/^\.\.?\//.test(spec) && !/\.[cm]?[jt]s$/.test(spec)) return next(`${spec}.ts`, ctx);
      throw e;
    }
  },
});

// import แบบ dynamic เพื่อให้ `node --test` โหลด .ts ได้ และ tsc (moduleResolution bundler) ยังตรวจชนิดได้
const R: typeof import('./rules') = await import(new URL('./rules.ts', import.meta.url).href);
const A: typeof import('./answer') = await import(new URL('./answer.ts', import.meta.url).href);
const I: typeof import('./image') = await import(new URL('./image.ts', import.meta.url).href);
type ModelStatus = import('./rules').ModelStatus;
type Rules = import('./rules').Rules;
type ImageStats = import('./rules').ImageStats;

// ───────────── ภาพทดสอบ (สร้างในหน่วยความจำ · ไม่ใช้ภาพชุดวัดผล) ─────────────

const GRAY = 128;
const WHITE = 255;

/** PNG RGB กว้าง × สูง · แถวบน whiteRows แถวเป็นขาว (255) ที่เหลือเทา (128) */
async function makePng(width: number, height: number, whiteRows = 0): Promise<Buffer> {
  const { default: sharp } = await import('sharp');
  const px = Buffer.alloc(width * height * 3, GRAY);
  px.fill(WHITE, 0, whiteRows * width * 3);
  return sharp(px, { raw: { width, height, channels: 3 } }).png().toBuffer();
}

// ───────────── ตารางค่าขอบจาก TEST-DATA.md ─────────────

interface Img {
  w: number;
  h: number;
  white: number;
}
const G128: Img = { w: 128, h: 128, white: 0 };
const cloud = (k: number): Img => ({ w: 100, h: 100, white: k });
const gray = (w: number, h = 128): Img => ({ w, h, white: 0 });

/** TEST-DATA §1 · [TC, ไฟล์, p_pct, ภาพ, S, W, P_px, สถานะที่คาด] */
const STATUS_ROWS: Array<[string, string, number, Img, number, number, number, ModelStatus]> = [
  ['TC-R1-1', 'p39.png', 39, G128, 128, 0, 16_384, 'WARN'],
  ['TC-R1-2', 'p40.png', 40, G128, 128, 0, 16_384, 'WARN'],
  ['TC-R1-3', 'p41.png', 41, G128, 128, 0, 16_384, 'WARN'],
  ['TC-R1-4', 'p69.png', 69, G128, 128, 0, 16_384, 'WARN'],
  ['TC-R1-5', 'p70.png', 70, G128, 128, 0, 16_384, 'ALERT'],
  ['TC-R1-6', 'p71.png', 71, G128, 128, 0, 16_384, 'ALERT'],
  ['TC-R2-1', 'p34.png', 34, G128, 128, 0, 16_384, 'OK'],
  ['TC-R2-2', 'p35.png', 35, G128, 128, 0, 16_384, 'WARN'],
  ['TC-R2-3', 'p36.png', 36, G128, 128, 0, 16_384, 'WARN'],
  ['TC-R2-4a', 'p65.png', 65, G128, 128, 0, 16_384, 'WARN'],
  ['TC-R2-4b', 'p66.png', 66, G128, 128, 0, 16_384, 'WARN'],
  ['TC-R3-1', 'p10_cloud59.png', 10, cloud(59), 100, 5_900, 10_000, 'OK'],
  ['TC-R3-2', 'p10_cloud60.png', 10, cloud(60), 100, 6_000, 10_000, 'OK'],
  ['TC-R3-3', 'p10_cloud61.png', 10, cloud(61), 100, 6_100, 10_000, 'INVALID'],
  ['TC-R4-1', 'p10_w99.png', 10, gray(99), 99, 0, 12_672, 'INVALID'],
  ['TC-R4-2', 'p10_w100.png', 10, gray(100), 100, 0, 12_800, 'OK'],
  ['TC-R4-3', 'p10_w101.png', 10, gray(101), 101, 0, 12_928, 'OK'],
  ['TC-PRI-1', 'p90_cloud61.png', 90, cloud(61), 100, 6_100, 10_000, 'INVALID'],
  ['TC-PRI-2', 'p90_w99.png', 90, gray(99), 99, 0, 12_672, 'INVALID'],
  ['TC-MOCK-1', 'house.png', 10, G128, 128, 0, 16_384, 'OK'],
  ['TC-MOCK-2', 'p72_a.png', 72, G128, 128, 0, 16_384, 'ALERT'],
];

/** TEST-DATA §2 G3 · [TC, n ภาพของชุดด่วน, รับ?] */
const G3_ROWS: Array<[string, number, boolean]> = [
  ['TC-G3-1', 4, true],
  ['TC-G3-2', 5, true],
  ['TC-G3-3', 6, false],
];

/** TEST-DATA §2 G6 · [TC, P, n, null = รับ | Retry-After ที่คาด] */
const G6_ROWS: Array<[string, number, number, number | null]> = [
  ['TC-G6-1', 199, 1, null], // P + n = 200 → รับ
  ['TC-G6-2', 200, 1, 60], // 201 → 429 Retry-After 60
  ['TC-G6-3', 198, 1, null], // 199 → รับ
  ['TC-G6-4', 200, 9, 120], // 209 → 429 Retry-After 120
  ['TC-G6-5', 180, 20, null], // 6 × 30 + 20 = 200 → รับ
  ['TC-G6-6', 200, 30, 240], // 230 → ⌈30/8⌉ = 4 → 240
];

/** TEST-DATA §2 G9 · G10 · [TC, ok, warn, alert, data-ok-rate, data-alert] */
const RATE_ROWS: Array<[string, number, number, number, string, 'red' | 'none']> = [
  ['TC-G9-1', 2, 1, 0, '66.7', 'none'],
  ['TC-G9-2', 1, 7, 0, '12.5', 'red'],
  ['TC-G9-3', 3, 13, 0, '18.8', 'red'],
  ['TC-G9-4', 0, 0, 0, 'NA', 'none'], // มีเฉพาะ INVALID · ERROR
  ['TC-G9-5', 3, 0, 0, '100.0', 'none'], // หลังแก้ผล WARN → OK
  ['TC-G9-6', 1, 0, 2, '33.3', 'red'], // ALERT อยู่ในตัวหาร
  ['TC-G10-1', 499, 501, 0, '49.9', 'red'],
  ['TC-G10-2', 1, 1, 0, '50.0', 'none'],
  ['TC-G10-3', 501, 499, 0, '50.1', 'none'],
  ['TC-G10-4', 2, 3, 0, '40.0', 'red'], // ระดับหน้าเว็บ
  ['TC-G10-5', 3, 2, 0, '60.0', 'none'],
];

/** ค่าขอบที่ BUGS-SECRET.md ระบุว่าผิดเมื่อ BUG_MODE=1 */
const BUG_POINTS = ['TC-R2-2', 'TC-R3-2', 'TC-G3-3'];

/** ค่า S W P_px ของแต่ละแถว ได้จากภาพจริงก่อนเริ่มทดสอบ */
const STATS = new Map<string, ImageStats>();

function g6Expect(r: Rules, p: number, n: number): number | null {
  const g = r.g6Check(p, n);
  return g.ok ? null : g.retryAfter;
}

/** คืนรายชื่อ TC ที่ผลของชุดกติกา r ไม่ตรงตารางของโจทย์ (ใช้ S W P_px ตามตาราง) */
function mismatches(r: Rules): string[] {
  const out: string[] = [];
  for (const [tc, , p, , s, w, px, want] of STATUS_ROWS) if (r.status(p, s, w, px) !== want) out.push(tc);
  for (const [tc, n, ok] of G3_ROWS) if (r.g3Ok(true, n) !== ok) out.push(tc);
  for (const [tc, p, n, want] of G6_ROWS) if (g6Expect(r, p, n) !== want) out.push(tc);
  return out;
}

// ───────────── spec: export ที่ระบบใช้จริง (ตาม BUG_MODE ของ process) ─────────────

describe(`spec · R1–R4 + G7 จากภาพจริง (BUG_MODE=${R.BUG})`, () => {
  before(async () => {
    for (const [tc, , , img] of STATUS_ROWS) STATS.set(tc, await I.imageStats(await makePng(img.w, img.h, img.white)));
  });
  for (const [tc, file, p, img, s, w, px, want] of STATUS_ROWS) {
    test(`${tc} ${file} (${img.w}×${img.h} ขาว ${img.white} แถว · p${p}) → ${want}`, () => {
      const st = STATS.get(tc)!;
      assert.deepEqual(st, { short_side: s, white_px: w, total_px: px }, 'S W P_px จากพิกเซลจริง');
      assert.equal(R.status(p, st.short_side, st.white_px, st.total_px), want);
      assert.equal(R.statusOf({ p_pct: p }, st), want);
    });
  }
});

describe(`spec · G3 (BUG_MODE=${R.BUG})`, () => {
  for (const [tc, n, ok] of G3_ROWS) {
    test(`${tc} ชุดด่วน ${n} ภาพ → ${ok ? 'รับ' : 'ปฏิเสธ'}`, () => {
      assert.equal(R.g3Ok(true, n), ok);
    });
  }
  test('ชุดปกติไม่จำกัดด้วย G3 · ข้อความบนหน้าเว็บใช้ 5', () => {
    assert.equal(R.g3Ok(false, 30), true);
    assert.equal(R.G3_URGENT_MAX_FILES, 5);
  });
});

describe(`spec · G6 (BUG_MODE=${R.BUG})`, () => {
  for (const [tc, p, n, want] of G6_ROWS) {
    test(`${tc} P ${p} + n ${n} = ${p + n} → ${want === null ? 'รับ' : `429 Retry-After ${want}`}`, () => {
      const g = R.g6Check(p, n);
      if (want === null) assert.deepEqual(g, { ok: true });
      else assert.deepEqual(g, { ok: false, retryAfter: want });
    });
  }
  test('retryAfter() ตามสูตร max(60, ⌈(P+n−200)/8⌉×60)', () => {
    assert.equal(R.retryAfter(200, 1), 60);
    assert.equal(R.retryAfter(200, 8), 60);
    assert.equal(R.retryAfter(200, 9), 120);
    assert.equal(R.retryAfter(200, 17), 180);
    assert.equal(R.retryAfter(0, 0), 60);
  });
});

describe('spec · G1 G2 G4 G5 G8', () => {
  test('G1 · 0 ปฏิเสธ · 1 29 30 รับ · 31 ปฏิเสธ', () => {
    assert.deepEqual([0, 1, 29, 30, 31].map(R.g1Ok), [false, true, true, true, false]);
  });
  test('G2 · 5,242,879 / 5,242,880 รับ · 5,242,881 ปฏิเสธ · .txt ปฏิเสธ', () => {
    const jpg = [0xff, 0xd8, 0xff, 0xe0];
    const png = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a];
    const txt = Array.from(new TextEncoder().encode('notes'));
    assert.equal(R.g2Ok(5_242_879, png), true);
    assert.equal(R.g2Ok(5_242_880, png), true);
    assert.equal(R.g2Ok(5_242_881, png), false);
    assert.equal(R.g2Ok(1000, jpg), true);
    assert.equal(R.g2Ok(5, txt), false);
  });
  test('G4 · G5 ค่าคงที่', () => {
    assert.equal(R.G4_URGENT_STREAK_MAX, 4);
    assert.equal(R.G5_MAX_ATTEMPTS, 3);
    assert.equal(R.G5_TIMEOUT_MS, 60_000);
  });
  test('G8 · ภาพเมฆหนา (9) ปฏิเสธ · 10 11 รับ · ตัดช่องว่างหัวท้ายก่อนนับ', () => {
    assert.equal(R.charCount('ภาพเมฆหนา'), 9);
    assert.equal(R.g8ReasonOk('ภาพเมฆหนา'), false);
    assert.equal(R.g8ReasonOk('ภาพเมฆหนา1'), true);
    assert.equal(R.g8ReasonOk('ภาพเมฆหนา12'), true);
    assert.equal(R.g8ReasonOk('  ภาพเมฆหนา  '), false);
  });
});

describe('spec · G9 G10 (เกณฑ์ 50.0)', () => {
  for (const [tc, ok, warn, alert, text, red] of RATE_ROWS) {
    test(`${tc} OK ${ok} · WARN ${warn} · ALERT ${alert} → ${text} · ${red}`, () => {
      const r = R.okRate(ok, warn, alert);
      assert.equal(r.text, text);
      assert.equal(R.alertAttr(r), red);
      assert.equal(R.isRed(r.x10), red === 'red');
    });
  }
  test('x10 499 แดง · 500 501 ไม่แดง · NA ไม่แดง', () => {
    assert.deepEqual([499, 500, 501, null].map(R.isRed), [true, false, false, false]);
  });
});

describe('spec · G7', () => {
  test('INVALID > ALERT > WARN > OK', () => {
    assert.equal(R.worstStatus('OK', 'WARN'), 'WARN');
    assert.equal(R.worstStatus('ALERT', 'INVALID'), 'INVALID');
    assert.equal(R.worstStatus(), 'OK');
  });
  test('ค่าผิดรูป → RangeError', () => {
    assert.throws(() => R.status(101, 128, 0, 16_384), RangeError);
    assert.throws(() => R.status(-1, 128, 0, 16_384), RangeError);
    assert.throws(() => R.status(10.5, 128, 0, 16_384), RangeError);
    assert.throws(() => R.status(10, 128, 20_000, 16_384), RangeError);
  });
});

// ───────────── image.ts ─────────────

describe('image.ts · S W P_px จากพิกเซลจริง', () => {
  test('ขีด 230: (230,230,230) นับ · (229,255,255) ไม่นับ', () => {
    const data = [230, 230, 230, 229, 255, 255, 255, 229, 255, 255, 255, 255];
    assert.deepEqual(I.statsFromRaw(data, { width: 2, height: 2, channels: 3 }), {
      short_side: 2,
      white_px: 2,
      total_px: 4,
    });
  });
  test('ภาพเทา 1 ช่อง และ RGBA (alpha ไม่นับ)', () => {
    assert.equal(I.statsFromRaw([255, 100, 230], { width: 3, height: 1, channels: 1 }).white_px, 2);
    assert.equal(I.statsFromRaw([255, 255, 255, 0, 10, 10, 10, 255], { width: 2, height: 1, channels: 4 }).white_px, 1);
  });
  test('PNG grayscale และ PNG มี alpha ผ่าน sharp', async () => {
    const { default: sharp } = await import('sharp');
    const g = Buffer.alloc(100 * 100, GRAY);
    g.fill(WHITE, 0, 61 * 100);
    const grayPng = await sharp(g, { raw: { width: 100, height: 100, channels: 1 } }).png().toBuffer();
    assert.deepEqual(await I.imageStats(grayPng), { short_side: 100, white_px: 6_100, total_px: 10_000 });
    const rgba = Buffer.alloc(40 * 30 * 4, 255);
    const rgbaPng = await sharp(rgba, { raw: { width: 40, height: 30, channels: 4 } }).png().toBuffer();
    assert.deepEqual(await I.imageStats(rgbaPng), { short_side: 30, white_px: 1_200, total_px: 1_200 });
  });
  test('JPG เทา 128 × 128 → W = 0', async () => {
    const { default: sharp } = await import('sharp');
    const jpg = await sharp(Buffer.alloc(128 * 128 * 3, GRAY), { raw: { width: 128, height: 128, channels: 3 } })
      .jpeg()
      .toBuffer();
    assert.deepEqual(await I.imageStats(jpg), { short_side: 128, white_px: 0, total_px: 16_384 });
  });
  test('ถอดรหัสไม่ได้ → error', async () => {
    await assert.rejects(I.imageStats(Buffer.from('not an image')));
  });
});

// ───────────── answer.ts ─────────────

type Tok = { token: string; logprob: number; bytes?: number[]; top_logprobs?: unknown[] };
const tok = (token: string, logprob = -0.001): Tok => ({
  token,
  logprob,
  bytes: Array.from(new TextEncoder().encode(token)),
  top_logprobs: [{ token, logprob }],
});

/** คำตอบแบบ mock-ai (DESIGN §6.3): ค่า label เป็น token เดียว logprob = ln(min(conf + 0.5, 100) / 100) */
function mockCompletion(p: number) {
  const label = p >= 50 ? 'damaged' : 'undamaged';
  const conf = label === 'damaged' ? p : 100 - p;
  const summary = `สรุปจำลอง p${p}`;
  const pieces = ['{"', 'label', '":', ' "', label, '",', ' "', 'summary', '_th', '":', ' "', ...Array.from(summary), '"}'];
  const content = pieces.join('');
  const lp = Math.log(Math.min(conf + 0.5, 100) / 100);
  return {
    id: 'chatcmpl-test',
    object: 'chat.completion',
    model: 'stormeye',
    choices: [
      {
        index: 0,
        message: { role: 'assistant', content },
        logprobs: { content: pieces.map((t) => (t === label ? tok(t, lp) : tok(t))) },
        finish_reason: 'stop',
      },
    ],
    usage: { prompt_tokens: 300, completion_tokens: pieces.length, total_tokens: 300 + pieces.length },
  };
}

describe('answer.ts · p_pct จาก logprobs', () => {
  test('mock p0–p100 ทุกค่า → p_pct ตรงชื่อไฟล์ · label ตาม p ≥ 50', () => {
    for (let p = 0; p <= 100; p++) {
      const r = A.parseCompletion(mockCompletion(p));
      assert.equal(r.answer.p_pct, p, `p${p}`);
      assert.equal(r.answer.label, p >= 50 ? 'damaged' : 'undamaged');
      assert.equal(r.summary_th, `สรุปจำลอง p${p}`);
      assert.equal(r.answer.summary_len, Array.from(`สรุปจำลอง p${p}`).length);
    }
  });
  test('p72 → damaged 72 · raw เก็บเฉพาะ token ของค่า label + completion_tokens · รับข้อความ JSON ได้', () => {
    const resp = mockCompletion(72);
    const r = A.parseCompletion(JSON.stringify(resp));
    assert.deepEqual(r.answer, { label: 'damaged', p_pct: 72, summary_len: 13 });
    assert.equal(r.conf_pct, 72);
    assert.equal(r.raw.text, resp.choices[0].message.content);
    assert.deepEqual(r.raw.logprobs.map((t) => t.token), ['damaged']);
    assert.equal(r.raw.completion_tokens, resp.usage.completion_tokens);
  });
  test('ค่า label หลาย token → รวม logprob ทุก token ที่ทับช่วง (undamaged: 100 − conf)', () => {
    // ⌊exp(−0.1 − 0.2) × 100⌋ = ⌊74.08⌋ = 74 → undamaged p_pct 26
    const pieces = ['{"label', '": "', 'und', 'amaged', '", "summary_th": "', 'ไม่พบ', 'ความเสียหาย', '"}'];
    const lps = [-0.5, -0.5, -0.1, -0.2, -0.5, -0.5, -0.5, -0.5];
    const r = A.answerFromContent(pieces.join(''), pieces.map((t, i) => tok(t, lps[i])));
    assert.equal(r.conf_pct, 74);
    assert.deepEqual(r.answer, { label: 'undamaged', p_pct: 26, summary_len: 'ไม่พบความเสียหาย'.length });
    assert.deepEqual(r.raw.logprobs, [
      { token: 'und', logprob: -0.1 },
      { token: 'amaged', logprob: -0.2 },
    ]);
  });
  test('token ที่ทับช่วงบางส่วน (เช่น `"damaged`) นับรวมด้วย', () => {
    // ⌊exp(−0.05 − 0.3) × 100⌋ = ⌊70.47⌋ = 70
    const pieces = ['{"label": ', '"dam', 'aged"', ', "summary_th": "x"}'];
    const lps = [-1, -0.05, -0.3, -1];
    const r = A.answerFromContent(pieces.join(''), pieces.map((t, i) => tok(t, lps[i])));
    assert.deepEqual(r.answer, { label: 'damaged', p_pct: 70, summary_len: 1 });
  });
  test('summary_th ภาษาไทยมาก่อน label · token ตัดกลางอักษร (field bytes แบบ vLLM) ตำแหน่งไม่เลื่อน', () => {
    const head = '{"summary_th": "ภาพมีความเสียหาย \\"label\\": x", "label": "';
    const content = head + 'damaged"}';
    const enc = new TextEncoder();
    const hb = enc.encode(head);
    const toks: Tok[] = [];
    for (let i = 0; i < hb.length; i += 2) {
      const b = Array.from(hb.slice(i, i + 2));
      toks.push({ token: 'bytes:' + b.map((x) => '\\x' + x.toString(16)).join(''), logprob: -2, bytes: b });
    }
    toks.push(tok('damaged', Math.log(0.915)), tok('"}', -2));
    const r = A.answerFromContent(content, toks);
    assert.deepEqual(r.answer, { label: 'damaged', p_pct: 91, summary_len: 'ภาพมีความเสียหาย "label": x'.length });
  });
  test('ครอบด้วย ```json และช่องว่างหัวท้าย → แปลงได้', () => {
    const pieces = ['```json\n', '{"label": "', 'damaged', '", "summary_th": "ok"}', '\n```'];
    const r = A.answerFromContent(pieces.join(''), pieces.map((t) => tok(t, t === 'damaged' ? Math.log(0.555) : -1)));
    assert.equal(r.answer.p_pct, 55);
  });
  test('conf 100 (logprob 0) → 100 · logprob > 0 ถูกจำกัดที่ 100', () => {
    assert.equal(A.confPctFromLogprobSum(0), 100);
    assert.equal(A.confPctFromLogprobSum(0.01), 100);
    assert.equal(A.confPctFromLogprobSum(-Infinity), 0);
    assert.equal(A.pPctFromConf('undamaged', 100), 0);
  });
  test('แปลงไม่ได้ → RawParseError (ล้มเหลวตาม G5)', () => {
    const ok = mockCompletion(72);
    const content = ok.choices[0].message.content;
    const lp = ok.choices[0].logprobs.content;
    const bad = (c: unknown, l: unknown = lp) => assert.throws(() => A.answerFromContent(c, l), R.RawParseError);
    bad('ไม่ใช่ JSON');
    bad('["damaged"]');
    bad('{"label": "broken", "summary_th": "x"}', [tok('{"label": "broken", "summary_th": "x"}')]);
    bad('{"label": "Damaged", "summary_th": "x"}', [tok('{"label": "Damaged", "summary_th": "x"}')]);
    bad('{"label": "damaged"}', [tok('{"label": "damaged"}')]);
    bad('{"label": "damaged", "summary_th": 5}', [tok('{"label": "damaged", "summary_th": 5}')]);
    bad(null);
    bad(content, null); // ไม่มี logprobs
    bad(content, []); // logprobs ไม่ครอบค่า label
    bad(content, [{ token: 'x' }]);
    assert.throws(() => A.parseCompletion({ choices: [] }), R.RawParseError);
    assert.throws(() => A.parseCompletion('{'), R.RawParseError);
    assert.throws(() => A.parseCompletion({ choices: [{ message: { content } }] }), R.RawParseError);
  });
});

// ───────────── bug-mode: ทั้งสองโหมดในรอบเดียว (ผ่านเสมอ) ─────────────

describe('bug-mode · makeRules()', () => {
  test('parseBugMode: เฉพาะ "1" (ตัดช่องว่าง) = 1', () => {
    assert.equal(R.parseBugMode('1'), 1);
    assert.equal(R.parseBugMode(' 1\n'), 1);
    assert.equal(R.parseBugMode('0'), 0);
    assert.equal(R.parseBugMode('true'), 0);
    assert.equal(R.parseBugMode(undefined), 0);
  });
  test('BUG_MODE=0 ตรงทุกค่าขอบของโจทย์ และตรงฟังก์ชันอ้างอิง REQUIREMENTS §2.2 ทุกค่า p_pct', () => {
    const r = R.makeRules(0);
    assert.deepEqual(mismatches(r), []);
    const ref = (p: number, s: number, w: number, px: number): ModelStatus =>
      w * 100 > 60 * px || s < 100 ? 'INVALID' : p >= 70 ? 'ALERT' : p >= 35 ? 'WARN' : 'OK';
    for (let p = 0; p <= 100; p++) {
      for (const [s, w, px] of [[128, 0, 16_384], [99, 0, 12_672], [100, 6_000, 10_000], [100, 6_001, 10_000]]) {
        assert.equal(r.status(p, s, w, px), ref(p, s, w, px), `p${p} S${s} W${w}`);
      }
    }
  });
  test('BUG_MODE=1 ผิดตรง 3 จุดตาม BUGS-SECRET (TC-R2-2 · TC-R3-2 · TC-G3-3)', () => {
    const r = R.makeRules(1);
    assert.deepEqual(mismatches(r), BUG_POINTS);
    assert.equal(r.status(35, 128, 0, 16_384), 'OK'); // BUG-1
    assert.equal(r.status(34, 128, 0, 16_384), 'OK');
    assert.equal(r.status(36, 128, 0, 16_384), 'WARN');
    assert.equal(r.status(10, 100, 6_000, 10_000), 'INVALID'); // BUG-2
    assert.equal(r.status(10, 100, 5_900, 10_000), 'OK');
    assert.equal(r.g3Ok(true, 6), true); // BUG-3
    assert.equal(r.g3Ok(true, 7), false);
  });
  test('export ที่ผูกกับ env ตรงกับ makeRules(BUG)', () => {
    const r = R.makeRules(R.BUG);
    assert.equal(R.R2_WARN_MIN, r.R2_WARN_MIN);
    assert.equal(R.G6_CAP, r.G6_CAP);
    assert.equal(R.isCloudy(6_000, 10_000), r.isCloudy(6_000, 10_000));
    assert.ok(R.BUG === 0 || R.BUG === 1);
  });
});
