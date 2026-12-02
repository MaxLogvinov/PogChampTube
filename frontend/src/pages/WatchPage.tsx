import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import { getVideo, type Video, videoKeys } from "../api/videos";
import { Player } from "../components/player/Player";
import { Avatar } from "../components/ui/Avatar";
import { formatDate, formatViews, timeAgo } from "../lib/format";
import { NotFoundPage } from "./StatusPages";
import styles from "./WatchPage.module.css";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function WatchPage() {
  const [params] = useSearchParams();
  const id = params.get("v") ?? "";
  const valid = UUID_RE.test(id);
  const query = useQuery({
    queryKey: videoKeys.one(id),
    queryFn: () => getVideo(id),
    enabled: valid,
    retry: (count, e) => !(e instanceof ApiError && e.status < 500) && count < 2,
    // An owner looking at a video still being processed sees it become playable.
    refetchInterval: (q) =>
      q.state.data && ["queued", "processing", "uploading"].includes(q.state.data.status)
        ? 3000
        : false,
  });

  if (!valid || (query.error instanceof ApiError && query.error.status === 404)) {
    return <NotFoundPage />;
  }
  if (query.isPending) return <WatchSkeleton />;
  if (query.isError) {
    return <div className={styles.page}>Не удалось загрузить видео. Обновите страницу.</div>;
  }
  // key: a different video starts with fresh player/description state.
  return <Watch key={query.data.id} video={query.data} />;
}

function Watch({ video }: { video: Video }) {
  return (
    <div className={styles.page}>
      <div className={styles.primary}>
        {video.hls_url ? (
          <Player src={video.hls_url} poster={video.thumbnail_url} title={video.title} />
        ) : (
          <OwnerStatus video={video} />
        )}
        <h1 className={styles.title}>{video.title}</h1>
        <div className={styles.owner}>
          <Avatar
            title={video.channel.title}
            seed={video.channel.id}
            src={video.channel.avatar_url}
            size={40}
          />
          <div className={styles.channel}>
            <span className={styles.channelTitle}>{video.channel.title}</span>
            <span className={styles.channelHandle}>@{video.channel.handle}</span>
          </div>
          {video.can_edit && (
            <Link to="/upload" className={styles.chip}>
              Загрузить ещё
            </Link>
          )}
        </div>
        <Description video={video} />
      </div>
      <aside className={styles.secondary} aria-label="Рекомендации">
        <p className={styles.muted}>Рекомендации появятся вместе с лентой (этап 5).</p>
      </aside>
    </div>
  );
}

function OwnerStatus({ video }: { video: Video }) {
  const text =
    video.moderation_state === "hidden"
      ? video.can_edit
        ? "Видео скрыто модерацией и недоступно зрителям."
        : "Видео скрыто модерацией."
      : video.status === "failed"
        ? (video.failure_reason ?? "Не удалось обработать видео")
        : video.status === "uploading"
          ? "Файл ещё не загружен."
          : video.status === "ready"
            ? "Видео недоступно для воспроизведения"
            : "Видео обрабатывается. Страница обновится сама.";
  return (
    <div className={styles.placeholder} role="status">
      {text}
    </div>
  );
}

function Description({ video }: { video: Video }) {
  const [expanded, setExpanded] = useState(false);
  const long = video.description.length > 200 || video.description.split("\n").length > 3;
  return (
    <div className={styles.description}>
      <div className={styles.meta}>
        <span>{formatViews(video.views_count)}</span>
        <span title={formatDate(video.published_at ?? video.created_at)}>
          {timeAgo(video.published_at ?? video.created_at)}
        </span>
        {video.visibility !== "public" && (
          <span className={styles.badge}>
            {video.visibility === "private" ? "Ограниченный доступ" : "Доступ по ссылке"}
          </span>
        )}
      </div>
      {/* Rendered as text: React escapes it, no HTML is ever interpreted (SEC-02). */}
      <p className={`${styles.descriptionText} ${expanded || !long ? "" : styles.clamped}`}>
        {video.description || "Без описания"}
      </p>
      {long && (
        <button type="button" className={styles.more} onClick={() => setExpanded(!expanded)}>
          {expanded ? "Свернуть" : "Ещё"}
        </button>
      )}
    </div>
  );
}

function WatchSkeleton() {
  return (
    <div className={styles.page} aria-busy="true">
      <div className={styles.primary}>
        <div className={`${styles.skeleton} ${styles.skeletonPlayer}`} />
        <div className={`${styles.skeleton} ${styles.skeletonLine}`} />
        <div className={`${styles.skeleton} ${styles.skeletonShort}`} />
      </div>
    </div>
  );
}
