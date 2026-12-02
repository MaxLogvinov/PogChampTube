import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useLocation, useNavigate } from "react-router";

import { subscribe, unsubscribe } from "../../api/social";
import { useMe } from "../../hooks/useAuth";
import styles from "./Social.module.css";

interface Props {
  handle: string;
  channelId: string;
  subscribed: boolean;
  onChange?: (subscribed: boolean, count: number) => void;
}

/** YouTube's black "Подписаться" / grey "Вы подписаны" pill. Anonymous → sign in (SOC-04). */
export function SubscribeButton({ handle, channelId, subscribed, onChange }: Props) {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const location = useLocation();
  const qc = useQueryClient();
  // The button owns its state after the first click: the server's answer is the truth,
  // the `subscribed` prop only seeds it (it may come from a cached, older response).
  const [state, setState] = useState(subscribed);

  const mutation = useMutation({
    mutationFn: (next: boolean) => (next ? subscribe(handle) : unsubscribe(handle)),
    onMutate: (next) => {
      const previous = state;
      setState(next); // optimistic
      return { previous };
    },
    onError: (_e, _next, ctx) => ctx && setState(ctx.previous),
    onSuccess: (out) => {
      setState(out.subscribed);
      onChange?.(out.subscribed, out.subscribers_count);
      void qc.invalidateQueries({ queryKey: ["subscriptions"] });
      void qc.invalidateQueries({ queryKey: ["channel", handle] });
      void qc.invalidateQueries({ queryKey: ["video"] });
    },
  });

  if (me && me.channel.id === channelId) return null;

  const click = () => {
    if (!me) {
      navigate(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
      return;
    }
    mutation.mutate(!state);
  };

  return (
    <button
      type="button"
      className={state ? styles.subscribed : styles.subscribe}
      onClick={click}
      disabled={mutation.isPending}
      aria-pressed={state}
    >
      {state ? "Вы подписаны" : "Подписаться"}
    </button>
  );
}
