/**
 * /batches/[id] · รายละเอียดชุด (FR-09 · US-13 · DESIGN §5 · §6.4 · §6.6)
 * ผู้ส่งงาน: เฉพาะชุดของหน่วยงานตัวเอง · ผู้ตรวจทาน: ทุกชุด · ผู้ดูแลระบบ / ไม่ได้ล็อกอิน → /login
 * ไม่พบชุด หรือไม่มีสิทธิ์เห็น → 404 (ไม่บอกว่ามีชุดนั้นอยู่)
 *
 * batch-summary (การ์ด):
 *   แถวจำนวนต่อสถานะ  data-testid="batch-status-count" · data-status · data-count (ครบ 7 สถานะ · 0 ได้)
 *   3 อันดับ p_pct    data-testid="batch-top-row" · data-rank (1–3) · data-item · data-p-pct · data-seq
 *                     แสดง อันดับ · ภาพย่อ · p_pct % · summary_th (p_pct DESC, seq ASC · ไม่มี p_pct ไม่ติดอันดับ)
 * ตารางรายการของชุด (นอกการ์ด batch-summary): result-row ครบแอตทริบิวต์ตาม §6.4 (เหมือน /results)
 *
 * ข้อมูลจาก getBatchSummary() ใน lib/batches.ts (ตัวเดียวกับ GET /api/batches/[id])
 * Server Component ล้วน · รีเฟรชทั้งหน้าทุก 2 วินาทีขณะยังมีรายการค้าง (QUEUED / PROCESSING)
 */
import { notFound, redirect } from 'next/navigation';
import { getCurrentUser, UNIT_LABEL } from '@/lib/auth';
import { getBatchSummary, SUMMARY_STATUSES, type BatchSummary, type BatchTopItem } from '@/lib/batches';
import { query } from '@/lib/db';

export const dynamic = 'force-dynamic';
export const revalidate = 0;

const REFRESH_SEC = 2;
const THUMB_PX = 56;

const STATUS_TH: Record<string, string> = {
  QUEUED: 'รอคิว',
  PROCESSING: 'กำลังตรวจ',
  OK: 'ปกติ',
  WARN: 'เฝ้าระวัง',
  ALERT: 'เสียหายสูง',
  INVALID: 'ภาพใช้ไม่ได้',
  ERROR: 'ผิดพลาด',
};

type Props = { params: Promise<{ id: string }> };

function Badge({ s }: { s: string }) {
  return (
    <span className={`cc-badge cc-badge-${s}`} title={STATUS_TH[s] ?? s}>
      {s}
    </span>
  );
}

function fmtTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString('th-TH', { timeZone: 'Asia/Bangkok', hour12: false });
  } catch {
    return iso;
  }
}

/** ภาพย่อของ 3 อันดับ เป็น data URL (ภาพที่ผู้ส่งอัปโหลดเองในชุดนี้ · ไม่มี endpoint ภาพแยก) · ล้มเหลว → ไม่แสดงภาพ */
async function loadThumbs(top: BatchTopItem[]): Promise<Map<string, string>> {
  const out = new Map<string, string>();
  if (top.length === 0) return out;
  try {
    const rows = await query<{ id: string; image: Buffer }>(
      'SELECT id, image FROM items WHERE id = ANY($1::uuid[])',
      [top.map((t) => t.id)],
    );
    const { default: sharp } = await import('sharp');
    await Promise.all(
      rows.map(async (r) => {
        try {
          const png = await sharp(r.image)
            .resize(THUMB_PX, THUMB_PX, { fit: 'cover' })
            .png({ compressionLevel: 9 })
            .toBuffer();
          out.set(r.id, `data:image/png;base64,${png.toString('base64')}`);
        } catch {
          /* ภาพถอดรหัสไม่ได้ → ข้ามภาพย่อ */
        }
      }),
    );
  } catch (e) {
    console.error('[batches/[id]] thumbnails:', e);
  }
  return out;
}

