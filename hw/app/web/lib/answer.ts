/**
 * คำตอบ chat completions (รูปแบบ OpenAI / vLLM) → answer {label, p_pct, summary_len} ตาม DESIGN §3 · FR-06
 *
 * 1. JSON.parse(content) · ต้องมี label ∈ {damaged, undamaged} และ summary_th เป็นข้อความ
 *    (ยอมให้มีช่องว่างหัวท้าย หรือครอบด้วย ```json … ``` หนึ่งชั้น · นอกนั้นแปลงไม่ได้)
 * 2. หาช่วงของค่า label ใน content แล้วรวม logprob ของ token ที่ทับช่วงนั้นตามลำดับ
 *    ตำแหน่งนับเป็นไบต์ UTF-8 (ใช้ field `bytes` ของ token ถ้ามี) เพื่อให้ token ที่ตัดกลางอักษรไทยไม่ทำให้ตำแหน่งเลื่อน
 * 3. conf_pct = ⌊exp(sum) × 100⌋ · p_pct = conf_pct (damaged) หรือ 100 − conf_pct (undamaged)
 *    summary_len = จำนวน code point ของ summary_th หลังตัดช่องว่างหัวท้าย
 * 4. raw = { text, logprobs (เฉพาะ token ของค่า label), completion_tokens }
 *
 * แปลงไม่ได้ทุกกรณี → RawParseError (Dispatcher นับเป็นล้มเหลว 1 ครั้งตาม G5)
 * ไฟล์นี้ import เฉพาะ ./rules เพื่อให้ใช้ได้ทั้งใน Next.js, Dispatcher และ `node --test`
 */
import { charCount, P_PCT_MAX, RawParseError, type Answer, type Label } from './rules';

export const LABELS: readonly Label[] = ['damaged', 'undamaged'];

/** 1 รายการใน choices[0].logprobs.content */
export interface TokenLogprob {
  token: string;
  logprob: number;
  bytes?: number[] | null;
  top_logprobs?: unknown;
}

/** token ของค่า label ที่เก็บใน raw */
export interface LabelToken {
  token: string;
  logprob: number;
}

export interface RawRecord {
  text: string;
  logprobs: LabelToken[];
  completion_tokens: number | null;
}

export interface ParsedCompletion {
  answer: Answer;
  summary_th: string;
  /** ⌊exp(sum) × 100⌋ ของค่า label */
  conf_pct: number;
  raw: RawRecord;
}

const enc = new TextEncoder();
const utf8Len = (s: string): number => enc.encode(s).length;

