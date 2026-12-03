import { useMutation } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";

import socialStyles from "../social/Social.module.css";
import { Dialog } from "../ui/Dialog";

interface Props {
  title: string;
  confirm: string;
  children?: ReactNode;
  /** Runs the action with the reason; it goes to the audit log (MOD-07). */
  action: (reason: string) => Promise<unknown>;
  onDone: () => void;
  onClose: () => void;
}

/** Confirmation for a moderation action, with an optional reason for the audit log. */
export function ActionDialog({ title, confirm, children, action, onDone, onClose }: Props) {
  const [reason, setReason] = useState("");
  const run = useMutation({ mutationFn: () => action(reason.trim()), onSuccess: onDone });
  return (
    <Dialog
      title={title}
      onClose={onClose}
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        run.mutate();
      }}
    >
      {children}
      <textarea
        className={socialStyles.textarea}
        placeholder="Причина (видна в журнале действий)"
        aria-label="Причина"
        maxLength={1000}
        rows={3}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
      />
      {run.isError && (
        <p className={socialStyles.muted} role="alert">
          {run.error.message || "Не удалось выполнить действие."}
        </p>
      )}
      <div className={socialStyles.formActions}>
        <button type="button" className={socialStyles.ghost} onClick={onClose}>
          Отмена
        </button>
        <button type="submit" className={socialStyles.primary} disabled={run.isPending}>
          {confirm}
        </button>
      </div>
    </Dialog>
  );
}