function SummaryCard({ s, thumbs }: { s: BatchSummary; thumbs: Map<string, string> }) {
  return (
    <section
      className="cc-card"
      data-testid="batch-summary"
      data-batch={s.batch.id}
      data-total={s.batch.count}
      data-pending={s.pending}
      data-done={s.done ? 'true' : 'false'}
      style={{ marginBottom: 18 }}
    >
      <h2 style={{ fontSize: 16, margin: '0 0 12px' }}>สรุปชุด</h2>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, marginBottom: 18 }}>
        {SUMMARY_STATUSES.map((st) => {
          const n = s.counts[st] ?? 0;
          return (
            <div
              key={st}
              data-testid="batch-status-count"
              data-status={st}
              data-count={n}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                border: '1px solid #e5e7eb',
                borderRadius: 10,
                padding: '6px 12px',
                background: n > 0 ? '#fff' : '#f9fafb',
                opacity: n > 0 ? 1 : 0.6,
              }}
            >
              <Badge s={st} />
              <strong style={{ fontSize: 18, fontVariantNumeric: 'tabular-nums' }}>{n}</strong>
            </div>
          );
        })}
      </div>

      <h3 style={{ fontSize: 14, margin: '0 0 8px' }}>3 อันดับโอกาสเสียหายสูงสุด</h3>
      {s.top.length === 0 ? (
        <p className="cc-muted" data-testid="batch-top-empty" style={{ margin: 0 }}>
          {s.done ? 'ไม่มีรายการที่มีค่า p_pct' : 'รอผลการตรวจ…'}
        </p>
      ) : (
        <ol style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {s.top.map((t) => {
            const src = thumbs.get(t.id);
            return (
              <li
                key={t.id}
                data-testid="batch-top-row"
                data-rank={t.rank}
                data-item={t.filename}
                data-p-pct={t.p_pct}
                data-seq={t.seq == null ? '' : String(t.seq)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 14,
                  padding: '10px 0',
                  borderTop: t.rank === 1 ? 'none' : '1px dashed #e5e7eb',
                }}
              >
                <span
                  aria-label={`อันดับ ${t.rank}`}
                  style={{
                    width: 30,
                    height: 30,
                    borderRadius: 999,
                    background: '#1d4ed8',
                    color: '#fff',
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontWeight: 700,
                    flex: '0 0 auto',
                  }}
                >
                  {t.rank}
                </span>
                {src ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={src}
                    alt={t.filename}
                    width={THUMB_PX}
                    height={THUMB_PX}
                    style={{ borderRadius: 8, border: '1px solid #e5e7eb', objectFit: 'cover', flex: '0 0 auto' }}
                  />
                ) : (
                  <span
                    style={{
                      width: THUMB_PX,
                      height: THUMB_PX,
                      borderRadius: 8,
                      background: '#f3f4f6',
                      border: '1px solid #e5e7eb',
                      flex: '0 0 auto',
                    }}
                  />
                )}
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <span className="cc-mono">{t.filename}</span>
                    <strong style={{ color: '#1d4ed8', fontSize: 16 }}>{t.p_pct}%</strong>
                    <span className={`cc-badge cc-badge-${t.status}`}>{t.status}</span>
                    <span className="cc-muted" style={{ fontSize: 12 }}>
                      {t.label} · seq {t.seq ?? '–'}
                    </span>
                  </div>
                  <div data-testid="batch-top-summary" style={{ marginTop: 4 }}>
                    {t.summary_th ?? <span className="cc-muted">–</span>}
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

function ItemsTable({ s }: { s: BatchSummary }) {
  return (
    <div className="cc-table-wrap">
      <table className="cc-table" data-testid="batch-items-table">
        <thead>
          <tr>
            <th className="cc-num">#</th>
            <th>ไฟล์</th>
            <th>หน่วยงาน</th>
            <th>ด่วน</th>
            <th>label</th>
            <th className="cc-num">โอกาสเสียหาย</th>
            <th>สรุป</th>
            <th>สถานะ</th>
            <th>สถานะเดิม</th>
            <th className="cc-num">seq</th>
            <th className="cc-num">ครั้งที่ส่ง</th>
            <th>upstream</th>
          </tr>
        </thead>
        <tbody>
          {s.items.length === 0 && (
            <tr>
              <td colSpan={12} className="cc-muted" style={{ textAlign: 'center', padding: 28 }}>
                ไม่มีรายการ
              </td>
            </tr>
          )}
          {s.items.map((it) => {
            const done = it.state === 'DONE';
            const changed = done && it.original_status !== it.status;
            return (
              <tr
                key={it.id}
                data-testid="result-row"
                data-id={it.id}
                data-item={it.filename}
                data-unit={it.unit}
                data-urgent={it.urgent ? 'true' : 'false'}
                data-status={it.status}
                data-original-status={it.original_status}
                data-seq={it.seq == null ? '' : String(it.seq)}
                data-attempts={String(it.attempts ?? 0)}
                data-upstream={it.upstream ?? ''}
                data-request-id={it.request_id ?? ''}
                data-overridden={it.overridden ? 'true' : 'false'}
              >
                <td className="cc-num cc-muted">{it.pos}</td>
                <td title={it.error ?? undefined}>{it.filename}</td>
                <td>{it.unit}</td>
                <td>{it.urgent ? <span className="cc-urgent">ด่วน</span> : <span className="cc-muted">–</span>}</td>
                <td>{it.answer ? it.answer.label : ''}</td>
                <td className="cc-num">{it.answer ? `${it.answer.p_pct}%` : ''}</td>
                <td style={{ whiteSpace: 'normal', minWidth: 200 }}>{it.summary_th ?? ''}</td>
                <td>
                  <Badge s={it.status} />
                </td>
                <td>{changed || it.overridden ? <Badge s={it.original_status} /> : <span className="cc-muted">–</span>}</td>
                <td className="cc-num">{it.seq ?? ''}</td>
                <td className="cc-num">{it.attempts}</td>
                <td className="cc-mono">{it.upstream ?? ''}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default async function BatchPage({ params }: Props) {
  const { id } = await params;
  const self = `/batches/${encodeURIComponent(id)}`;
  const user = await getCurrentUser();
  if (!user) redirect(`/login?next=${encodeURIComponent(self)}`);
  if (user.role !== 'staff' && user.role !== 'reviewer') redirect(`/login?next=${encodeURIComponent(self)}&denied=1`);

  let s: BatchSummary | null = null;
  let loadError = '';
  try {
    s = await getBatchSummary(id, user);
  } catch (e) {
    console.error('[batches/[id]] getBatchSummary:', e);
    loadError = 'โหลดข้อมูลชุดไม่สำเร็จ กำลังลองใหม่…';
  }

  if (loadError) {
    return (
      <main className="cc-main">
        <meta httpEquiv="refresh" content={String(REFRESH_SEC)} />
        <h1 className="cc-h1">รายละเอียดชุด</h1>
        <p className="cc-error" role="alert">
          {loadError}
        </p>
      </main>
    );
  }
  if (!s) notFound();

  const thumbs = await loadThumbs(s.top);
  const unit = UNIT_LABEL[s.batch.unit as keyof typeof UNIT_LABEL] ?? s.batch.unit;

  return (
    <main className="cc-main" data-testid="batch-page" data-batch={s.batch.id}>
      {!s.done && <meta httpEquiv="refresh" content={String(REFRESH_SEC)} />}
      <h1 className="cc-h1">
        รายละเอียดชุด{' '}
        {s.batch.urgent && (
          <span className="cc-urgent" style={{ fontSize: 16 }}>
            ด่วน
          </span>
        )}
      </h1>
      <p className="cc-sub">
        <span className="cc-mono">{s.batch.id}</span> · หน่วยงาน {unit}
        {s.batch.username ? ` · ส่งโดย ${s.batch.username}` : ''} · รับเมื่อ {fmtTime(s.batch.received_at)} ·{' '}
        {s.batch.count} ภาพ ·{' '}
        {s.done ? (
          <span style={{ color: '#16a34a' }}>ตรวจครบแล้ว</span>
        ) : (
          <span>
            ค้าง {s.pending} รายการ · รีเฟรชเองทุก {REFRESH_SEC} วินาที
          </span>
        )}{' '}
        · <a href="/results">ดูผลทั้งหมด</a>
      </p>

      <SummaryCard s={s} thumbs={thumbs} />

      <h2 style={{ fontSize: 16, margin: '0 0 10px' }}>รายการในชุด</h2>
      <ItemsTable s={s} />
    </main>
  );
}
