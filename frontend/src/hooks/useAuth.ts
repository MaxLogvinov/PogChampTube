import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import * as auth from "../api/auth";

export const ME_KEY = ["me"] as const;

export function useMe() {
  return useQuery({ queryKey: ME_KEY, queryFn: auth.fetchMe, staleTime: 60_000, retry: false });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: auth.login,
    onSuccess: (me) => qc.setQueryData(ME_KEY, me),
  });
}

export function useRegister() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: auth.register,
    onSuccess: (me) => qc.setQueryData(ME_KEY, me),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: auth.logout,
    onSuccess: () => {
      // Drop every cached server response: it may contain data visible only to this user.
      qc.clear();
      qc.setQueryData(ME_KEY, null);
    },
  });
}
