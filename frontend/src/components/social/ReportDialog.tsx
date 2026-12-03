import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { ApiError } from "../../api/client";
import { REPORT_REASONS, type ReportReason, reportVideo } from "../../api/moderation";
import { Dialog } from "../ui/Dialog";
import styles from "./Social.module.css";

/** «Пожаловаться» (MOD-01): a reason from the list and an optional comment. */
export function ReportDialog({ videoId, onClose }: { videoId: string; onClose: () => void }) {
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [details, setDetails] = useState("");
  const send = useMutation({ mutationFn: () => reportVideo(videoId, reason!, details.trim()) });
  const already = send.error instanceof ApiError && send.error.code === "already_reported";

  if (send.isSuccess || already) {
    return (
      <Dialog title="Жалоба отправлена" onClose={onClose}>
        <p className={styles.muted} role="status">
          {already
            ? "Вы уже пожаловались на это видео. Модераторы рассмотрят жалобу."
            : "Спасибо! Модераторы проверят видео."}
        </p>
        <div className={styles.formActions}>
          <button type="button" className={styles.primary} onClick={onClose}>
            Закрыть
          </button>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog
      title="Пожаловаться на видео"
      onClose={onClose}
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (reason) send.mutate();
      }}
    >
      <fieldset className={styles.fieldset}>
        <legend className={styles.muted}>Что не так с этим видео?</legend>
        {(Object.entries(REPORT_REASONS) as [ReportReason, string][]).map(([value, label]) => (
          <label key={value} className={styles.checkRow}>
            <input
              type="radio"
              name="reason"
              value={value}
              checked={reason === value}
              onChange={() => setReason(value)}
            />
            <span>{label}</span>
          </label>
        ))}
      </fieldset>
      <textarea
        className={styles.textarea}
        placeholder="Подробности (необязательно)"
        aria-label="Подробности"
        maxLength={1000}
        rows={3}
        value={details}
        onChange={(e) => setDetails(e.target.value)}
      />
      {send.isError && (
        <p className={styles.muted} role="alert">
          Не удалось отправить жалобу. Попробуйте ещё раз.
        </p>
      )}
      <div className={styles.formActions}>
        <button type="button" className={styles.ghost} onClick={onClose}>
          Отмена
        </button>
        <button type="submit" className={styles.primary} disabled={!reason || send.isPending}>
          Отправить
        </button>
      </div>
    </Dialog>
  );
}
