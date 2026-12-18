/**
 * รายละเอียดชุด · batch-summary (FR-09 · US-13 · DESIGN §5 · §6.4)
 * ใช้ร่วมกันทั้ง GET /api/batches/[id] และหน้า /batches/[id] (Server Component เรียก getBatchSummary ได้ตรง)
 *
 *   counts  = จำนวนรายการในชุดต่อสถานะปัจจุบัน (หลังแก้ผล) · QUEUED / PROCESSING = ยังไม่จบ
 *   top     = ไม่เกิน 3 รายการที่ p_pct สูงสุด เรียง p_pct DESC, seq ASC (เท่ากันและ seq เท่ากันไม่เกิดขึ้น · กันไว้ด้วย pos)
 *             รายการที่ไม่มี p_pct (ERROR · ยังไม่เสร็จ) ไม่ติดอันดับ · INVALID ที่มีคำตอบติดอันดับได้
 *             ค่าสำหรับแอตทริบิวต์: rank → data-rank (1–3) · filename → data-item · p_pct → data-p-pct
 *   items   = ทุกรายการของชุด เรียงตาม pos (ItemDto เดียวกับ /results → result-row)
 *
 * สิทธิ์ (BR-G12): ผู้ส่งงานเห็นเฉพาะชุดของหน่วยงานตัวเอง · ผู้ตรวจทานเห็นทุกชุด · ผู้ดูแลระบบไม่เห็น
 * ชุดที่ไม่มีหรือไม่มีสิทธิ์เห็น → null (ผู้เรียกตอบ 404 เพื่อไม่บอกว่ามีชุดนั้นอยู่)
 */
import { query } from './db';
import { toItemDto, type ItemDto } from './items';
import type { Label } from './rules';
import type { SessionUser } from './session';

/** ลำดับแถวจำนวนต่อสถานะ (ป้ายใน batch-summary) */
export const SUMMARY_STATUSES = ['QUEUED', 'PROCESSING', 'OK', 'WARN', 'ALERT', 'INVALID', 'ERROR'] as const;
export type SummaryStatus = (typeof SUMMARY_STATUSES)[number];

/** จำนวนอันดับใน batch-summary */
export const TOP_N = 3;

export type BatchInfo = {
  id: string;
  unit: string;
  urgent: boolean;
  received_at: string;
  username: string | null;
  count: number;
};

export type BatchTopItem = {
  /** 1–3 → data-rank */
  rank: number;
  id: string;
  /** → data-item */
  filename: string;
  pos: number;
  seq: number | null;
  /** → data-p-pct */
  p_pct: number;
  label: Label;
  /** สถานะปัจจุบัน (หลังแก้ผล) */
  status: ItemDto['status'];
  summary_th: string | null;
};

export type BatchSummary = {
  batch: BatchInfo;
  counts: Record<SummaryStatus, number>;
  /** QUEUED + PROCESSING */
  pending: number;
  /** ทุกรายการจบแล้ว */
  done: boolean;
  top: BatchTopItem[];
  items: ItemDto[];
};

type Viewer = Pick<SessionUser, 'role' | 'unit'>;

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** ผู้ใช้นี้ดูชุดของหน่วยงาน unit ได้หรือไม่ (BR-G12) */
export function canViewBatch(viewer: Viewer, unit: string): boolean {
  if (viewer.role === 'reviewer') return true;
  if (viewer.role === 'staff') return !!viewer.unit && viewer.unit === unit;
  return false;
}

/** จำนวนต่อสถานะ · ทุกสถานะใน SUMMARY_STATUSES มีค่าเสมอ (0 ได้) */
export function countByStatus(items: Pick<ItemDto, 'status'>[]): Record<SummaryStatus, number> {
  const counts = Object.fromEntries(SUMMARY_STATUSES.map((s) => [s, 0])) as Record<SummaryStatus, number>;
  for (const it of items) if (it.status in counts) counts[it.status as SummaryStatus]++;
  return counts;
}

/** 3 อันดับ p_pct DESC, seq ASC (FR-09) · ฟังก์ชันล้วน (export ไว้ทดสอบ) */
export function topByPPct(items: ItemDto[], n = TOP_N): BatchTopItem[] {
  const seqKey = (s: number | null) => (s === null ? Number.MAX_SAFE_INTEGER : s);
  return items
    .filter((it) => it.state === 'DONE' && it.answer !== null && Number.isInteger(it.answer.p_pct))
    .sort(
      (a, b) =>
        b.answer!.p_pct - a.answer!.p_pct || seqKey(a.seq) - seqKey(b.seq) || a.pos - b.pos,
    )
    .slice(0, n)
    .map((it, i) => ({
      rank: i + 1,
      id: it.id,
      filename: it.filename,
      pos: it.pos,
      seq: it.seq,
      p_pct: it.answer!.p_pct,
      label: it.answer!.label,
      status: it.status,
      summary_th: it.summary_th,
    }));
}

type ItemRow = Parameters<typeof toItemDto>[0];

/** รายละเอียดชุด + batch-summary · ไม่พบ / ไม่มีสิทธิ์ → null */
export async function getBatchSummary(id: string, viewer: Viewer): Promise<BatchSummary | null> {
  if (!UUID_RE.test(id)) return null;
  const b = await query<{ id: string; unit: string; urgent: boolean; received_at: Date; username: string | null }>(
    `SELECT b.id, b.unit, b.urgent, b.received_at, u.username
       FROM batches b LEFT JOIN users u ON u.id = b.user_id
      WHERE b.id = $1::uuid`,
    [id],
  );
  const row = b[0];
  if (!row || !canViewBatch(viewer, row.unit)) return null;

  const rows = await query<ItemRow>(
    `SELECT i.id, i.batch_id, i.pos, i.filename, i.unit, i.urgent, i.received_at, i.state, i.status,
            i.model_status, i.seq, i.attempts, i.upstream, i.request_id, i.answer, i.summary_th,
            i.short_side, i.white_px, i.total_px, i.error, i.done_at,
            (SELECT count(*) FROM overrides o WHERE o.item_id = i.id)::int AS override_count
       FROM items i
      WHERE i.batch_id = $1::uuid
      ORDER BY i.pos`,
    [id],
  );
  const items = rows.map(toItemDto);
  const counts = countByStatus(items);
  const pending = counts.QUEUED + counts.PROCESSING;
  return {
    batch: {
      id: row.id,
      unit: row.unit,
      urgent: row.urgent,
      received_at: new Date(row.received_at).toISOString(),
      username: row.username,
      count: items.length,
    },
    counts,
    pending,
    done: pending === 0,
    top: topByPPct(items),
    items,
  };
}
