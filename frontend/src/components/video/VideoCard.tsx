import { Link } from "react-router";

import type { VideoCard as Card } from "../../api/social";
import { formatDuration, formatViews, timeAgo } from "../../lib/format";
import { Avatar } from "../ui/Avatar";
import styles from "./VideoCard.module.css";

export function watchUrl(id: string, list?: string): string {
  return `/watch?v=${id}${list ? `&list=${list}` : ""}`;
}

function Thumb({ video, list }: { video: Card; list?: string }) {
  return (
    <Link to={watchUrl(video.id, list)} className={styles.thumb} tabIndex={-1} aria-hidden="true">
      {video.thumbnail_url ? (
        <img src={video.thumbnail_url} alt="" loading="lazy" />
      ) : (
        <span className={styles.noThumb} />
      )}
      {video.duration_s != null && (
        <span className={styles.duration}>{formatDuration(video.duration_s)}</span>
      )}
    </Link>
  );
}

/** Grid card (home, channel, search on wide screens): FEED-02. */
export function VideoCard({ video, hideChannel = false }: { video: Card; hideChannel?: boolean }) {
  return (
    <article className={styles.card}>
      <Thumb video={video} />
      <div className={styles.details}>
        {!hideChannel && (
          <Link
            to={`/@${video.channel.handle}`}
            className={styles.avatar}
            aria-label={video.channel.title}
          >
            <Avatar
              title={video.channel.title}
              seed={video.channel.id}
              src={video.channel.avatar_url}
              size={36}
            />
          </Link>
        )}
        <div className={styles.text}>
          <h3 className={styles.title}>
            <Link to={watchUrl(video.id)} title={video.title}>
              {video.title}
            </Link>
          </h3>
          {!hideChannel && (
            <Link to={`/@${video.channel.handle}`} className={styles.meta}>
              {video.channel.title}
            </Link>
          )}
          <div className={styles.meta}>
            {formatViews(video.views_count)} · {timeAgo(video.published_at)}
          </div>
        </div>
      </div>
    </article>
  );
}

/** Horizontal card (recommendations, playlists, search). */
export function CompactVideoCard({
  video,
  list,
  active = false,
  index,
}: {
  video: Card;
  list?: string;
  active?: boolean;
  index?: number;
}) {
  return (
    <article className={`${styles.compact} ${active ? styles.active : ""}`}>
      {index != null && <span className={styles.index}>{active ? "▶" : index}</span>}
      <Thumb video={video} list={list} />
      <div className={styles.text}>
        <h3 className={styles.compactTitle}>
          <Link to={watchUrl(video.id, list)} title={video.title}>
            {video.title}
          </Link>
        </h3>
        <Link to={`/@${video.channel.handle}`} className={styles.meta}>
          {video.channel.title}
        </Link>
        <div className={styles.meta}>
          {formatViews(video.views_count)} · {timeAgo(video.published_at)}
        </div>
      </div>
    </article>
  );
}

export function VideoCardSkeleton() {
  return (
    <div className={styles.card} aria-hidden="true">
      <div className={`${styles.thumb} ${styles.skeleton}`} />
      <div className={styles.details}>
        <div className={`${styles.skeletonAvatar} ${styles.skeleton}`} />
        <div className={styles.text}>
          <div className={`${styles.skeletonLine} ${styles.skeleton}`} />
          <div className={`${styles.skeletonShort} ${styles.skeleton}`} />
        </div>
      </div>
    </div>
  );
}

/** Loading placeholders for compact lists: search, playlists, recommendations (UI-04). */
export function CompactVideoListSkeleton({ count = 6 }: { count?: number }) {
  return (
    <div className={styles.skeletonList} role="status" aria-busy="true">
      <span className="visually-hidden">Загрузка…</span>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className={styles.compact} aria-hidden="true">
          <div className={`${styles.thumb} ${styles.skeleton}`} />
          <div className={styles.text}>
            <div className={`${styles.skeletonLine} ${styles.skeleton}`} />
            <div className={`${styles.skeletonShort} ${styles.skeleton}`} />
          </div>
        </div>
      ))}
    </div>
  );
}
