import { useInfiniteQuery } from "@tanstack/react-query";

import { getFeed } from "../api/social";
import { ShortsShelf } from "../components/video/ShortsShelf";
import { VideoGrid } from "../components/video/VideoGrid";
import styles from "./Page.module.css";

export function HomePage() {
  const query = useInfiniteQuery({
    queryKey: ["feed", "videos"],
    queryFn: ({ pageParam }) => getFeed(pageParam, "videos"),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  return (
    <div className={styles.content}>
      <ShortsShelf />
      <VideoGrid query={query} empty="Здесь пока нет видео. Загрузите первое!" />
    </div>
  );
}
