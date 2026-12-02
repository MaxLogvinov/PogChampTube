import { useInfiniteQuery } from "@tanstack/react-query";

import { getFeed } from "../api/social";
import { VideoGrid } from "../components/video/VideoGrid";
import styles from "./Page.module.css";

export function HomePage() {
  const query = useInfiniteQuery({
    queryKey: ["feed"],
    queryFn: ({ pageParam }) => getFeed(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  return (
    <div className={styles.content}>
      <VideoGrid query={query} empty="Здесь пока нет видео. Загрузите первое!" />
    </div>
  );
}
