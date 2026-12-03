import { useQuery } from "@tanstack/react-query";

import { getFeed } from "../../api/social";
import { ShortsIcon } from "../ui/icons";
import { ShortCard } from "./VideoCard";
import styles from "./ShortsShelf.module.css";

/** «Shorts» row on the home page (SHORT-*): newest vertical videos, scrolls sideways. */
export function ShortsShelf() {
  const shorts = useQuery({
    queryKey: ["feed", "shorts-shelf"],
    queryFn: () => getFeed(null, "shorts", 12),
  });
  const items = shorts.data?.items ?? [];
  if (!items.length) return null; // nothing to show (or still loading): no empty shelf
  return (
    <section className={styles.shelf} aria-labelledby="shorts-shelf-title">
      <h2 id="shorts-shelf-title" className={styles.title}>
        <ShortsIcon className={styles.icon} />
        Shorts
      </h2>
      <div className={styles.row}>
        {items.map((v) => (
          <ShortCard key={v.id} video={v} />
        ))}
      </div>
    </section>
  );
}
