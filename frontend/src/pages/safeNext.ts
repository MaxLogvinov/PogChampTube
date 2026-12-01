/** Post-login redirect target from `?next=`: only same-site paths (no open redirect). */

// Control characters and backslashes: URL parsing drops tabs/newlines, so "/<TAB>/evil.com"
// would become "//evil.com"; browsers also treat "\" like "/".
// eslint-disable-next-line no-control-regex
const UNSAFE_CHARS = /[\u0000-\u001f\u007f\\]/;

export function safeNext(raw: string | null): string {
  if (!raw || UNSAFE_CHARS.test(raw)) return "/";
  // Must be a path on this site: "/x", not "//evil.com" or "https://evil.com".
  if (!raw.startsWith("/") || raw.startsWith("//")) return "/";
  if (raw.startsWith("/login") || raw.startsWith("/register")) return "/";
  return raw;
}
