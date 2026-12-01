/** Post-login redirect target from `?next=`: only same-site paths (no open redirect). */
export function safeNext(raw: string | null): string {
  if (!raw) return "/";
  // Must be a path on this site: "/x", not "//evil.com", "/\\evil.com" or "https://evil.com".
  if (!raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return "/";
  if (raw.startsWith("/login") || raw.startsWith("/register")) return "/";
  return raw;
}
