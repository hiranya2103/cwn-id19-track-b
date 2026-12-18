/**
 * โลโก้ StormEye · ใช้ public/logo.svg ถ้ามี (B08) ไม่งั้นวาดตาพายุแบบง่ายสีหลัก #1d4ed8
 * Server Component (ตรวจไฟล์ตอน render)
 */
import { existsSync } from 'node:fs';
import { join } from 'node:path';

let cached: boolean | null = null;
function hasLogoFile(): boolean {
  if (cached === null) {
    try {
      cached = existsSync(join(process.cwd(), 'public', 'logo.svg'));
    } catch {
      cached = false;
    }
  }
  return cached;
}

export default function Logo() {
  if (hasLogoFile()) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src="/logo.svg" alt="StormEye" />;
  }
  return (
    <svg viewBox="0 0 64 64" role="img" aria-label="StormEye">
      <rect width="64" height="64" rx="14" fill="#1d4ed8" />
      <path d="M32 10c-9 0-17 5-20 13 5-5 12-6 17-4-9 1-15 8-15 15 0 10 9 18 19 18 9 0 17-5 20-13-5 5-12 6-17 4 9-1 15-8 15-15 0-10-9-18-19-18z" fill="#dbeafe" />
      <circle cx="32" cy="32" r="7" fill="#1d4ed8" />
      <circle cx="32" cy="32" r="3" fill="#fff" />
    </svg>
  );
}
