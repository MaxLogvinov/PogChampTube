import { type InfiniteData, type UseInfiniteQueryResult } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import type { Page, VideoCard as Card } from "../../api/social";
import { VideoCard, VideoCardSkeleton } from "./VideoCard";
import styles from "./VideoGrid.module.css";

interface Props {
  query: UseInfiniteQueryResult<InfiniteData<Page<Card>>>;
  empty: string;
  hideChannel?: boolean;
}

/** Responsive 1–5 column grid (UI-02) with skeletons (UI-04) and infinite scroll (FEED-01). */
export function VideoGrid({ query, empty, hideChannel }: Props) {
  const sentinelRef = useRef<HTMLDivElement>(null);
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = query;

  useEffect(() => {
    const el = sentinelRef.current;
    if (!el || !hasNextPage) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting) && !isFetchingNextPage) void fetchNextPage();
      },
      { rootMargin: "600px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);

  if (query.isPending) {
    return (
      <div className={styles.grid} aria-busy="true">
        {Array.from({ length: 12 }, (_, i) => (
          <VideoCardSkeleton key={i} />
        ))}
      </div>
    );
  }
  if (query.isError) return <p className={styles.message}>Не удалось загрузить видео.</p>;

  const videos = query.data.pages.flatMap((p) => p.items);
  if (videos.length === 0) return <p className={styles.message}>{empty}</p>;

  return (
    <>
      <div className={styles.grid}>
        {videos.map((v) => (
          <VideoCard key={v.id} video={v} hideChannel={hideChannel} />
        ))}
        {isFetchingNextPage &&
          Array.from({ length: 4 }, (_, i) => <VideoCardSkeleton key={`more-${i}`} />)}
      </div>
      <div ref={sentinelRef} />
    </>
  );
}