function isObj(v: unknown): v is Record<string, unknown> {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

// ───────────────────────── JSON ในข้อความ ─────────────────────────

/** ช่วง [start, end) ในหน่วย UTF-16 ของ content ที่เป็น JSON object */
function jsonRegion(content: string): { start: number; end: number } {
  let start = 0;
  let end = content.length;
  while (start < end && /\s/.test(content[start])) start++;
  while (end > start && /\s/.test(content[end - 1])) end--;
  const inner = content.slice(start, end);
  const fence = /^```[A-Za-z]*[ \t]*\r?\n?([\s\S]*?)\r?\n?[ \t]*```$/.exec(inner);
  if (fence) {
    const off = inner.indexOf(fence[1]);
    start += off;
    end = start + fence[1].length;
    while (start < end && /\s/.test(content[start])) start++;
    while (end > start && /\s/.test(content[end - 1])) end--;
  }
  return { start, end };
}

/**
 * หาช่วง [start, end) (UTF-16) ของค่าสตริงของคีย์ "label" ระดับบนสุดของ object
 * สแกนตามไวยากรณ์ JSON จึงไม่หลงไปจับคำว่า "label" ที่อยู่ในค่าอื่น
 */
function findTopLevelStringValue(text: string, from: number, to: number, key: string): { start: number; end: number } | null {
  let depth = 0;
  let i = from;
  let expectKey = false;
  let found: { start: number; end: number } | null = null;
  while (i < to) {
    const c = text[i];
    if (c === '"') {
      const sStart = i + 1;
      let j = sStart;
      while (j < to && text[j] !== '"') j += text[j] === '\\' ? 2 : 1;
      if (j >= to) return null;
      const raw = text.slice(sStart, j);
      if (depth === 1 && expectKey) {
        // คีย์ระดับบนสุด → ถ้าตรงกับ key ค่าถัดไปต้องเป็นสตริง
        let k = j + 1;
        while (k < to && /\s/.test(text[k])) k++;
        if (text[k] !== ':') return null;
        k++;
        while (k < to && /\s/.test(text[k])) k++;
        if (raw === key) {
          if (text[k] !== '"') return null;
          let m = k + 1;
          while (m < to && text[m] !== '"') m += text[m] === '\\' ? 2 : 1;
          if (m >= to) return null;
          found = { start: k + 1, end: m }; // คีย์ซ้ำ → JSON.parse ใช้ค่าสุดท้าย จึงเก็บค่าสุดท้ายเช่นกัน
          i = m + 1;
        } else {
          i = k;
        }
        expectKey = false;
        continue;
      }
      i = j + 1;
      continue;
    }
    if (c === '{' || c === '[') {
      depth++;
      if (c === '{' && depth === 1) expectKey = true;
    } else if (c === '}' || c === ']') {
      depth--;
    } else if (c === ',' && depth === 1) {
      expectKey = true;
    }
    i++;
  }
  return found;
}

// ───────────────────────── logprobs ─────────────────────────

function toTokens(v: unknown): TokenLogprob[] {
  if (!Array.isArray(v)) throw new RawParseError('logprobs.content missing');
  return v.map((t, idx) => {
    if (!isObj(t) || typeof t.token !== 'string' || typeof t.logprob !== 'number' || Number.isNaN(t.logprob)) {
      throw new RawParseError(`logprobs.content[${idx}] invalid`);
    }
    const bytes = Array.isArray(t.bytes) && t.bytes.every((b) => Number.isInteger(b)) ? (t.bytes as number[]) : null;
    return { token: t.token, logprob: t.logprob, bytes };
  });
}

/** ⌊exp(sum) × 100⌋ จำกัดในช่วง 0–100 */
export function confPctFromLogprobSum(sum: number): number {
  if (Number.isNaN(sum)) throw new RawParseError('logprob sum is NaN');
  const v = Math.floor(Math.exp(Math.min(sum, 0)) * 100);
  return Math.max(0, Math.min(P_PCT_MAX, v));
}

/** p_pct = conf_pct (damaged) หรือ 100 − conf_pct (undamaged) */
export function pPctFromConf(label: Label, confPct: number): number {
  return label === 'damaged' ? confPct : P_PCT_MAX - confPct;
}

/**
 * รวม logprob ของ token ที่ทับช่วงค่า label (ไบต์ UTF-8 [byteStart, byteEnd))
 * token i ครอบ [off_i, off_i + len_i) โดย off ต่อกันตั้งแต่ไบต์ 0 ของ content
 */
export function labelTokens(
  tokens: TokenLogprob[],
  byteStart: number,
  byteEnd: number,
): LabelToken[] {
  let off = 0;
  const picked: LabelToken[] = [];
  for (const t of tokens) {
    const len = t.bytes ? t.bytes.length : utf8Len(t.token);
    const a = off;
    const b = off + len;
    off = b;
    if (a < byteEnd && b > byteStart) picked.push({ token: t.token, logprob: t.logprob });
    if (a >= byteEnd) break; // เลยช่วงค่า label แล้ว
  }
  if (off < byteEnd) throw new RawParseError('logprobs do not cover the label value');
  if (picked.length === 0) throw new RawParseError('no logprob token overlaps the label value');
  return picked;
}

// ───────────────────────── content + logprobs → answer ─────────────────────────

/** แปลงข้อความคำตอบ + logprobs.content เป็น answer */
export function answerFromContent(content: unknown, logprobsContent: unknown, completionTokens: number | null = null): ParsedCompletion {
  if (typeof content !== 'string') throw new RawParseError('message.content is not a string');
  const region = jsonRegion(content);
  let obj: unknown;
  try {
    obj = JSON.parse(content.slice(region.start, region.end));
  } catch {
    throw new RawParseError('content is not valid JSON');
  }
  if (!isObj(obj)) throw new RawParseError('content is not a JSON object');
  const label = obj.label;
  if (typeof label !== 'string' || !(LABELS as readonly string[]).includes(label)) {
    throw new RawParseError('label is not damaged/undamaged');
  }
  if (typeof obj.summary_th !== 'string') throw new RawParseError('summary_th is not a string');
  const summary = obj.summary_th;

  const span = findTopLevelStringValue(content, region.start, region.end, 'label');
  if (!span || content.slice(span.start, span.end) !== label) throw new RawParseError('label value not found in content');
  const byteStart = utf8Len(content.slice(0, span.start));
  const byteEnd = byteStart + utf8Len(label);

  const picked = labelTokens(toTokens(logprobsContent), byteStart, byteEnd);
  const sum = picked.reduce((acc, t) => acc + t.logprob, 0);
  const conf_pct = confPctFromLogprobSum(sum);
  const answer: Answer = {
    label: label as Label,
    p_pct: pPctFromConf(label as Label, conf_pct),
    summary_len: charCount(summary),
  };
  return {
    answer,
    summary_th: summary,
    conf_pct,
    raw: { text: content, logprobs: picked, completion_tokens: completionTokens },
  };
}

/** คำตอบ 200 ทั้งก้อนของ POST /v1/chat/completions (object หรือข้อความ JSON) → answer */
export function parseCompletion(resp: unknown): ParsedCompletion {
  let body: unknown = resp;
  if (typeof resp === 'string') {
    try {
      body = JSON.parse(resp);
    } catch {
      throw new RawParseError('response is not valid JSON');
    }
  }
  if (!isObj(body) || !Array.isArray(body.choices) || body.choices.length === 0) {
    throw new RawParseError('choices missing');
  }
  const choice = body.choices[0];
  if (!isObj(choice) || !isObj(choice.message)) throw new RawParseError('choices[0].message missing');
  const lp = isObj(choice.logprobs) ? choice.logprobs.content : undefined;
  const usage = isObj(body.usage) ? body.usage : null;
  const ct = usage && Number.isInteger(usage.completion_tokens) ? (usage.completion_tokens as number) : null;
  return answerFromContent(choice.message.content, lp, ct);
}
