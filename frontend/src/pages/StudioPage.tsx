import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type FormEvent, useState } from "react";
import { Link, Navigate } from "react-router";

import { getMyVideos, type StudioVideo, uploadImage } from "../api/social";
import { deleteVideo, getVideo, updateVideo, videoKeys, type Visibility } from "../api/videos";
import socialStyles from "../components/social/Social.module.css";
import { Dialog } from "../components/ui/Dialog";
import { useMe } from "../hooks/useAuth";
import { formatCount, formatDate, formatDuration } from "../lib/format";
import styles from "./StudioPage.module.css";

const VISIBILITY: Record<Visibility, string> = {
  public: "Открытый доступ",
  unlisted: "Доступ по ссылке",
  private: "Ограниченный доступ",
};
const STATUS: Record<StudioVideo["status"], string> = {
  uploading: "Не загружено",
  queued: "В очереди",
  processing: "Обработка",
  ready: "Готово",
  failed: "Ошибка",
};

/** «Мои видео» (VID-10): every own video in every state, with private stats (SOC-10). */
export function StudioPage() {
  const { data: me, isPending } = useMe();
  const query = useInfiniteQuery({
    queryKey: ["studio"],
    queryFn: ({ pageParam }) => getMyVideos(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: Boolean(me),
    refetchInterval: (q) =>
      q.state.data?.pages.some((p) =>
        p.items.some((v) => v.status === "queued" || v.status === "processing"),
      )
        ? 5000
        : false,
  });
  const [editing, setEditing] = useState<StudioVideo | null>(null);

  if (isPending) return null;
  if (!me) return <Navigate to="/login?next=%2Fstudio" replace />;
  const videos = query.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <div className={styles.page}>
      <div className={styles.head}>
        <h1 className={styles.title}>Контент на канале</h1>
        <Link
          to="/upload"
          className={socialStyles.primary}
          style={{ display: "inline-flex", alignItems: "center" }}
        >
          Загрузить видео
        </Link>
      </div>
      {query.isPending && <p className={styles.empty}>Загрузка…</p>}
      {query.isError && <p className={styles.empty}>Не удалось загрузить видео.</p>}
      {query.isSuccess && videos.length === 0 && (
        <p className={styles.empty}>У вас пока нет видео.</p>
      )}
      {videos.length > 0 && (
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th>Видео</th>
                <th>Доступ</th>
                <th>Статус</th>
                <th>Дата</th>
                <th className={styles.num}>Просмотры</th>
                <th className={styles.num}>Комментарии</th>
                <th className={styles.num}>Нравится / не нравится</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {videos.map((v) => (
                <Row key={v.id} video={v} onEdit={() => setEditing(v)} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {query.hasNextPage && (
        <button
          type="button"
          className={socialStyles.ghost}
          onClick={() => void query.fetchNextPage()}
        >
          Показать ещё
        </button>
      )}
      {editing && <EditDialog video={editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

function Row({ video: v, onEdit }: { video: StudioVideo; onEdit: () => void }) {
  const qc = useQueryClient();
  const remove = useMutation({
    mutationFn: () => deleteVideo(v.id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["studio"] }),
  });
  return (
    <tr>
      <td>
        <div className={styles.videoCell}>
          <Link to={`/watch?v=${v.id}`} className={styles.thumb}>
            {v.thumbnail_url && <img src={v.thumbnail_url} alt="" loading="lazy" />}
            {v.duration_s != null && <span>{formatDuration(v.duration_s)}</span>}
          </Link>
          <Link to={`/watch?v=${v.id}`} className={styles.videoTitle}>
            {v.title}
          </Link>
        </div>
      </td>
      <td>{VISIBILITY[v.visibility]}</td>
      <td>
        {v.moderation_state === "hidden" ? (
          <span className={styles.bad}>Скрыто модерацией</span>
        ) : (
          <span
            className={v.status === "failed" ? styles.bad : undefined}
            title={v.failure_reason ?? undefined}
          >
            {STATUS[v.status]}
          </span>
        )}
      </td>
      <td>{formatDate(v.published_at ?? v.created_at)}</td>
      <td className={styles.num}>{formatCount(v.views_count)}</td>
      <td className={styles.num}>{formatCount(v.comments_count)}</td>
      <td className={styles.num}>
        {formatCount(v.likes_count)} / {formatCount(v.dislikes_count)}
      </td>
      <td>
        <div className={styles.rowActions}>
          <button type="button" className={socialStyles.linkButton} onClick={onEdit}>
            Изменить
          </button>
          <button
            type="button"
            className={socialStyles.linkButton}
            disabled={remove.isPending}
            onClick={() => window.confirm(`Удалить «${v.title}» навсегда?`) && remove.mutate()}
          >
            Удалить
          </button>
        </div>
      </td>
    </tr>
  );
}

function EditDialog({ video, onClose }: { video: StudioVideo; onClose: () => void }) {
  const qc = useQueryClient();
  const full = useQuery({ queryKey: videoKeys.one(video.id), queryFn: () => getVideo(video.id) });
  const [title, setTitle] = useState(video.title);
  const [description, setDescription] = useState<string | null>(null);
  const [visibility, setVisibility] = useState<Visibility>(video.visibility);
  const [thumbState, setThumbState] = useState<string | null>(null);
  const currentDescription = description ?? full.data?.description ?? "";
  const save = useMutation({
    mutationFn: () =>
      updateVideo(video.id, { title: title.trim(), description: currentDescription, visibility }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["studio"] });
      void qc.invalidateQueries({ queryKey: videoKeys.one(video.id) });
      onClose();
    },
  });
  const pickThumb = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setThumbState("Загрузка и обработка…");
    try {
      await uploadImage("thumbnail", file, video.id);
      setThumbState("Значок обновлён");
      void qc.invalidateQueries({ queryKey: ["studio"] });
      void qc.invalidateQueries({ queryKey: videoKeys.one(video.id) });
    } catch (err) {
      setThumbState(err instanceof Error ? err.message : "Не удалось загрузить значок");
    }
  };

  return (
    <Dialog
      title="Изменить видео"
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
          maxLength={100}
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      <label className={styles.field}>
        <span>Описание</span>
        <textarea
          className={socialStyles.input}
          value={currentDescription}
          maxLength={5000}
          rows={5}
          disabled={full.isPending}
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
      {video.status === "ready" && (
        <label className={styles.field}>
          <span>Значок видео (JPEG, PNG или WebP, до 5 МБ)</span>
          <input type="file" accept="image/jpeg,image/png,image/webp" onChange={pickThumb} />
          {thumbState && <span className={styles.muted}>{thumbState}</span>}
        </label>
      )}
      {save.isError && <p className={styles.bad}>Не удалось сохранить</p>}
      <div className={socialStyles.formActions}>
        <button type="button" className={socialStyles.ghost} onClick={onClose}>
          Отмена
        </button>
        <button
          type="submit"
          className={socialStyles.primary}
          disabled={!title.trim() || save.isPending || full.isPending}
        >
          Сохранить
        </button>
      </div>
    </Dialog>
  );
}
