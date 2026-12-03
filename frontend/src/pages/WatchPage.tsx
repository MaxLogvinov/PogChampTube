import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import { getPlaylist, getRecommendations } from "../api/social";
import { getVideo, recordView, type Video, videoKeys } from "../api/videos";
import { StaffVideoBar } from "../components/moderation/StaffVideoBar";
import { Player } from "../components/player/Player";
import { Comments } from "../components/social/Comments";
import { SubscribeButton } from "../components/social/SubscribeButton";
import { VideoActions } from "../components/social/VideoActions";
import {
  CompactVideoCard,
  CompactVideoListSkeleton,
  watchUrl,
} from "../components/video/VideoCard";
import { Avatar } from "../components/ui/Avatar";
import { formatCount, formatDate, formatViews, plural, timeAgo } from "../lib/format";
import { NotFoundPage } from "./StatusPages";
import styles from "./WatchPage.module.css";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function WatchPage() {
  const [params] = useSearchParams();
  const id = params.get("v") ?? "";
  const rawList = params.get("list");
  const list = rawList && UUID_RE.test(rawList) ? rawList : null;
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
  return <Watch key={query.data.id} video={query.data} list={list} />;
}

function Watch({ video, list }: { video: Video; list: string | null }) {
  const viewedRef = useRef(false);
  const [subscribers, setSubscribers] = useState(video.channel_subscribers);
  const onPlaybackStart = () => {
    if (viewedRef.current) return;
    viewedRef.current = true; // count once per page view; the API dedupes per day (SOC-09)
    void recordView(video.id).catch(() => undefined);
  };

  return (
    <div className={styles.page}>
      <div className={styles.primary}>
        {video.hls_url ? (
          <Player
            src={video.hls_url}
            poster={video.thumbnail_url}
            title={video.title}
            onPlaybackStart={onPlaybackStart}
          />
        ) : (
          <OwnerStatus video={video} />
        )}
        <StaffVideoBar video={video} />
        <h1 className={styles.title}>{video.title}</h1>
        <div className={styles.actionsRow}>
          <div className={styles.owner}>
            <Link to={`/@${video.channel.handle}`} aria-label={video.channel.title}>
              <Avatar
                title={video.channel.title}
                seed={video.channel.id}
                src={video.channel.avatar_url}
                size={40}
              />
            </Link>
            <div className={styles.channel}>
              <Link to={`/@${video.channel.handle}`} className={styles.channelTitle}>
                {video.channel.title}
              </Link>
              <span className={styles.channelHandle}>{formatSubscribers(subscribers)}</span>
            </div>
            <SubscribeButton
              handle={video.channel.handle}
              channelId={video.channel.id}
              subscribed={video.viewer_subscribed}
              onChange={(_, count) => setSubscribers(count)}
            />
            {video.can_edit && (
              <Link to="/studio" className={styles.chip}>
                Изменить видео
              </Link>
            )}
          </div>
          <div className={styles.actions}>
            <VideoActions video={video} />
          </div>
        </div>
        <Description video={video} />
        {video.status === "ready" && <Comments videoId={video.id} count={video.comments_count} />}
      </div>
      <aside className={styles.secondary} aria-label="Рекомендации">
        {list && <PlaylistPanel listId={list} currentId={video.id} />}
        <Recommendations videoId={video.id} />
      </aside>
    </div>
  );
}

function PlaylistPanel({ listId, currentId }: { listId: string; currentId: string }) {
  const navigate = useNavigate();
  const playlist = useQuery({
    queryKey: ["playlist", listId],
    queryFn: () => getPlaylist(listId),
    retry: false,
  });
  const items = playlist.data?.items ?? [];
  const index = items.findIndex((v) => v.id === currentId);
  const next = index >= 0 ? items[index + 1] : undefined;
  if (!playlist.data) return null;
  return (
    <div className={styles.playlistPanel}>
      <div className={styles.playlistHead}>
        <Link to={`/playlist?list=${listId}`} className={styles.channelTitle}>
          {playlist.data.title}
        </Link>
        <span className={styles.channelHandle}>
          {playlist.data.channel.title} · {index + 1}/{items.length}
        </span>
        {next && (
          <button
            type="button"
            className={styles.chip}
            onClick={() => navigate(watchUrl(next.id, listId))}
          >
            Следующее видео
          </button>
        )}
      </div>
      <div className={styles.playlistItems}>
        {items.map((v, i) => (
          <CompactVideoCard
            key={v.id}
            video={v}
            list={listId}
            index={i + 1}
            active={v.id === currentId}
          />
        ))}
      </div>
    </div>
  );
}

function Recommendations({ videoId }: { videoId: string }) {
  const recs = useQuery({
    queryKey: ["recommendations", videoId],
    queryFn: () => getRecommendations(videoId),
  });
  if (recs.isPending) return <CompactVideoListSkeleton count={8} />;
  if (!recs.data?.length) return <p className={styles.muted}>Других видео пока нет.</p>;
  return (
    <div className={styles.recommendations}>
      {recs.data.map((v) => (
        <CompactVideoCard key={v.id} video={v} />
      ))}
    </div>
  );
}

const formatSubscribers = (n: number) =>
  `${formatCount(n)} ${plural(n, "подписчик", "подписчика", "подписчиков")}`;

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
