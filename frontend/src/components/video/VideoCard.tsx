import type React from "react";
import { Link } from "react-router";

import type { VideoCard as Card } from "../../api/social";
import { formatDuration, formatViews, timeAgo } from "../../lib/format";
import { Avatar } from "../ui/Avatar";
import styles from "./VideoCard.module.css";

export function watchUrl(id: string, list?: string): string {
  return `/watch?v=${id}${list ? `&list=${list}` : ""}`;
}

export const shortsUrl = (id: string) => `/shorts/${id}`;

/** Shorts open in the vertical Shorts player (outside playlists), like on YouTube. */
export const videoUrl = (video: Card, list?: string) =>
  video.is_short && !list ? shortsUrl(video.id) : watchUrl(video.id, list);

function Thumb({ video, list }: { video: Card; list?: string }) {
  return (
    <Link
      to={videoUrl(video, list)}
      className={`${styles.thumb} ${video.is_short ? styles.shortThumb : ""}`}
      tabIndex={-1}
      aria-hidden="true"
    >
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
            <Link to={videoUrl(video)} title={video.title}>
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
          <Link to={videoUrl(video, list)} title={video.title}>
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

/** Vertical card for the Shorts shelf (SHORT-*). */
export function ShortCard({ video }: { video: Card }) {
  return (
    <article className={styles.short}>
      <Link to={shortsUrl(video.id)} className={styles.shortCover} tabIndex={-1} aria-hidden="true">
        {video.thumbnail_url ? (
          <img src={video.thumbnail_url} alt="" loading="lazy" />
        ) : (
          <span className={styles.noThumb} />
        )}
      </Link>
      <h3 className={styles.title}>
        <Link to={shortsUrl(video.id)} title={video.title}>
          {video.title}
        </Link>
      </h3>
      <div className={styles.meta}>{formatViews(video.views_count)}</div>
    </article>
  );
}

/** Search result row: large thumbnail, title, meta, channel and a description snippet. */
export function SearchResultCard({
  video,
  meta,
  action,
}: {
  video: Card;
  /** Replaces the views/date line (e.g. "watched 2 hours ago" in History). */
  meta?: string;
  action?: React.ReactNode;
}) {
  return (
    <article className={styles.result}>
      <Thumb video={video} />
      <div className={styles.resultText}>
        <div className={styles.resultHead}>
          <h3 className={styles.resultTitle}>
            <Link to={videoUrl(video)} title={video.title}>
              {video.title}
            </Link>
          </h3>
          {action}
        </div>
        <div className={styles.meta}>
          {meta ?? `${formatViews(video.views_count)} · ${timeAgo(video.published_at)}`}
        </div>
        <Link to={`/@${video.channel.handle}`} className={`${styles.meta} ${styles.resultChannel}`}>
          <Avatar
            title={video.channel.title}
            seed={video.channel.id}
            src={video.channel.avatar_url}
            size={24}
          />
          {video.channel.title}
        </Link>
        {/* Plain text: React escapes it (SEC-02). */}
        {video.description_snippet && video.description_snippet !== "#shorts" && (
          <p className={styles.snippet}>{video.description_snippet}</p>
        )}
      </div>
    </article>
  );
}

export function SearchResultsSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className={styles.results} role="status" aria-busy="true">
      <span className="visually-hidden">Загрузка…</span>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className={styles.result} aria-hidden="true">
          <div className={`${styles.thumb} ${styles.skeleton}`} />
          <div className={styles.resultText}>
            <div className={`${styles.skeletonLine} ${styles.skeleton}`} />
            <div className={`${styles.skeletonShort} ${styles.skeleton}`} />
          </div>
        </div>
      ))}
    </div>
  );
}
