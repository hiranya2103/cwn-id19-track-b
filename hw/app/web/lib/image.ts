/**
 * ค่าจากพิกเซลจริงของภาพตอนรับ (DESIGN §5 · FR-03 · R3 R4)
 *
 * sharp(buf).removeAlpha().raw() → พิกเซล RGB 8 บิต
 * S = min(width, height) · W = จำนวนพิกเซลที่ R ≥ 230 และ G ≥ 230 และ B ≥ 230 · P_px = width × height
 *
 * statsFromRaw() เป็นฟังก์ชันล้วน (ไม่พึ่ง sharp) · imageStats() โหลด sharp แบบ dynamic
 * ให้ไฟล์นี้ใช้ได้ทั้งใน route handler ของ Next.js (runtime nodejs) และ `node --test`
 */
import { R3_WHITE_MIN_CHANNEL, type ImageStats } from './rules';

export interface RawInfo {
  width: number;
  height: number;
  channels: number;
}

/**
 * นับจากบัฟเฟอร์พิกเซล 8 บิตเรียงแถว (interleaved)
 * channels 1–2 = เทา (ค่าเดียวใช้เป็น R G B) · 3–4 = RGB(A) · ช่อง alpha ไม่นำมาคิด
 */
export function statsFromRaw(data: ArrayLike<number>, info: RawInfo): ImageStats {
  const { width, height, channels } = info;
  if (!Number.isInteger(width) || !Number.isInteger(height) || width <= 0 || height <= 0) {
    throw new RangeError(`invalid image size ${width}×${height}`);
  }
  if (!Number.isInteger(channels) || channels < 1 || channels > 4) throw new RangeError(`invalid channels ${channels}`);
  const total = width * height;
  if (data.length < total * channels) throw new RangeError('pixel buffer too short');
  const t = R3_WHITE_MIN_CHANNEL;
  let white = 0;
  if (channels >= 3) {
    for (let i = 0, o = 0; i < total; i++, o += channels) {
      if (data[o] >= t && data[o + 1] >= t && data[o + 2] >= t) white++;
    }
  } else {
    for (let i = 0, o = 0; i < total; i++, o += channels) if (data[o] >= t) white++;
  }
  return { short_side: Math.min(width, height), white_px: white, total_px: total };
}

/** ถอดรหัสไฟล์ JPG/PNG จริงด้วย sharp แล้วคำนวณ S W P_px · ถอดรหัสไม่ได้ → โยน error (ผู้เรียกปฏิเสธทั้งชุดตาม G2) */
export async function imageStats(buf: Buffer | Uint8Array): Promise<ImageStats> {
  const { default: sharp } = await import('sharp');
  const { data, info } = await sharp(buf)
    .removeAlpha()
    .toColourspace('srgb')
    .raw({ depth: 'uchar' })
    .toBuffer({ resolveWithObject: true });
  return statsFromRaw(data, { width: info.width, height: info.height, channels: info.channels });
}
