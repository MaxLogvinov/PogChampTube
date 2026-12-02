import { ApiError, api } from "./client";

export type UserRole = "user" | "moderator" | "admin";

export interface ChannelBrief {
  id: string;
  handle: string;
  title: string;
  avatar_url: string | null;
}

export interface Me {
  id: string;
  email: string;
  role: UserRole;
  channel: ChannelBrief;
}

export interface RegisterInput {
  email: string;
  password: string;
  handle: string;
  channel_title: string;
}

export interface LoginInput {
  email: string;
  password: string;
}

/** The signed-in user, or null for an anonymous visitor. */
export async function fetchMe(): Promise<Me | null> {
  try {
    return await api<Me>("/auth/me");
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null;
    throw e;
  }
}

export const register = (input: RegisterInput) => api<Me>("/auth/register", "POST", input);
export const login = (input: LoginInput) => api<Me>("/auth/login", "POST", input);
export const logout = () => api<void>("/auth/logout", "POST");
