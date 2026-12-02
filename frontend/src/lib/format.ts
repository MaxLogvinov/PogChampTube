/** Display helpers in YouTube's Russian style. */

export const plural = (n: number, one: string, few: string, many: string) => {
  const m10 = n % 10;
  const m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
  return many;
};

/** 1:05, 12:34, 1:02:03 */
export function formatDuration(totalSeconds: number | null): string {
  if (totalSeconds == null) return "";
  const s = Math.max(0, Math.round(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

/** 999 → "999", 1 200 → "1,2 тыс.", 3 400 000 → "3,4 млн" */
export function formatCount(n: number): string {
  const fmt = (v: number) => v.toLocaleString("ru-RU", { maximumFractionDigits: 1 });
  if (n < 1000) return String(n);
  if (n < 1_000_000) return `${fmt(n / 1000)} тыс.`;
  return `${fmt(n / 1_000_000)} млн`;
}

export function formatViews(n: number): string {
  return `${formatCount(n)} ${plural(n, "просмотр", "просмотра", "просмотров")}`;
}

/** "3 дня назад" */
export function timeAgo(iso: string | null, now: Date = new Date()): string {
  if (!iso) return "";
  const seconds = Math.max(0, (now.getTime() - new Date(iso).getTime()) / 1000);
  const units: [number, string, string, string][] = [
    [365 * 86400, "год", "года", "лет"],
    [30 * 86400, "месяц", "месяца", "месяцев"],
    [7 * 86400, "неделю", "недели", "недель"],
    [86400, "день", "дня", "дней"],
    [3600, "час", "часа", "часов"],
    [60, "минуту", "минуты", "минут"],
  ];
  for (const [size, one, few, many] of units) {
    if (seconds >= size) {
      const n = Math.floor(seconds / size);
      return `${n} ${plural(n, one, few, many)} назад`;
    }
  }
  return "только что";
}

export function formatDate(iso: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024 ** 2) return `${Math.max(1, Math.round(bytes / 1024))} КБ`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} МБ`;
  return `${(bytes / 1024 ** 3).toFixed(2)} ГБ`;
}
