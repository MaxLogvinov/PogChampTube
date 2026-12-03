import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import {
  deletePlaylist,
  getPlaylist,
  type Playlist,
  removeFromPlaylist,
  reorderPlaylist,
  updatePlaylist,
} from "../api/social";
import type { Visibility } from "../api/videos";
import socialStyles from "../components/social/Social.module.css";
import { Dialog } from "../components/ui/Dialog";
import {
  CompactVideoCard,
  CompactVideoListSkeleton,
  watchUrl,
} from "../components/video/VideoCard";
import { timeAgo } from "../lib/format";
import styles from "./PlaylistPage.module.css";
import { NotFoundPage } from "./StatusPages";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const VISIBILITY: Record<Visibility, string> = {
  public: "Открытый доступ",
  unlisted: "Доступ по ссылке",
  private: "Ограниченный доступ",
};

export function PlaylistPage() {
  const [params] = useSearchParams();
  const id = params.get("list") ?? "";
  const valid = UUID_RE.test(id);
  const playlist = useQuery({
    queryKey: ["playlist", id],
    queryFn: () => getPlaylist(id),
    enabled: valid,
    retry: false,
  });

  if (!valid || (playlist.error instanceof ApiError && playlist.error.status === 404)) {
    return <NotFoundPage />;
  }
  if (playlist.isPending)
    return (
      <div className={styles.page}>
        <CompactVideoListSkeleton />
      </div>
    );
  if (playlist.isError) return <p className={styles.notice}>Не удалось загрузить плейлист.</p>;
  return <PlaylistView playlist={playlist.data} />;
}

function PlaylistView({ playlist: p }: { playlist: Playlist }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["playlist", p.id] });
    void qc.invalidateQueries({ queryKey: ["channel-playlists"] });
    void qc.invalidateQueries({ queryKey: ["my-playlists"] });
  };
  const remove = useMutation({
    mutationFn: (videoId: string) => removeFromPlaylist(p.id, videoId),
    onSuccess: refresh,
  });
  const reorder = useMutation({
    mutationFn: (ids: string[]) => reorderPlaylist(p.id, ids),
    onSuccess: refresh,
  });
  const destroy = useMutation({
    mutationFn: () => deletePlaylist(p.id),
    onSuccess: () => {
      refresh();
      navigate(`/@${p.channel.handle}?tab=playlists`);
    },
  });

  const move = (index: number, delta: number) => {
    const ids = p.items.map((v) => v.id);
    const target = index + delta;
    if (target < 0 || target >= ids.length) return;
    [ids[index], ids[target]] = [ids[target]!, ids[index]!];
    reorder.mutate(ids);
  };
  const first = p.items[0];

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <h1 className={styles.title}>{p.title}</h1>
        <p className={styles.meta}>
          {p.channel.title} · {p.items.length} видео · {VISIBILITY[p.visibility]} · обновлено{" "}
          {timeAgo(p.updated_at)}
        </p>
        {p.description && <p className={styles.description}>{p.description}</p>}
        <div className={styles.buttons}>
          {first && (
            <button
              type="button"
              className={socialStyles.primary}
              onClick={() => navigate(watchUrl(first.id, p.id))}
            >
              Воспроизвести все
            </button>
          )}
          {p.can_edit && (
            <>
              <button type="button" className={socialStyles.pill} onClick={() => setEditing(true)}>
                Изменить
              </button>
              <button
                type="button"
                className={socialStyles.ghost}
                disabled={destroy.isPending}
                onClick={() => window.confirm("Удалить плейлист?") && destroy.mutate()}
              >
                Удалить плейлист
              </button>
            </>
          )}
        </div>
        {(remove.isError || reorder.isError || destroy.isError) && (
          <p className={styles.error}>Не удалось изменить плейлист.</p>
        )}
      </header>
      <ol className={styles.items}>
        {p.items.length === 0 && <p className={styles.notice}>В плейлисте нет доступных видео.</p>}
        {p.items.map((v, i) => (
          <li key={v.id} className={styles.item}>
            <div className={styles.card}>
              <CompactVideoCard video={v} list={p.id} index={i + 1} />
            </div>
            {p.can_edit && (
              <div className={styles.itemActions}>
                <button
                  type="button"
                  className={socialStyles.linkButton}
                  aria-label={`Переместить «${v.title}» выше`}
                  disabled={i === 0 || reorder.isPending}
                  onClick={() => move(i, -1)}
                >
                  ↑
                </button>
                <button
                  type="button"
                  className={socialStyles.linkButton}
                  aria-label={`Переместить «${v.title}» ниже`}
                  disabled={i === p.items.length - 1 || reorder.isPending}
                  onClick={() => move(i, 1)}
                >
                  ↓
                </button>
                <button
                  type="button"
                  className={socialStyles.linkButton}
                  onClick={() => remove.mutate(v.id)}
                >
                  Убрать
                </button>
              </div>
            )}
          </li>
        ))}
      </ol>
      {editing && (
        <EditPlaylistDialog playlist={p} onClose={() => setEditing(false)} onSaved={refresh} />
      )}
    </div>
  );
}

function EditPlaylistDialog({
  playlist,
  onClose,
  onSaved,
}: {
  playlist: Playlist;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [title, setTitle] = useState(playlist.title);
  const [description, setDescription] = useState(playlist.description);
  const [visibility, setVisibility] = useState<Visibility>(playlist.visibility);
  const save = useMutation({
    mutationFn: () => updatePlaylist(playlist.id, { title: title.trim(), description, visibility }),
    onSuccess: () => {
      onSaved();
      onClose();
    },
  });
  return (
    <Dialog
      title="Изменить плейлист"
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
          maxLength={150}
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      <label className={styles.field}>
        <span>Описание</span>
        <textarea
          className={socialStyles.input}
          rows={3}
          maxLength={1000}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
      </label>
      <label className={styles.field}>
        <span>Доступ</span>
        <select
          className={socialStyles.input}
          value={visibility}
          onChange={(e) => setVisibility(e.target.value as Visibility)}
        >
          {Object.entries(VISIBILITY).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {save.isError && <p className={styles.error}>Не удалось сохранить</p>}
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
