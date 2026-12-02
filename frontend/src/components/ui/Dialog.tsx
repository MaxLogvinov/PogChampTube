import { type FormEvent, type ReactNode, useEffect, useRef } from "react";

import styles from "./Dialog.module.css";

interface Props {
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** Render the dialog as a <form>; submit calls this. */
  onSubmit?: (e: FormEvent) => void;
}

/**
 * Modal dialog on the native <dialog> + showModal(): the browser provides the focus trap,
 * Escape to close, inert background and focus return — accessible without extra code.
 */
export function Dialog({ title, onClose, children, onSubmit }: Props) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (!dialog.open) dialog.showModal?.();
    return () => dialog.close?.();
  }, []);

  const body = (
    <>
      <h2 className={styles.title}>{title}</h2>
      {children}
    </>
  );

  return (
    <dialog
      ref={ref}
      className={styles.dialog}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault(); // Escape: let React state close it
        onClose();
      }}
      onClick={(e) => e.target === ref.current && onClose()} // click on the backdrop
    >
      {onSubmit ? (
        <form className={styles.inner} onSubmit={onSubmit}>
          {body}
        </form>
      ) : (
        <div className={styles.inner}>{body}</div>
      )}
    </dialog>
  );
}
