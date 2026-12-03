import type { ChannelBrief } from "./auth";
import { api } from "./client";
import { type UploadTicket, type VideoStatus, type Visibility, uploadToStorage } from "./videos";

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface VideoCard {
  id: string;
  title: string;
  duration_s: number | null;
  views_count: number;
  published_at: string | null;
  thumbnail_url: string | null;
  visibility: Visibility;
  status: VideoStatus;
  channel: ChannelBrief;
  /** Vertical and at most 3 minutes: shown in the Shorts player. */
  is_short: boolean;
  description_snippet: string;
}

const qs = (params: Record<string, string | number | null | undefined>) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v != null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
};

// --- feed & search ---
export type FeedKind = "all" | "videos" | "shorts";
export const getFeed = (cursor?: string | null, kind: FeedKind = "all", limit?: number) =>
  api<Page<VideoCard>>(`/feed${qs({ cursor, kind: kind === "all" ? null : kind, limit })}`);

// --- watch history ---
export interface HistoryItem {
  video: VideoCard;
  watched_at: string;
}
export const getHistory = (cursor?: string | null) =>
  api<Page<HistoryItem>>(`/me/history${qs({ cursor })}`);
export const removeFromHistory = (videoId: string) => api<void>(`/me/history/${videoId}`, "DELETE");
export const clearHistory = () => api<void>("/me/history", "DELETE");
export const search = (q: string, cursor?: string | null) =>
  api<Page<VideoCard>>(`/search${qs({ q, cursor })}`);
export const getRecommendations = (id: string) => api<VideoCard[]>(`/videos/${id}/recommendations`);

// --- reactions ---
export interface ReactionOut {
  likes_count: number;
  viewer_reaction: "like" | "dislike" | null;
}
export const setReaction = (id: string, value: "like" | "dislike") =>
  api<ReactionOut>(`/videos/${id}/reaction`, "PUT", { value });
export const clearReaction = (id: string) => api<ReactionOut>(`/videos/${id}/reaction`, "DELETE");

// --- comments ---
export interface Comment {
  id: string;
  parent_id: string | null;
  body: string;
  deleted: boolean;
  author: ChannelBrief | null;
  created_at: string;
  replies_count: number;
  can_delete: boolean;
}
export const getComments = (videoId: string, cursor?: string | null) =>
  api<Page<Comment>>(`/videos/${videoId}/comments${qs({ cursor })}`);
export const getReplies = (commentId: string, cursor?: string | null) =>
  api<Page<Comment>>(`/comments/${commentId}/replies${qs({ cursor })}`);
export const addComment = (videoId: string, body: string, parentId?: string) =>
  api<Comment>(`/videos/${videoId}/comments`, "POST", { body, parent_id: parentId ?? null });
export const deleteComment = (id: string) => api<void>(`/comments/${id}`, "DELETE");

// --- channels & subscriptions ---
export interface Channel {
  id: string;
  handle: string;
  title: string;
  description: string;
  avatar_url: string | null;
  banner_url: string | null;
  subscribers_count: number;
  videos_count: number;
  viewer_subscribed: boolean;
  can_edit: boolean;
}
export interface SubscriptionOut {
  subscribed: boolean;
  subscribers_count: number;
}
export const getChannel = (handle: string) =>
  api<Channel>(`/channels/${encodeURIComponent(handle)}`);
export const getChannelVideos = (handle: string, cursor?: string | null) =>
  api<Page<VideoCard>>(`/channels/${encodeURIComponent(handle)}/videos${qs({ cursor })}`);
export const getChannelPlaylists = (handle: string) =>
  api<PlaylistCard[]>(`/channels/${encodeURIComponent(handle)}/playlists`);
export const subscribe = (handle: string) =>
  api<SubscriptionOut>(`/channels/${encodeURIComponent(handle)}/subscription`, "PUT");
export const unsubscribe = (handle: string) =>
  api<SubscriptionOut>(`/channels/${encodeURIComponent(handle)}/subscription`, "DELETE");
export const getMySubscriptions = () => api<ChannelBrief[]>("/me/subscriptions");
export const updateMyChannel = (input: { title?: string; description?: string }) =>
  api<Channel>("/me/channel", "PATCH", input);

// --- playlists ---
export interface PlaylistCard {
  id: string;
  title: string;
  visibility: Visibility;
  videos_count: number;
  thumbnail_url: string | null;
  updated_at: string;
  contains_video: boolean | null;
}
export interface Playlist {
  id: string;
  title: string;
  description: string;
  visibility: Visibility;
  channel: ChannelBrief;
  updated_at: string;
  can_edit: boolean;
  items: VideoCard[];
}
export const createPlaylist = (input: { title: string; visibility?: Visibility }) =>
  api<PlaylistCard>("/playlists", "POST", input);
export const getPlaylist = (id: string) => api<Playlist>(`/playlists/${id}`);
export const getMyPlaylists = (videoId?: string) =>
  api<PlaylistCard[]>(`/me/playlists${qs({ video_id: videoId })}`);
export const addToPlaylist = (playlistId: string, videoId: string) =>
  api<void>(`/playlists/${playlistId}/videos/${videoId}`, "PUT");
export const removeFromPlaylist = (playlistId: string, videoId: string) =>
  api<void>(`/playlists/${playlistId}/videos/${videoId}`, "DELETE");
export const deletePlaylist = (id: string) => api<void>(`/playlists/${id}`, "DELETE");
export const updatePlaylist = (
  id: string,
  input: { title?: string; description?: string; visibility?: Visibility },
) => api<Playlist>(`/playlists/${id}`, "PATCH", input);
export const reorderPlaylist = (id: string, videoIds: string[]) =>
  api<Playlist>(`/playlists/${id}/order`, "PUT", { video_ids: videoIds });

// --- studio ---
export interface StudioVideo {
  id: string;
  title: string;
  visibility: Visibility;
  status: VideoStatus;
  failure_reason: string | null;
  moderation_state: "ok" | "hidden";
  duration_s: number | null;
  thumbnail_url: string | null;
  views_count: number;
  likes_count: number;
  dislikes_count: number;
  comments_count: number;
  created_at: string;
  published_at: string | null;
}
export const getMyVideos = (cursor?: string | null) =>
  api<Page<StudioVideo>>(`/me/videos${qs({ cursor })}`);

// --- images (avatar, banner, custom thumbnail) ---
export type ImagePurpose = "avatar" | "banner" | "thumbnail";
interface ImageUploadOut {
  id: string;
  purpose: ImagePurpose;
  status: "pending" | "processing" | "done" | "failed";
  failure_reason: string | null;
}

/** Upload, then wait for the worker to re-encode it. Resolves when the image is in place. */
export async function uploadImage(
  purpose: ImagePurpose,
  file: File,
  videoId?: string,
  onProgress: (f: number) => void = () => {},
): Promise<void> {
  const { image, upload } = await api<{ image: ImageUploadOut; upload: UploadTicket }>(
    "/images",
    "POST",
    { purpose, video_id: videoId ?? null },
  );
  await uploadToStorage(upload, file, onProgress, undefined, "image");
  await api<ImageUploadOut>(`/images/${image.id}/complete`, "POST");
  for (let i = 0; i < 60; i++) {
    await new Promise((r) => setTimeout(r, 1000));
    const s = await api<ImageUploadOut>(`/images/${image.id}`);
    if (s.status === "done") return;
    if (s.status === "failed")
      throw new Error(s.failure_reason ?? "Не удалось обработать изображение");
  }
  throw new Error("Изображение обрабатывается слишком долго");
}
