import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type FormEvent, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import {
  type Channel,
  getChannel,
  getChannelPlaylists,
  getChannelVideos,
  type ImagePurpose,
  updateMyChannel,
  uploadImage,
} from "../api/social";
import { SubscribeButton } from "../components/social/SubscribeButton";
import socialStyles from "../components/social/Social.module.css";
import { Avatar } from "../components/ui/Avatar";
import { Dialog } from "../components/ui/Dialog";
import { VideoGrid } from "../components/video/VideoGrid";
import { ME_KEY } from "../hooks/useAuth";
import { formatCount, plural, timeAgo } from "../lib/format";
import styles from "./ChannelPage.module.css";
import { NotFoundPage } from "./StatusPages";

const HANDLE_RE = /^@[A-Za-z0-9_]{3,30}$/;

export function ChannelPage() {
  const { handle: raw = "" } = useParams();
  if (!HANDLE_RE.test(raw)) return <NotFoundPage />;
  return <ChannelView key={raw} handle={raw.slice(1).toLowerCase()} />;
}

function ChannelView({ handle }: { handle: string }) {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "playlists" ? "playlists" : "videos";
  const channel = useQuery({
    queryKey: ["channel", handle],
    queryFn: () => getChannel(handle),
    retry: false,
  });
  const [editing, setEditing] = useState(false);

  if (channel.error instanceof ApiError && channel.error.status === 404) return <NotFoundPage />;
  if (channel.isError)
    return <p className={styles.empty}>Не удалось загрузить канал. Обновите страницу.</p>;
  if (!channel.data)
    return (
      <div className={styles.page} role="status" aria-busy="true">
        <span className="visually-hidden">Загрузка…</span>
        <div className={styles.header} aria-hidden="true">
          <div className={`${styles.avatar} ${styles.skeletonAvatar}`} />
          <div className={styles.info}>
            <div className={`${styles.skeletonLine} ${styles.skeletonTitle}`} />
            <div className={styles.skeletonLine} />
          </div>
        </div>
      </div>
    );
  const c = channel.data;

  return (
    <div className={styles.page}>
      {c.banner_url && <img className={styles.banner} src={c.banner_url} alt="" />}
      <header className={styles.header}>
        <div className={styles.avatar}>
          <Avatar title={c.title} seed={c.id} src={c.avatar_url} size={160} />
        </div>
        <div className={styles.info}>
          <h1 className={styles.title}>{c.title}</h1>
          <p className={styles.meta}>
            <span className={styles.handle}>@{c.handle}</span> · {formatCount(c.subscribers_count)}{" "}
            {plural(c.subscribers_count, "подписчик", "подписчика", "подписчиков")} ·{" "}
            {c.videos_count} видео
          </p>
          {c.description && <p className={styles.description}>{c.description}</p>}
          <div className={styles.buttons}>
            {c.can_edit ? (
              <>
                <button
                  type="button"
                  className={socialStyles.pill}
                  onClick={() => setEditing(true)}
                >
                  Настроить вид канала
                </button>
                <Link to="/studio" className={socialStyles.pill}>
                  Управление видео
                </Link>
              </>
            ) : (
              <SubscribeButton
                handle={c.handle}
                channelId={c.id}
                subscribed={c.viewer_subscribed}
              />
            )}
          </div>
        </div>
      </header>
      <nav className={styles.tabs} aria-label="Разделы канала">
        {(["videos", "playlists"] as const).map((t) => (
          <button
            key={t}
            type="button"
            className={tab === t ? styles.tabActive : styles.tab}
            aria-current={tab === t ? "page" : undefined}
            onClick={() => setParams(t === "videos" ? {} : { tab: t })}
          >
            {t === "videos" ? "Видео" : "Плейлисты"}
          </button>
        ))}
      </nav>
      {tab === "videos" ? <ChannelVideos handle={handle} /> : <ChannelPlaylists handle={handle} />}
      {editing && <EditChannelDialog channel={c} onClose={() => setEditing(false)} />}
    </div>
  );
}

function ChannelVideos({ handle }: { handle: string }) {
  const query = useInfiniteQuery({
    queryKey: ["channel-videos", handle],
    queryFn: ({ pageParam }) => getChannelVideos(handle, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  return <VideoGrid query={query} empty="На канале пока нет видео." hideChannel />;
}

function ChannelPlaylists({ handle }: { handle: string }) {
  const playlists = useQuery({
    queryKey: ["channel-playlists", handle],
    queryFn: () => getChannelPlaylists(handle),
  });
  if (playlists.isPending) return <p className={styles.empty}>Загрузка…</p>;
  if (playlists.isError) return <p className={styles.empty}>Не удалось загрузить плейлисты.</p>;
  if (playlists.data.length === 0) return <p className={styles.empty}>Плейлистов пока нет.</p>;
  return (
    <div className={styles.playlists}>
      {playlists.data.map((p) => (
        <Link key={p.id} to={`/playlist?list=${p.id}`} className={styles.playlist}>
          <div className={styles.playlistThumb}>
            {p.thumbnail_url && <img src={p.thumbnail_url} alt="" loading="lazy" />}
            <span className={styles.playlistCount}>{p.videos_count} видео</span>
          </div>
          <span className={styles.playlistTitle}>{p.title}</span>
          <span className={styles.meta}>Обновлено {timeAgo(p.updated_at)}</span>
        </Link>
      ))}
    </div>
  );
}

function EditChannelDialog({ channel, onClose }: { channel: Channel; onClose: () => void }) {
  const qc = useQueryClient();
  const [title, setTitle] = useState(channel.title);
  const [description, setDescription] = useState(channel.description);
  const [busy, setBusy] = useState<ImagePurpose | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["channel", channel.handle] });
    void qc.invalidateQueries({ queryKey: ME_KEY });
  };
  const save = useMutation({
    mutationFn: () => updateMyChannel({ title: title.trim(), description }),
    onSuccess: () => {
      refresh();
      onClose();
    },
  });
  const pick = (purpose: ImagePurpose) => async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(purpose);
    setError(null);
    try {
      await uploadImage(purpose, file);
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Не удалось загрузить изображение");
    } finally {
      setBusy(null);
    }
  };

  return (
    <Dialog
      title="Настройки канала"
      onClose={onClose}
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (title.trim()) save.mutate();
      }}
    >
      <label className={styles.field}>
        <span>Название</span>
        <input
          className={socialStyles.input}
          value={title}
          maxLength={50}
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      <label className={styles.field}>
        <span>Описание</span>
        <textarea
          className={socialStyles.input}
          value={description}
          maxLength={1000}
          rows={4}
          onChange={(e) => setDescription(e.target.value)}
        />
      </label>
      {(["avatar", "banner"] as const).map((purpose) => (
        <label key={purpose} className={styles.field}>
          <span>
            {purpose === "avatar" ? "Фото профиля" : "Баннер"} (JPEG, PNG или WebP, до 5 МБ)
          </span>
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            disabled={busy !== null}
            onChange={pick(purpose)}
          />
          {busy === purpose && <span className={styles.meta}>Загрузка и обработка…</span>}
        </label>
      ))}
      {(error || save.isError) && <p className={styles.error}>{error ?? "Не удалось сохранить"}</p>}
      <div className={socialStyles.formActions}>
        <button type="button" className={socialStyles.ghost} onClick={onClose}>
          Отмена
        </button>
        <button
          type="submit"
          className={socialStyles.primary}
          disabled={!title.trim() || save.isPending}
        >
          Сохранить
        </button>
      </div>
    </Dialog>
  );
}
