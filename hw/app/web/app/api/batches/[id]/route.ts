/**
 * GET /api/batches/[id] · รายละเอียดชุด + batch-summary (FR-09 · US-13 · DESIGN §5 · §6.4)
 *   ผู้ส่งงาน: เฉพาะชุดของหน่วยงานตัวเอง · ผู้ตรวจทาน: ทุกชุด · ผู้ดูแลระบบ / ไม่ได้ล็อกอิน → 403
 *   200 {
 *     batch:   { id, unit, urgent, received_at, username, count },
 *     counts:  { QUEUED, PROCESSING, OK, WARN, ALERT, INVALID, ERROR },   ← สถานะปัจจุบัน (หลังแก้ผล)
 *     pending, done,
 *     top:     [{ rank, id, filename, pos, seq, p_pct, label, status, summary_th }]  ← ≤ 3 · p_pct DESC, seq ASC
 *     items:   ItemDto[]                                                    ← เรียงตาม pos
 *   }
 *   404 { error } ไม่พบชุด หรือไม่มีสิทธิ์เห็น
 * middleware ไม่ครอบ /api/batches (ดู middleware.ts) จึงตรวจสิทธิ์ที่นี่
 */
import type { NextRequest } from 'next/server';
import { requireApiRole } from '@/lib/auth';
import { jsonError, jsonOk, serverError, UUID_RE } from '@/lib/api';
import { getBatchSummary } from '@/lib/batches';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

type Ctx = { params: Promise<{ id: string }> };

export async function GET(req: NextRequest, ctx: Ctx) {
  const auth = await requireApiRole(req, 'staff', 'reviewer');
  if (auth.res) return auth.res;
  const { id } = await ctx.params;
  if (!UUID_RE.test(id)) return jsonError(404, 'ไม่พบชุดนี้');
  try {
    const summary = await getBatchSummary(id, auth.user);
    if (!summary) return jsonError(404, 'ไม่พบชุดนี้');
    return jsonOk(summary);
  } catch (e) {
    return serverError('GET /api/batches/[id]', e);
  }
}
