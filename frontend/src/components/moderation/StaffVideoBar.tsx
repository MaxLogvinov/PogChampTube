import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { hideVideo, isStaff, moderationKeys, restoreVideo } from "../../api/moderation";
import { type Video, videoKeys } from "../../api/videos";
import { useMe } from "../../hooks/useAuth";
import { ShieldIcon } from "../ui/icons";
import styles from "./Moderation.module.css";
import { ActionDialog } from "./ActionDialog";

/** Hide / restore right on the watch page, for moderators and admins (MOD-03, MOD-04). */
export function StaffVideoBar({ video }: { video: Video }) {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  if (!isStaff(me)) return null;
  const hidden = video.moderation_state === "hidden";
  const refresh = () => {
    setOpen(false);
    void qc.invalidateQueries({ queryKey: videoKeys.one(video.id) });
    void qc.invalidateQueries({ queryKey: moderationKeys.all });
  };
  return (
    <div className={styles.staffBar} role="region" aria-label="Модерация">
      <ShieldIcon />
      <span>{hidden ? "Видео скрыто модерацией" : "Видео видно зрителям"}</span>
      <button type="button" className={styles.action} onClick={() => setOpen(true)}>
        {hidden ? "Восстановить" : "Скрыть видео"}
      </button>
      <Link to="/moderation" className={styles.link}>
        Очередь жалоб
      </Link>
      {open && (
        <ActionDialog
          title={hidden ? "Восстановить видео?" : "Скрыть видео?"}
          confirm={hidden ? "Восстановить" : "Скрыть"}
          action={(reason) =>
            hidden ? restoreVideo(video.id, reason) : hideVideo(video.id, reason)
          }
          onDone={refresh}
          onClose={() => setOpen(false)}
        />
      )}
    </div>
  );
}
