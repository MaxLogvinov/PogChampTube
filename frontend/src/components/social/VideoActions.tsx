import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useLocation, useNavigate } from "react-router";

import {
  addToPlaylist,
  clearReaction,
  createPlaylist,
  getMyPlaylists,
  removeFromPlaylist,
  setReaction,
} from "../../api/social";
import type { Video } from "../../api/videos";
import { useMe } from "../../hooks/useAuth";
import { formatCount } from "../../lib/format";
import { DislikeIcon, LikeIcon, SaveIcon } from "../ui/icons";
import styles from "./Social.module.css";

/** Like / dislike pill and "Сохранить" (to playlist), like under a YouTube video. */
export function VideoActions({ video }: { video: Video }) {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const location = useLocation();
  const qc = useQueryClient();
  const [state, setState] = useState({ likes: video.likes_count, reaction: video.viewer_reaction });
  const [saving, setSaving] = useState(false);

  const react = useMutation({
    mutationFn: (value: "like" | "dislike") =>
      state.reaction === value ? clearReaction(video.id) : setReaction(video.id, value),
    onSuccess: (out) => {
      setState({ likes: out.likes_count, reaction: out.viewer_reaction });
      void qc.invalidateQueries({ queryKey: ["video", video.id] });
    },
  });

  const requireLogin = (action: () => void) => () => {
    if (!me) {
      navigate(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
      return;
    }
    action();
  };

  return (
    <>
      <div className={styles.pillGroup} role="group" aria-label="Оценка">
        <button
          type="button"
          aria-pressed={state.reaction === "like"}
          aria-label={`Нравится, ${state.likes}`}
          disabled={react.isPending}
          onClick={requireLogin(() => react.mutate("like"))}
        >
          <LikeIcon />
          {formatCount(state.likes)}
        </button>
        <button
          type="button"
          aria-pressed={state.reaction === "dislike"}
          aria-label="Не нравится"
          disabled={react.isPending}
          onClick={requireLogin(() => react.mutate("dislike"))}
        >
          <DislikeIcon />
        </button>
      </div>
      <button type="button" className={styles.pill} onClick={requireLogin(() => setSaving(true))}>
        <SaveIcon />
        Сохранить
      </button>
      {saving && <SaveDialog videoId={video.id} onClose={() => setSaving(false)} />}
    </>
  );
}

function SaveDialog({ videoId, onClose }: { videoId: string; onClose: () => void }) {
  const qc = useQueryClient();
  const key = ["my-playlists", videoId];
  const playlists = useQuery({ queryKey: key, queryFn: () => getMyPlaylists(videoId) });
  const [title, setTitle] = useState("");
  const toggle = useMutation({
    mutationFn: ({ id, add }: { id: string; add: boolean }) =>
      add ? addToPlaylist(id, videoId) : removeFromPlaylist(id, videoId),
    onSuccess: () => void qc.invalidateQueries({ queryKey: key }),
  });
  const create = useMutation({
    mutationFn: async () => {
      const p = await createPlaylist({ title: title.trim(), visibility: "private" });
      await addToPlaylist(p.id, videoId);
    },
    onSuccess: () => {
      setTitle("");
      void qc.invalidateQueries({ queryKey: key });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (title.trim()) create.mutate();
  };

  return (
    <div className={styles.backdrop} onClick={onClose} role="presentation">
      <div
        className={styles.dialog}
        role="dialog"
        aria-modal="true"
        aria-label="Сохранить в плейлист"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => e.key === "Escape" && onClose()}
      >
        <h2 className={styles.dialogTitle}>Сохранить в…</h2>
        {playlists.data?.map((p) => (
          <label key={p.id} className={styles.checkRow}>
            <input
              type="checkbox"
              checked={Boolean(p.contains_video)}
              onChange={(e) => toggle.mutate({ id: p.id, add: e.target.checked })}
            />
            <span>{p.title}</span>
          </label>
        ))}
        {(toggle.isError || create.isError) && (
          <p className={styles.muted}>Не удалось сохранить.</p>
        )}
        <form onSubmit={submit} className={styles.formActions}>
          <input
            className={styles.input}
            placeholder="Новый плейлист"
            aria-label="Название нового плейлиста"
            maxLength={150}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <button
            type="submit"
            className={styles.primary}
            disabled={!title.trim() || create.isPending}
          >
            Создать
          </button>
        </form>
        <div className={styles.formActions}>
          <button type="button" className={styles.ghost} onClick={onClose}>
            Готово
          </button>
        </div>
      </div>
    </div>
  );
}
