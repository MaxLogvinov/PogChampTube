import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { clearHistory, getHistory, removeFromHistory } from "../api/social";
import socialStyles from "../components/social/Social.module.css";
import { Dialog } from "../components/ui/Dialog";
import { CloseIcon } from "../components/ui/icons";
import { SearchResultCard, SearchResultsSkeleton } from "../components/video/VideoCard";
import cardStyles from "../components/video/VideoCard.module.css";
import { useMe } from "../hooks/useAuth";
import { timeAgo } from "../lib/format";
import styles from "./HistoryPage.module.css";

const KEY = ["history"] as const;

/** «История» (HIST-*): videos I started playing, latest first. */
export function HistoryPage() {
  const { data: me, isPending } = useMe();
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const query = useInfiniteQuery({
    queryKey: KEY,
    queryFn: ({ pageParam }) => getHistory(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: Boolean(me),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: KEY });
  const remove = useMutation({ mutationFn: removeFromHistory, onSuccess: refresh });
  const clear = useMutation({
    mutationFn: clearHistory,
    onSuccess: () => {
      setConfirm(false);
      refresh();
    },
  });

  if (isPending) return <SearchResultsSkeleton />;
  if (!me) return <Navigate to="/login?next=%2Ffeed%2Fhistory" replace />;
  const items = query.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <div className={styles.page}>
      <div className={styles.head}>
        <h1 className={styles.title}>История просмотров</h1>
        {items.length > 0 && (
          <button type="button" className={socialStyles.ghost} onClick={() => setConfirm(true)}>
            Очистить историю
          </button>
        )}
      </div>
      {query.isPending && <SearchResultsSkeleton />}
      {query.isError && <p className={styles.muted}>Не удалось загрузить историю.</p>}
      {remove.isError && (
        <p className={styles.muted} role="alert">
          Не удалось удалить видео из истории. Попробуйте ещё раз.
        </p>
      )}
      {query.isSuccess && items.length === 0 && (
        <p className={styles.muted}>Здесь появятся видео, которые вы начнёте смотреть.</p>
      )}
      <div className={cardStyles.results}>
        {items.map(({ video, watched_at }) => (
          <SearchResultCard
            key={video.id}
            video={video}
            meta={`Просмотрено ${timeAgo(watched_at)}`}
            action={
              <button
                type="button"
                className={styles.remove}
                aria-label={`Удалить из истории: ${video.title}`}
                disabled={remove.isPending && remove.variables === video.id}
                onClick={() => remove.mutate(video.id)}
              >
                <CloseIcon />
              </button>
            }
          />
        ))}
      </div>
      {query.hasNextPage && (
        <button
          type="button"
          className={`${socialStyles.ghost} ${styles.more}`}
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Показать ещё
        </button>
      )}
      {confirm && (
        <Dialog title="Очистить историю просмотров?" onClose={() => setConfirm(false)}>
          <p className={styles.muted}>Счётчики просмотров у видео не изменятся.</p>
          {clear.isError && (
            <p className={styles.muted} role="alert">
              Не удалось очистить историю.
            </p>
          )}
          <div className={socialStyles.formActions}>
            <button type="button" className={socialStyles.ghost} onClick={() => setConfirm(false)}>
              Отмена
            </button>
            <button
              type="button"
              className={socialStyles.primary}
              disabled={clear.isPending}
              onClick={() => clear.mutate()}
            >
              Очистить
            </button>
          </div>
        </Dialog>
      )}
    </div>
  );
}
