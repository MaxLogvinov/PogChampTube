import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router";

import { ApiError } from "../api/client";
import { getFeed, type VideoCard } from "../api/social";
import { getVideo, recordView, videoKeys } from "../api/videos";
import { Player } from "../components/player/Player";
import { SubscribeButton } from "../components/social/SubscribeButton";
import { VideoActions } from "../components/social/VideoActions";
import { Avatar } from "../components/ui/Avatar";
import { watchUrl } from "../components/video/VideoCard";
import { NotFoundPage } from "./StatusPages";
import styles from "./ShortsPage.module.css";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * /shorts and /shorts/:id (SHORT-*): a vertical feed, one Short per screen, scroll or swipe to
 * the next. Only the Short on screen loads its player; the URL follows it.
 */
/** Route wrapper: scrolling replaces the URL (state.shortsScroll) and keeps the feed; any
 *  other navigation to /shorts (sidebar, a link) starts a fresh feed. */
export function ShortsRoute() {
  const location = useLocation();
  const [key, setKey] = useState(location.key);
  const fromScroll = (location.state as { shortsScroll?: boolean } | null)?.shortsScroll;
  if (!fromScroll && key !== location.key) setKey(location.key);
  return <ShortsPage key={key} />;
}

function ShortsPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const feed = useInfiniteQuery({
    queryKey: ["feed", "shorts"],
    queryFn: ({ pageParam }) => getFeed(pageParam, "shorts"),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  // The Short opened by link stays first: the URL then follows scrolling without reordering.
  const [startId] = useState(id);
  const [active, setActive] = useState<string | undefined>(id);

  if (startId && !UUID_RE.test(startId)) return <NotFoundPage />;
  const listed = feed.data?.pages.flatMap((p) => p.items) ?? [];
  const ids = startId
    ? [startId, ...listed.map((v) => v.id).filter((v) => v !== startId)]
    : listed.map((v) => v.id);
  const cards = new Map<string, VideoCard>(listed.map((v) => [v.id, v]));

  if (feed.isPending && !startId) return <p className={styles.notice}>Загрузка…</p>;
  if (feed.isError && !startId) {
    return <p className={styles.notice}>Не удалось загрузить Shorts. Обновите страницу.</p>;
  }
  if (!ids.length) {
    return (
      <p className={styles.notice}>
        Shorts пока нет. Загрузите вертикальное видео до 3 минут — оно появится здесь.
      </p>
    );
  }

  return (
    <div
      className={styles.feed}
      role="feed"
      aria-label="Shorts"
      // Keyboard: the feed is focusable; arrows and Page keys move by one Short.
      tabIndex={0}
      onKeyDown={(e) => {
        const step = { ArrowDown: 1, PageDown: 1, ArrowUp: -1, PageUp: -1 }[e.key];
        if (!step) return;
        e.preventDefault();
        e.currentTarget.scrollBy({ top: step * e.currentTarget.clientHeight, behavior: "smooth" });
      }}
    >
      {ids.map((vid, i) => (
        <ShortSlide
          key={vid}
          id={vid}
          card={cards.get(vid)}
          active={(active ?? ids[0]) === vid}
          onVisible={() => {
            setActive(vid);
            if (vid !== id) {
              navigate(`/shorts/${vid}`, { replace: true, state: { shortsScroll: true } });
            }
            if (i >= ids.length - 2 && feed.hasNextPage && !feed.isFetchingNextPage) {
              void feed.fetchNextPage();
            }
          }}
        />
      ))}
    </div>
  );
}

function ShortSlide({
  id,
  card,
  active,
  onVisible,
}: {
  id: string;
  card: VideoCard | undefined;
  active: boolean;
  onVisible: () => void;
}) {
  const ref = useRef<HTMLElement>(null);
  const visibleRef = useRef(onVisible);
  useEffect(() => {
    visibleRef.current = onVisible; // the observer always calls the latest callback
  });

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(
      ([entry]) => entry?.isIntersecting && visibleRef.current(),
      { threshold: 0.6 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <article ref={ref} className={styles.slide} aria-label={card?.title ?? "Shorts"}>
      {active ? (
        <ActiveShort id={id} />
      ) : (
        <ShortLayout>
          {card?.thumbnail_url && (
            <img
              className={styles.cover}
              src={card.thumbnail_url}
              alt=""
              loading="lazy"
              decoding="async"
            />
          )}
        </ShortLayout>
      )}
    </article>
  );
}

function ActiveShort({ id }: { id: string }) {
  const viewedRef = useRef(false);
  const video = useQuery({
    queryKey: videoKeys.one(id),
    queryFn: () => getVideo(id),
    retry: (count, e) => !(e instanceof ApiError && e.status < 500) && count < 2,
  });
  if (video.error instanceof ApiError && video.error.status === 404) {
    return <ShortLayout>Видео недоступно</ShortLayout>;
  }
  if (!video.data) return <ShortLayout loading />;
  const v = video.data;
  if (!v.is_short) return <Navigate to={watchUrl(v.id)} replace />; // a regular video
  return (
    <ShortLayout
      info={
        <>
          <h1 className={styles.title}>{v.title}</h1>
          <div className={styles.channel}>
            <Link to={`/@${v.channel.handle}`} className={styles.channelLink}>
              <Avatar
                title={v.channel.title}
                seed={v.channel.id}
                src={v.channel.avatar_url}
                size={32}
              />
              <span>{v.channel.title}</span>
            </Link>
            <SubscribeButton
              handle={v.channel.handle}
              channelId={v.channel.id}
              subscribed={v.viewer_subscribed}
            />
          </div>
          <div className={styles.actions}>
            <VideoActions video={v} />
            <Link to={watchUrl(v.id)} className={styles.comments}>
              Комментарии ({v.comments_count})
            </Link>
          </div>
        </>
      }
    >
      {v.hls_url ? (
        <Player
          src={v.hls_url}
          poster={v.thumbnail_url}
          title={v.title}
          vertical
          onPlaybackStart={() => {
            if (viewedRef.current) return;
            viewedRef.current = true; // once per slide view; the API dedupes per day (SOC-09)
            void recordView(v.id).catch(() => undefined);
          }}
        />
      ) : (
        <span>Видео недоступно</span>
      )}
    </ShortLayout>
  );
}

/**
 * Every slide — off screen, loading or playing — has the same geometry, so the next Short
 * scrolls in exactly where it will play (no sideways jump when it becomes active). The info
 * column does not take part in centring: it is positioned next to (or under) the frame.
 */
function ShortLayout({
  children,
  info,
  loading = false,
}: {
  children?: ReactNode;
  info?: ReactNode;
  loading?: boolean;
}) {
  return (
    <div className={styles.short}>
      <div
        className={`${styles.frame} ${loading ? styles.loading : ""}`}
        aria-busy={loading || undefined}
      >
        {children}
      </div>
      <div className={styles.info}>{info}</div>
    </div>
  );
}
