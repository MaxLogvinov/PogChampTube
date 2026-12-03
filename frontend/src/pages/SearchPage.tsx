import { useInfiniteQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { search } from "../api/social";
import { SearchResultCard, SearchResultsSkeleton } from "../components/video/VideoCard";
import cardStyles from "../components/video/VideoCard.module.css";
import styles from "./Page.module.css";

export function SearchPage() {
  const [params] = useSearchParams();
  const q = (params.get("q") ?? "").trim().slice(0, 100);
  const query = useInfiniteQuery({
    queryKey: ["search", q],
    queryFn: ({ pageParam }) => search(q, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: q.length > 0,
  });

  if (!q) return <p className={styles.notice}>Введите запрос в строке поиска.</p>;
  const videos = query.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <div className={styles.narrow}>
      {query.isPending && <SearchResultsSkeleton />}
      {query.isError && <p className={styles.notice}>Не удалось выполнить поиск.</p>}
      {query.isSuccess && videos.length === 0 && (
        <p className={styles.notice}>По запросу «{q}» ничего не найдено.</p>
      )}
      <div className={cardStyles.results}>
        {videos.map((v) => (
          <SearchResultCard key={v.id} video={v} />
        ))}
      </div>
      {query.hasNextPage && (
        <button
          type="button"
          className={styles.button}
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Показать ещё
        </button>
      )}
    </div>
  );
}
