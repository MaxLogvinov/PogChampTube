/* Our own mark: a gradient "speech-bubble" with a play glyph. Not the YouTube logo. */
import styles from "./Logo.module.css";

export function Logo() {
  return (
    <span className={styles.logo}>
      <svg viewBox="0 0 32 24" width={32} height={24} aria-hidden="true" focusable="false">
        <defs>
          <linearGradient id="pct-logo" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="var(--brand)" />
            <stop offset="1" stopColor="var(--brand-2)" />
          </linearGradient>
        </defs>
        <path
          d="M6 1h20a5 5 0 0 1 5 5v9a5 5 0 0 1-5 5H13l-6 4v-4H6a5 5 0 0 1-5-5V6a5 5 0 0 1 5-5Z"
          fill="url(#pct-logo)"
        />
        <path d="M13 6.5v8l7-4-7-4Z" fill="#fff" />
      </svg>
      <span className={styles.word}>
        PogChamp<b>Tube</b>
      </span>
    </span>
  );
}
