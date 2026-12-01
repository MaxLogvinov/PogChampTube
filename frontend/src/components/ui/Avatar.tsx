import styles from "./Avatar.module.css";

const PALETTE = [
  "#e91e63",
  "#9c27b0",
  "#3f51b5",
  "#0288d1",
  "#00897b",
  "#689f38",
  "#f57c00",
  "#6d4c41",
];

function colorFor(seed: string): string {
  let h = 0;
  for (const ch of seed) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return PALETTE[h % PALETTE.length] ?? PALETTE[0]!;
}

interface Props {
  title: string;
  seed: string;
  src?: string | null;
  size?: number;
}

/** Channel avatar: the uploaded image, or the first letter on a stable colour. */
export function Avatar({ title, seed, src, size = 32 }: Props) {
  const style = { width: size, height: size, fontSize: Math.round(size * 0.5) };
  if (src) {
    return <img className={styles.avatar} src={src} alt="" width={size} height={size} />;
  }
  return (
    <span
      className={styles.avatar}
      style={{ ...style, background: colorFor(seed) }}
      aria-hidden="true"
    >
      {title.trim().charAt(0).toUpperCase() || "?"}
    </span>
  );
}
