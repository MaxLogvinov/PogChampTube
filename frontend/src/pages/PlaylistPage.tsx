import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import { deletePlaylist, getPlaylist, removeFromPlaylist } from "../api/social";
import socialStyles from "../components/social/Social.module.css";
import { CompactVideoCard, watchUrl } from "../components/video/VideoCard";
import { timeAgo } from "../lib/format";
import styles from "./Page.module.css";
import { NotFoundPage } from "./StatusPages";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const VISIBILITY = { public: "Открытый", unlisted: "Доступ по ссылке", private: "Ограниченный" };

export function PlaylistPage() {
  const [params] = useSearchParams();
  const id = params.get("list") ?? "";
  const navigate = useNavigate();
  const qc = useQueryClient();
  const playlist = useQuery({
    queryKey: ["playlist", id],
    queryFn: () => getPlaylist(id),
    enabled: UUID_RE.test(id),
    retry: false,
  });
  const remove = useMutation({
    mutationFn: (videoId: string) => removeFromPlaylist(id, videoId),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["playlist", id] }),
  });
  const destroy = useMutation({
    mutationFn: () => deletePlaylist(id),
    onSuccess: () => navigate("/"),
  });

  if (!UUID_RE.test(id) || (playlist.error instanceof ApiError && playlist.error.status === 404)) {
    return <NotFoundPage />;
  }
  if (!playlist.data) return null;
  const p = playlist.data;
  const first = p.items[0];

  return (
    <div className={styles.narrow}>
      <h1 className={styles.emptyTitle}>{p.title}</h1>
      <p className={styles.emptyText}>
        {p.channel.title} · {p.items.length} видео · {VISIBILITY[p.visibility]} · обновлено{" "}
        {timeAgo(p.updated_at)}
      </p>
      {p.description && <p className={styles.emptyText}>{p.description}</p>}
      <div className={socialStyles.formActions} style={{ justifyContent: "flex-start" }}>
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
          <button
            type="button"
            className={socialStyles.ghost}
            onClick={() => window.confirm("Удалить плейлист?") && destroy.mutate()}
          >
            Удалить плейлист
          </button>
        )}
      </div>
      <div className={styles.list} style={{ marginTop: 24 }}>
        {p.items.length === 0 && <p className={styles.notice}>В плейлисте нет доступных видео.</p>}
        {p.items.map((v, i) => (
          <div key={v.id} style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <CompactVideoCard video={v} list={p.id} index={i + 1} />
            </div>
            {p.can_edit && (
              <button
                type="button"
                className={socialStyles.linkButton}
                onClick={() => remove.mutate(v.id)}
              >
                Убрать
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
