/**
 * prompt ชุดเดียวของ StormEye (DESIGN §3) · ข้อความต้องตรงกับบล็อก ```text ใต้ `## system` และ `## user`
 * ใน ai/train/prompt.md ทุกตัวอักษร (ใช้ทั้งตอนเทรน · validation · ชุดวัดผลลับ · loadgen · Dispatcher)
 * แก้ prompt ที่นั่นก่อน แล้วคัดลอกมาที่นี่ · ตรวจว่าตรงกันด้วย (Node 22 · ใน web/ · ต้องได้ [] ):
 *   node -e "import('./lib/prompt.ts').then(m => console.log(m.checkPromptMd(require('fs').readFileSync('../ai/train/prompt.md', 'utf8'))))"
 * ตอนรันจริงไม่อ่าน prompt.md (ไฟล์นั้นไม่อยู่ใน image ของ web)
 *
 * ไฟล์นี้ไม่ import โมดูลใด เพื่อให้ใช้ได้ทั้งใน Next.js, Dispatcher และ `node --test`
 */

export const SYSTEM_PROMPT =
  'You are StormEye, an assistant at a disaster relief center. You look at one post-hurricane satellite image of buildings and report whether the buildings are damaged or flooded. Reply with exactly one JSON object and nothing else.';

export const USER_PROMPT =
  'Classify this satellite image. Use "damaged" if any building is damaged or surrounded by flood water, otherwise "undamaged". Reply with JSON only, keys in this order: {"label": "damaged" or "undamaged", "summary_th": "one short Thai sentence describing the buildings"}';

/** ค่าคงที่ของคำขอ (DESIGN §3) */
export const CHAT_TEMPERATURE = 0;
export const CHAT_MAX_TOKENS = 128;
export const CHAT_TOP_LOGPROBS = 1;

export type ImageMime = 'image/png' | 'image/jpeg';

export interface ChatRequestBody {
  model: string;
  messages: [
    { role: 'system'; content: string },
    {
      role: 'user';
      content: [{ type: 'image_url'; image_url: { url: string } }, { type: 'text'; text: string }];
    },
  ];
  temperature: number;
  max_tokens: number;
  logprobs: true;
  top_logprobs: number;
  stream: boolean;
  stream_options?: { include_usage: boolean };
}

/** ไบต์ของภาพ → data URL (base64) */
export function imageDataUrl(image: Uint8Array, mime: ImageMime = 'image/png'): string {
  const b64 = Buffer.from(image.buffer, image.byteOffset, image.byteLength).toString('base64');
  return `data:${mime};base64,${b64}`;
}

/**
 * body ของ POST /v1/chat/completions · ภาพมาก่อนข้อความใน content ของ user (ลำดับเดียวกับตอนเทรน)
 * stream = true ใช้กับ loadgen (ใส่ stream_options.include_usage ให้)
 */
export function buildChatBody(opts: { model: string; imageUrl: string; stream?: boolean }): ChatRequestBody {
  const stream = opts.stream === true;
  const body: ChatRequestBody = {
    model: opts.model,
    messages: [
      { role: 'system', content: SYSTEM_PROMPT },
      {
        role: 'user',
        content: [
          { type: 'image_url', image_url: { url: opts.imageUrl } },
          { type: 'text', text: USER_PROMPT },
        ],
      },
    ],
    temperature: CHAT_TEMPERATURE,
    max_tokens: CHAT_MAX_TOKENS,
    logprobs: true,
    top_logprobs: CHAT_TOP_LOGPROBS,
    stream,
  };
  if (stream) body.stream_options = { include_usage: true };
  return body;
}

/** ดึงข้อความของบล็อก ```text แรกใต้หัวข้อ `## <heading>` ใน prompt.md (ไม่มี → null) */
export function promptFromMd(md: string, heading: 'system' | 'user'): string | null {
  const lines = md.replace(/\r\n/g, '\n').split('\n');
  const h = lines.findIndex((l) => l.trim() === `## ${heading}`);
  if (h < 0) return null;
  let i = h + 1;
  while (i < lines.length && !lines[i].startsWith('```')) {
    if (lines[i].startsWith('## ')) return null;
    i++;
  }
  if (i >= lines.length || lines[i].trim() !== '```text') return null;
  const out: string[] = [];
  for (i++; i < lines.length && !lines[i].startsWith('```'); i++) out.push(lines[i]);
  return out.join('\n').trim();
}

/** ตรวจว่า SYSTEM_PROMPT และ USER_PROMPT ตรงกับ prompt.md (คืนรายการที่ไม่ตรง · ว่าง = ตรงทั้งหมด) */
export function checkPromptMd(md: string): string[] {
  const bad: string[] = [];
  if (promptFromMd(md, 'system') !== SYSTEM_PROMPT) bad.push('system');
  if (promptFromMd(md, 'user') !== USER_PROMPT) bad.push('user');
  return bad;
}
